from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.dashboard.serializers import (
    DashboardOccupancySerializer,
    DashboardSerializer,
    DashboardShuttleSerializer,
)
from apps.pallets.models import Pallet, PalletMovement
from apps.pallets.serializers import PalletMovementSerializer
from apps.shuttle.models import Shuttle
from apps.warehouse.models import WarehouseLocation

DEFAULT_RECENT_MOVEMENTS_LIMIT = 10
MAX_RECENT_MOVEMENTS_LIMIT = 50


def _get_occupancy_metrics() -> dict:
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


def _get_shuttle_summary() -> dict:
    shuttles = list(Shuttle.objects.order_by("identifier"))
    primary_shuttle = shuttles[0] if shuttles else None
    return {
        "shuttle_status": primary_shuttle.status if primary_shuttle else None,
        "battery_percentage": (
            primary_shuttle.battery_percentage if primary_shuttle else None
        ),
        "shuttle": primary_shuttle,
        "shuttles": shuttles,
    }


def _parse_limit(request) -> int:
    raw_limit = request.query_params.get("limit")
    if raw_limit is None:
        return DEFAULT_RECENT_MOVEMENTS_LIMIT
    try:
        limit = int(raw_limit)
    except ValueError as exc:
        raise ValidationError({"limit": "Must be a positive integer."}) from exc
    if limit < 1:
        raise ValidationError({"limit": "Must be at least 1."})
    return min(limit, MAX_RECENT_MOVEMENTS_LIMIT)


def _get_recent_movements(limit: int):
    return PalletMovement.objects.select_related(
        "pallet",
        "source_location",
        "destination_location",
        "shuttle",
        "performed_by",
    )[:limit]


class DashboardView(APIView):
    """Return aggregated KPI metrics, shuttle summary, and recent movements."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        occupancy = _get_occupancy_metrics()
        shuttle_summary = _get_shuttle_summary()
        recent_movements = _get_recent_movements(_parse_limit(request))

        payload = {
            "total_pallets": Pallet.objects.count(),
            **occupancy,
            "shuttle_status": shuttle_summary["shuttle_status"],
            "battery_percentage": shuttle_summary["battery_percentage"],
            "shuttle": shuttle_summary["shuttle"],
            "recent_movements": recent_movements,
        }
        serializer = DashboardSerializer(payload)
        return Response(serializer.data, status=status.HTTP_200_OK)


class DashboardRecentMovementsView(APIView):
    """Return recent pallet movement activity for the dashboard."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        movements = _get_recent_movements(_parse_limit(request))
        serializer = PalletMovementSerializer(movements, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class DashboardOccupancyView(APIView):
    """Return storage occupancy metrics (excluding transfer point A1)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = DashboardOccupancySerializer(_get_occupancy_metrics())
        return Response(serializer.data, status=status.HTTP_200_OK)


class DashboardShuttleView(APIView):
    """Return shuttle status and battery summary for the dashboard."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = DashboardShuttleSerializer(_get_shuttle_summary())
        return Response(serializer.data, status=status.HTTP_200_OK)
