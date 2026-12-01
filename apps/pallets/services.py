from dataclasses import dataclass
from uuid import UUID

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.pallets.models import Pallet, PalletMovement
from apps.shuttle.models import Shuttle
from apps.warehouse.models import WarehouseLocation


class PalletServiceError(Exception):
    """Base exception for pallet loading and unloading business rule violations."""

    status_code = 400


class ResourceNotFoundError(PalletServiceError):
    """Raised when a required location, pallet, or shuttle does not exist."""

    status_code = 404


class ValidationRuleError(PalletServiceError):
    """Raised when input values or location types violate domain validation."""

    status_code = 400


class ConflictError(PalletServiceError):
    """Raised when uniqueness, occupancy, or shuttle availability conflicts occur."""

    status_code = 409


@dataclass(frozen=True)
class PalletOperationResult:
    """Result returned by atomic pallet load/unload operations."""

    pallet: Pallet
    movement: PalletMovement
    shuttle: Shuttle


def _with_row_lock(queryset):
    """Apply row-level locking on databases that support SELECT ... FOR UPDATE."""
    if connection.features.has_select_for_update:
        if connection.features.has_select_for_update_of:
            return queryset.select_for_update(of=("self",))
        return queryset.select_for_update()
    return queryset


def _get_transfer_location() -> WarehouseLocation:
    transfer_location = (
        WarehouseLocation.objects.filter(
            code="A1",
            location_type=WarehouseLocation.LocationType.TRANSFER,
        ).first()
        or WarehouseLocation.objects.filter(
            location_type=WarehouseLocation.LocationType.TRANSFER,
        ).first()
    )
    if transfer_location is None:
        raise ResourceNotFoundError(
            "Transfer location (A1) is not configured in the warehouse."
        )
    return transfer_location


def _get_storage_location(location_code: str) -> WarehouseLocation:
    normalized_code = location_code.strip().upper()
    if not normalized_code:
        raise ValidationRuleError("Location code is required.")

    location = _with_row_lock(
        WarehouseLocation.objects.filter(code=normalized_code)
    ).first()
    if location is None:
        raise ResourceNotFoundError(f"Location '{normalized_code}' was not found.")

    if location.location_type != WarehouseLocation.LocationType.STORAGE:
        raise ValidationRuleError(
            f"Location '{location.code}' is a transfer point, not a storage location."
        )
    return location


def _claim_idle_shuttle(shuttle_identifier: str | None = None) -> Shuttle:
    """Atomically claim an IDLE shuttle by transitioning it to BUSY.

    Uses select_for_update() when supported (e.g. PostgreSQL) and an atomic
    conditional UPDATE (... WHERE status='IDLE') so SQLite cannot double-claim
    the same shuttle under concurrent requests.
    """
    if shuttle_identifier is not None:
        normalized_identifier = shuttle_identifier.strip()
        shuttle = _with_row_lock(
            Shuttle.objects.filter(identifier=normalized_identifier)
        ).first()
        if shuttle is None:
            raise ResourceNotFoundError(
                f"Shuttle '{normalized_identifier}' was not found."
            )
        candidates = [shuttle]
    else:
        candidates = list(
            _with_row_lock(Shuttle.objects.order_by("identifier"))
        )
        if not candidates:
            raise ResourceNotFoundError("No shuttle is registered in the warehouse.")

    for shuttle in candidates:
        if shuttle.status != Shuttle.Status.IDLE:
            continue
        updated = Shuttle.objects.filter(
            pk=shuttle.pk,
            status=Shuttle.Status.IDLE,
        ).update(status=Shuttle.Status.BUSY, updated_at=timezone.now())
        if updated == 1:
            shuttle.refresh_from_db()
            return shuttle

    if shuttle_identifier is not None:
        shuttle = candidates[0]
        raise ConflictError(
            f"Shuttle '{shuttle.identifier}' is not available (status: {shuttle.status})."
        )
    raise ConflictError("No idle shuttle is currently available.")


def _release_shuttle(shuttle: Shuttle) -> Shuttle:
    shuttle.status = Shuttle.Status.IDLE
    shuttle.save(update_fields=["status", "updated_at"])
    return shuttle


