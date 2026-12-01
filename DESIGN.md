# Warehouse Management API — Technical Design Document

## 1. System Architecture

`warehouse-management-api` is a modular Django `6.1.3` + Django REST Framework `3.18.3` backend organized around domain apps under `apps/`:

- **`apps.accounts`**: Custom `User` model with role choices, JWT login/refresh/current-user endpoints, role permission classes, Admin user-management views, and idempotent `bootstrap_admin` management command.
- **`apps.warehouse`**: 5×5 facility location model (`WarehouseLocation`), occupancy calculation service (`get_storage_occupancy_metrics`), daily snapshot service (`create_warehouse_snapshot_record`), and `seed_warehouse` / `create_warehouse_snapshot` management commands.
- **`apps.pallets`**: `Pallet` and `PalletMovement` models, serializers, pagination, and transactional load/unload domain services (`load_pallet`, `unload_pallet`).
- **`apps.shuttle`**: `Shuttle` fleet model and Admin-restricted status/battery update views.
- **`apps.dashboard`**: `WarehouseHistory` snapshot model and read-only KPI aggregation views.

### Request & Boundary Flow

```text
[React SPA (warehouse-management-ui)]
   │  HTTPS / JSON + Bearer Access JWT
   │  (CORS allowed origins via CORS_ALLOWED_ORIGINS; default: http://localhost:5173)
   ▼
[DRF Views & Permissions]  ──► Global JWTAuthentication + IsAuthenticated
   │                           Role checks: IsAdmin / IsAdminOrTechnician
   ▼
[Serializers & Services]   ──► Schema validation (DRF) + Business rules (services.py)
   │                           Atomic transactions & row/conditional locking
   ▼
[Relational Database]      ──► PostgreSQL via DATABASE_URL (dj-database-url + psycopg,
                               takes precedence, optional SSL via DB_SSL_REQUIRE / sslmode)
                               or SQLite by default via SQLITE_PATH (BASE_DIR / "db.sqlite3")
```

---

## 2. Database Schema and Relationships

All domain models use `UUIDField` primary keys (`uuid.uuid4`, `editable=False`). Foreign-key relationships pointing to historical audit entities use `on_delete=models.PROTECT` to preserve movement traceability.

```mermaid
erDiagram
    User ||--o{ PalletMovement : "performed_by (PROTECT)"
    WarehouseLocation ||--o| Pallet : "location OneToOne (PROTECT, nullable)"
    Pallet ||--o{ PalletMovement : "movements (PROTECT)"
    WarehouseLocation ||--o{ PalletMovement : "source_location (PROTECT)"
    WarehouseLocation ||--o{ PalletMovement : "destination_location (PROTECT)"
    Shuttle ||--o{ PalletMovement : "shuttle (PROTECT)"

    User {
        uuid id PK
        string username UK
        string email
        string role "ADMIN | TECHNICIAN | AUDITOR"
        boolean is_active
        datetime date_joined
    }
    WarehouseLocation {
        uuid id PK
        string code UK "A1..E5 (max_length=2)"
        string location_type "TRANSFER | STORAGE"
        datetime created_at
    }
    Pallet {
        uuid id PK
        string pallet_number UK
        string barcode UK
        string product_name
        int quantity "min 1"
        uuid location_id FK "nullable OneToOne -> STORAGE"
        datetime created_at
        datetime updated_at
    }
    PalletMovement {
        uuid id PK
        uuid pallet_id FK
        string operation "LOAD | UNLOAD"
        uuid source_location_id FK
        uuid destination_location_id FK
        uuid shuttle_id FK
        uuid performed_by_id FK
        datetime created_at
    }
    Shuttle {
        uuid id PK
        string identifier UK
        string status "IDLE | BUSY | OFFLINE"
        int battery_percentage "0..100"
        datetime created_at
        datetime updated_at
    }
    WarehouseHistory {
        uuid id PK
        date snapshot_date UK
        int occupied_count "0..24"
        int free_count "0..24"
        datetime created_at
    }
```

### Key Integrity Constraints

- **`WarehouseLocation.code`**: Unique 2-character code (`A1`–`E5`), ordered alphabetically by `code`.
- **`Pallet.location`**: Nullable `OneToOneField` (`related_name="pallet"`, `limit_choices_to={"location_type": "STORAGE"}`) guarantees at the schema level that at most one pallet can occupy any storage location at a time.
- **`Pallet.pallet_number` and `Pallet.barcode`**: Globally unique across all current and historical pallets.
- **`PalletMovement`**: Append-only audit table indexed on `created_at` and `operation` (`Meta.ordering = ["-created_at"]`). All 5 foreign keys (`pallet`, `source_location`, `destination_location`, `shuttle`, `performed_by`) enforce `on_delete=models.PROTECT`.

