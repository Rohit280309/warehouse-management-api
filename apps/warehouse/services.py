from datetime import date

from django.utils import timezone

from apps.dashboard.models import WarehouseHistory
from apps.warehouse.models import WarehouseLocation


def get_storage_occupancy_metrics() -> dict:
    """Calculate live storage occupancy metrics excluding transfer locations (A1)."""
    storage_locations = WarehouseLocation.objects.filter(
        location_type=WarehouseLocation.LocationType.STORAGE,
    )
    total_storage_locations = storage_locations.count()
    occupied_locations = storage_locations.filter(pallet__isnull=False).count()
    available_locations = storage_locations.filter(pallet__isnull=True).count()
    occupancy_percentage = (
        round((occupied_locations / total_storage_locations) * 100, 2)
        if total_storage_locations > 0
        else 0.0
    )
    return {
        "total_storage_locations": total_storage_locations,
        "occupied_locations": occupied_locations,
        "available_locations": available_locations,
        "occupancy_percentage": occupancy_percentage,
    }


def create_warehouse_snapshot_record(
    snapshot_date: date | None = None,
) -> tuple[WarehouseHistory, bool]:
    """Create or update a daily WarehouseHistory snapshot idempotently."""
    target_date = snapshot_date or timezone.localdate()
    metrics = get_storage_occupancy_metrics()
    return WarehouseHistory.objects.update_or_create(
        snapshot_date=target_date,
        defaults={
            "occupied_count": metrics["occupied_locations"],
            "free_count": metrics["available_locations"],
        },
    )