def load_pallet(
    pallet_number: str,
    barcode: str,
    product_name: str,
    quantity: int,
    location_code: str,
    performed_by,
    shuttle_identifier: str | None = None,
) -> PalletOperationResult:
    """Load a new pallet from transfer point A1 into an available storage location."""
    if performed_by is None:
        raise ValidationRuleError("Authenticated user is required to load a pallet.")

    normalized_pallet_number = pallet_number.strip()
    normalized_barcode = barcode.strip()
    normalized_product_name = product_name.strip()

    if not normalized_pallet_number:
        raise ValidationRuleError("Pallet number is required.")
    if not normalized_barcode:
        raise ValidationRuleError("Barcode is required.")
    if not normalized_product_name:
        raise ValidationRuleError("Product name is required.")
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
        raise ValidationRuleError("Quantity must be an integer of at least 1.")

    try:
        with transaction.atomic():
            transfer_location = _get_transfer_location()
            destination_location = _get_storage_location(location_code)

            if Pallet.objects.filter(pallet_number=normalized_pallet_number).exists():
                raise ConflictError(
                    f"Pallet number '{normalized_pallet_number}' already exists."
                )

            if Pallet.objects.filter(barcode=normalized_barcode).exists():
                raise ConflictError(
                    f"Barcode '{normalized_barcode}' already exists."
                )

            if _with_row_lock(
                Pallet.objects.filter(location=destination_location)
            ).exists():
                raise ConflictError(
                    f"Location '{destination_location.code}' is already occupied."
                )

            shuttle = _claim_idle_shuttle(shuttle_identifier)

            pallet = Pallet(
                pallet_number=normalized_pallet_number,
                barcode=normalized_barcode,
                product_name=normalized_product_name,
                quantity=quantity,
                location=destination_location,
            )
            try:
                pallet.full_clean()
            except DjangoValidationError as exc:
                raise ValidationRuleError("; ".join(exc.messages)) from exc

            pallet.save()

            movement = PalletMovement.objects.create(
                pallet=pallet,
                operation=PalletMovement.Operation.LOAD,
                source_location=transfer_location,
                destination_location=destination_location,
                shuttle=shuttle,
                performed_by=performed_by,
            )

            _release_shuttle(shuttle)

        return PalletOperationResult(pallet=pallet, movement=movement, shuttle=shuttle)
    except IntegrityError as exc:
        raise ConflictError(
            "Unable to load pallet due to a conflicting concurrent update."
        ) from exc


def unload_pallet(
    location_code: str | None = None,
    performed_by=None,
    *,
    pallet_id: UUID | str | None = None,
    shuttle_identifier: str | None = None,
) -> PalletOperationResult:
    """Unload a stored pallet back to transfer point A1 while preserving history."""
    if performed_by is None:
        raise ValidationRuleError("Authenticated user is required to unload a pallet.")
    if location_code is None and pallet_id is None:
        raise ValidationRuleError(
            "Either location_code or pallet_id is required to unload a pallet."
        )

    try:
        with transaction.atomic():
            transfer_location = _get_transfer_location()

            if location_code is not None:
                source_location = _get_storage_location(location_code)
                pallet = _with_row_lock(
                    Pallet.objects.filter(location=source_location)
                ).first()
                if pallet is None:
                    raise ConflictError(
                        f"Location '{source_location.code}' does not contain a pallet."
                    )
                if pallet_id is not None and str(pallet.id) != str(pallet_id):
                    raise ConflictError(
                        f"Location '{source_location.code}' holds a different pallet."
                    )
            else:
                pallet = _with_row_lock(
                    Pallet.objects.select_related("location").filter(id=pallet_id)
                ).first()
                if pallet is None:
                    raise ResourceNotFoundError(f"Pallet '{pallet_id}' was not found.")
                if pallet.location is None:
                    raise ConflictError(
                        f"Pallet '{pallet.pallet_number}' is not currently stored in the warehouse."
                    )
                source_location = _get_storage_location(pallet.location.code)

            shuttle = _claim_idle_shuttle(shuttle_identifier)

            # Atomic conditional update guards against concurrent unloads on SQLite.
            updated = Pallet.objects.filter(
                pk=pallet.pk,
                location=source_location,
            ).update(location=None, updated_at=timezone.now())
            if updated != 1:
                raise ConflictError(
                    f"Location '{source_location.code}' is no longer occupied."
                )

            pallet.refresh_from_db()

            movement = PalletMovement.objects.create(
                pallet=pallet,
                operation=PalletMovement.Operation.UNLOAD,
                source_location=source_location,
                destination_location=transfer_location,
                shuttle=shuttle,
                performed_by=performed_by,
            )

            _release_shuttle(shuttle)

        return PalletOperationResult(pallet=pallet, movement=movement, shuttle=shuttle)
    except IntegrityError as exc:
        raise ConflictError(
            "Unable to unload pallet due to a conflicting concurrent update."
        ) from exc