---

## 3. Pallet Lifecycle

Pallets progress through a two-state physical lifecycle (`is_in_warehouse = location is not None`) backed by immutable movement records:

```text
  Inbound at A1 ──(POST /api/v1/pallets/load/)──► Stored in STORAGE bay (A2–E5)
                                                      │  location = bay, is_in_warehouse = True
                                                      │  Movement: operation=LOAD (A1 -> bay)
                                                      ▼
  Outbound via A1 ◄─(POST /api/v1/pallets/unload/)──┘
     location = None, is_in_warehouse = False
     Movement: operation=UNLOAD (bay -> A1)
```

- **No Destructive Deletes**: Unloading clears `Pallet.location = None` (`updated_at = timezone.now()`) rather than deleting the `Pallet` row, retaining `pallet_number`, `barcode`, product metadata, and linked `PalletMovement` history for audit reporting and Pallet Inventory filtering (`?in_warehouse=true|false`).
- **Uniqueness Rule**: Because unloaded pallets remain in the table, `load_pallet` enforces uniqueness on `pallet_number` and `barcode` across all records (returning `409 Conflict` if reused).

---

## 4. Warehouse Location Management

- **Topology**: `seed_warehouse` idempotently provisions a 5×5 grid (`rows A–E`, `columns 1–5`, 25 total locations):
  - `A1` is designated `LocationType.TRANSFER` (facility inbound/outbound transfer point).
  - `A2` through `E5` (24 locations) are designated `LocationType.STORAGE`.
- **Transfer vs. Storage Guard**: Both `_get_storage_location()` in [`apps/pallets/services.py`](apps/pallets/services.py) and `get_storage_occupancy_metrics()` in [`apps/warehouse/services.py`](apps/warehouse/services.py) restrict pallet placement and occupancy capacity math (`total_storage_locations = 24`) exclusively to `STORAGE` locations, preventing `A1` from ever holding a pallet or skewing capacity metrics.
- **Query Endpoints**: `/api/v1/warehouse/locations/` (`select_related("pallet")`) avoids N+1 queries across all 25 cells, while `/locations/available/` and `/locations/occupied/` filter on `location_type="STORAGE"` and `pallet__isnull`.
- **Daily Snapshots**: `create_warehouse_snapshot` invokes `create_warehouse_snapshot_record()` to `update_or_create` `WarehouseHistory` rows per date. `/api/v1/warehouse/history/summary/` returns live occupancy plus the latest 7 snapshots and computed comparison deltas.

---

## 5. Shuttle Operations

- **State Machine**: `Shuttle.status` supports `IDLE`, `BUSY`, and `OFFLINE`, alongside `battery_percentage` (`0`–`100`).
- **Operational Gating**: Only shuttles in `IDLE` state can execute a `LOAD` or `UNLOAD` task. Specifying a `BUSY` or `OFFLINE` shuttle (or auto-assigning when none are `IDLE`) fails cleanly with `409 Conflict` (`ConflictError`).
- **Fleet Controls**:
  - Any authenticated user can read `/api/v1/shuttle/` and `/api/v1/shuttle/<id>/`.
  - Only `ADMIN` users can call `PATCH /api/v1/shuttle/<id>/status/` or `PATCH /api/v1/shuttle/<id>/battery/` (`IsAdmin` from [`apps/shuttle/permissions.py`](apps/shuttle/permissions.py)).

---

## 6. Load / Unload Transaction Flow

Both operations execute inside [`apps/pallets/services.py`](apps/pallets/services.py) (`load_pallet` / `unload_pallet`) wrapped in `transaction.atomic()`.

### `load_pallet` Execution Steps

1. Validate `performed_by`, normalized `pallet_number`, `barcode`, `product_name`, and integer `quantity >= 1` (`ValidationRuleError` -> `400`).
2. Inside `transaction.atomic()`:
   - Resolve `A1` transfer point (`_get_transfer_location()`, `ResourceNotFoundError` -> `404`).
   - Resolve destination `STORAGE` bay (`_get_storage_location()`, `select_for_update(of=("self",))` where supported, rejects `A1` with `400`).
   - Verify `pallet_number`, `barcode`, and destination bay occupancy are unclaimed (`ConflictError` -> `409`).
   - Atomically claim shuttle (`_claim_idle_shuttle`):
     - Applies row lock (`select_for_update(of=("self",))` when supported) and performs conditional `Shuttle.objects.filter(pk=..., status='IDLE').update(status='BUSY', updated_at=...)`. Checks `updated == 1` so even SQLite cannot double-claim a shuttle concurrently.
   - Validate (`pallet.full_clean()`) and insert `Pallet` at `destination_location`.
   - Create `PalletMovement(operation="LOAD", source=A1, destination=bay, shuttle=shuttle, performed_by=user)`.
   - Release shuttle back to `Shuttle.Status.IDLE` (`_release_shuttle`).
3. Catch `IntegrityError` and map to `409 Conflict`.

### `unload_pallet` Execution Steps

1. Resolve either `location_code` (finding the occupying pallet) or `pallet_id` (`must have location != None`, else `409 Conflict`).
2. Claim an `IDLE` shuttle atomically (`_claim_idle_shuttle`).
3. Perform conditional `Pallet.objects.filter(pk=pallet.pk, location=source_location).update(location=None, updated_at=...)`; require `updated == 1` (`ConflictError` if another request unloaded the bay first).
4. Record `PalletMovement(operation="UNLOAD", source=bay, destination=A1, shuttle=shuttle, performed_by=user)` and release shuttle to `IDLE`.

---

## 7. RBAC Design

### Backend Enforcement (`apps/accounts/permissions.py`)

DRF defaults to `JWTAuthentication` and `IsAuthenticated`. Views narrow access further:

- **`AllowAny`**: `/api/v1/auth/login/`, `/api/v1/auth/refresh/`, `/health/`.
- **`IsAuthenticated`** (all logged-in roles including `AUDITOR`): Read-only GET endpoints across `/api/v1/auth/me/`, `/api/v1/warehouse/*`, `/api/v1/pallets/`, `/api/v1/pallets/<id>/`, `/api/v1/pallets/movements/`, `/api/v1/shuttle/`, `/api/v1/shuttle/<id>/`, `/api/v1/dashboard/*`.
- **`IsAdminOrTechnician`**: `POST /api/v1/pallets/load/`, `POST /api/v1/pallets/unload/`.
- **`IsAdmin`**: `GET/POST /api/v1/auth/users/` (`UserListCreateView`), `GET/PUT/PATCH/DELETE /api/v1/auth/users/<uuid:pk>/` (`UserDetailView`, inherits `RetrieveUpdateDestroyAPIView`, using `apps/accounts/permissions.py`); `PATCH /api/v1/shuttle/<uuid:id>/status/`, `PATCH /api/v1/shuttle/<uuid:id>/battery/` (using `apps/shuttle/permissions.py`).

### Frontend UI Controls & Client-Side Safety Guards

- Frontend controls shape UI navigation and UX safety only; API authorization relies solely on the DRF permission classes above.
- [`navigation.ts`](../warehouse-management-ui/src/config/navigation.ts) & [`RouteGuards.tsx`](../warehouse-management-ui/src/components/auth/RouteGuards.tsx) hide `/users` from non-Admins and render [`AccessDeniedPage`](../warehouse-management-ui/src/pages/AccessDeniedPage.tsx) for unauthorized direct URL visits.
- Load/unload buttons and shuttle management controls are hidden/disabled for `AUDITOR` (`canOperate = hasRole('ADMIN', 'TECHNICIAN')`).
- [`useUsersData.ts`](../warehouse-management-ui/src/hooks/useUsersData.ts) enforces client-side UX guards blocking self-deactivation, deactivating the last active `ADMIN`, or demoting the last active `ADMIN`, and never invokes `DELETE` or `PUT` on `/api/v1/auth/users/`. *(Note: server-side parity for blocking `DELETE`, self-deactivation, and last-active-admin deactivation/demotion on `UserDetailView` is not yet implemented and remains listed under Optional Future Improvements.)*

---

## 8. Warehouse Polling and Synchronization Strategy

To ensure changes made by one browser session appear in another active session within 5 seconds without WebSockets or SSE infrastructure, the frontend uses [`useVisibilityPolling.ts`](../warehouse-management-ui/src/hooks/useVisibilityPolling.ts) integrated into existing data hooks:

| Screen / Hook | Refresh Strategy | Interval |
| --- | --- | --- |
| Warehouse (`useWarehouseData`) | Automatic polling + mutation/manual refresh | **3,000 ms** |
| Dashboard (`useDashboardData`) | Automatic polling + manual refresh | **5,000 ms** |
| Pallets / Shuttle / Movement History / Users | Manual refresh + mutation refresh only | Off |

### Key Synchronization Safeguards

- **Tab Visibility Awareness**: Polling pauses immediately (`clearTimeout`) when `document.visibilityState === 'hidden'`. Returning to `'visible'` triggers an immediate background refresh (if no fetch is already running) and resets the timer.
- **No Overlapping Requests**: A mutable `isFetchingRef` plus `activeRequestRef` request ID ensures slow responses or rapid visibility changes never fire duplicate concurrent fetches, and an aborted request cannot clear the in-flight guard of a newer request.
- **No Unnecessary Skeletons**: Background ticks increment `reloadCounter` silently without setting `isLoading` or `isRefreshing`. In `usePalletsData`, `hasCurrentDetailState` is keyed on `detailAttempt` rather than `reloadCounter` so open pallet detail sheets update smoothly without skeleton flicker.
- **Transient Error Resilience**: Failed background polls preserve already loaded grid, KPI, and detail state while surfacing a non-blocking alert banner until the next poll succeeds.
- **Lifecycle Cleanup**: Every fetch uses an `AbortController` aborted on unmount or filter change.

---

## 9. Engineering Trade-offs

| Decision | Chosen Approach | Trade-off & Rationale |
| --- | --- | --- |
| **Multi-Session Sync** | Visibility-aware polling (3s Warehouse / 5s Dashboard) | Avoids WebSocket/Redis/ASGI infrastructure complexity while meeting the <5s visibility requirement with bounded idle load (`visibilityState === 'hidden'` pause). |
| **Concurrency on SQLite & PostgreSQL** | `transaction.atomic()` + `select_for_update(of=("self",))` when supported + conditional `WHERE` `.update()` | SQLite lacks `SELECT ... FOR UPDATE`; conditional SQL updates prevent double-claiming a shuttle or double-unloading a bay locally while PostgreSQL uses `FOR UPDATE OF` row locks (excluding nullable outer-joined relations). |
| **Audit-Safe Deletion Avoidance** | `Pallet.location = None` + `User.is_active = False` + `on_delete=PROTECT` | Prevents cascading loss of historical `PalletMovement` telemetry. Trade-off: `pallet_number`/`barcode`/`username` values remain permanently reserved once used. |
| **JWT Storage & Refresh** | Access JWT in memory, refresh JWT in `localStorage` with `sessionEpoch` & `navigator.locks` | Mitigates XSS exposure of long-lived access tokens in JS memory and prevents cross-tab rotation races without needing cookie/CSRF domain coupling; slightly weaker against XSS than `HttpOnly` refresh cookies (trade-off documented). |
| **Table Filtering & Pagination** | Server-side pagination via `StandardResultsPagination` ([`apps/pallets/views.py`](apps/pallets/views.py), default `page_size=10`, `?page_size=` up to `max_page_size=100`) on `GET /api/v1/pallets/` (`?q=`, `?in_warehouse=`, `?ordering=pallet_number\|quantity\|location_code\|created_at`, `summary`: `{ total_pallets, in_warehouse_count, unloaded_count, total_quantity }`) and `GET /api/v1/pallets/movements/` (`?pallet_id=`, `?shuttle_id=`, `?operation=`, `?pallet_number=`, `?shuttle_identifier=`, `?operator=`, `?date_from=`, `?date_to=`, `?ordering=pallet_number\|shuttle_identifier\|performed_by_username\|created_at`, `summary`: `{ total, load_count, unload_count, today_count, shuttle_options, operator_options }`); unpaginated client-side table on `GET /api/v1/auth/users/` | Keeps payload size bounded for growing pallet and audit movement tables while returning global KPI totals and filter options in the same paginated response; `UserListCreateView` can adopt `StandardResultsPagination` if user counts grow. |

### Optional Future Improvements

- Enable `rest_framework_simplejwt.token_blacklist` with a backend logout endpoint to invalidate refresh tokens server-side on sign-out.
- Enforce `DELETE` prohibition, self-deactivation prevention, and last-active-admin protection directly inside `UserDetailView` / `UserManagementSerializer`.
