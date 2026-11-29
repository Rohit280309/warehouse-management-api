from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.dashboard.models import WarehouseHistory
from apps.warehouse.models import WarehouseLocation
from apps.warehouse.serializers import (
    WarehouseHistorySerializer,
    WarehouseHistorySummarySerializer,
    WarehouseLocationSerializer,
)
from apps.warehouse.services import get_storage_occupancy_metrics

DEFAULT_HISTORY_DAYS = 7


def _get_latest_history(days: int = DEFAULT_HISTORY_DAYS) -> list[WarehouseHistory]:
    """Return the latest N daily snapshots ordered chronologically."""
    latest_desc = list(WarehouseHistory.objects.order_by("-snapshot_date")[:days])
    return list(reversed(latest_desc))


class BaseWarehouseLocationView:
    """Shared configuration for read-only warehouse location endpoints."""

    permission_classes = [IsAuthenticated]
    serializer_class = WarehouseLocationSerializer
    queryset = WarehouseLocation.objects.select_related("pallet").all()


class WarehouseLocationListView(BaseWarehouseLocationView, generics.ListAPIView):
    """Return all warehouse locations (including transfer point A1)."""


class WarehouseLocationDetailView(BaseWarehouseLocationView, generics.RetrieveAPIView):
    """Return a single warehouse location looked up by its code."""

    lookup_field = "code"

    def get_object(self):
        queryset = self.filter_queryset(self.get_queryset())
        code = self.kwargs[self.lookup_field].upper()
        obj = get_object_or_404(queryset, code=code)
        self.check_object_permissions(self.request, obj)
        return obj


class AvailableWarehouseLocationListView(BaseWarehouseLocationView, generics.ListAPIView):
    """Return unoccupied storage locations (excluding transfer points)."""

    queryset = WarehouseLocation.objects.select_related("pallet").filter(
        location_type=WarehouseLocation.LocationType.STORAGE,
        pallet__isnull=True,
    )


class OccupiedWarehouseLocationListView(BaseWarehouseLocationView, generics.ListAPIView):
    """Return occupied storage locations with their stored pallets."""

    queryset = WarehouseLocation.objects.select_related("pallet").filter(
        location_type=WarehouseLocation.LocationType.STORAGE,
        pallet__isnull=False,
    )


class WarehouseHistoryListView(generics.ListAPIView):
    """Return the latest 7 daily warehouse occupancy snapshots (read-only)."""

    permission_classes = [IsAuthenticated]
    serializer_class = WarehouseHistorySerializer

    def get_queryset(self):
        return _get_latest_history()


class WarehouseHistorySummaryView(APIView):
    """Return current occupancy and a 7-day snapshot comparison (read-only)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        current = get_storage_occupancy_metrics()
        history = _get_latest_history()
        days_recorded = len(history)

        if days_recorded > 0:
            average_occupied = round(
                sum(entry.occupied_count for entry in history) / days_recorded, 2
            )
            average_free = round(
                sum(entry.free_count for entry in history) / days_recorded, 2
            )
            occupied_change_from_first = (
                current["occupied_locations"] - history[0].occupied_count
            )
            occupied_change_from_latest = (
                current["occupied_locations"] - history[-1].occupied_count
            )
            latest_snapshot_date = history[-1].snapshot_date
        else:
            average_occupied = 0.0
            average_free = 0.0
            occupied_change_from_first = 0
            occupied_change_from_latest = 0
            latest_snapshot_date = None

        payload = {
            "current": current,
            "history": history,
            "comparison": {
                "days_recorded": days_recorded,
                "average_occupied": average_occupied,
                "average_free": average_free,
                "occupied_change_from_first": occupied_change_from_first,
                "occupied_change_from_latest": occupied_change_from_latest,
                "latest_snapshot_date": latest_snapshot_date,
            },
        }
        serializer = WarehouseHistorySummarySerializer(payload)
        return Response(serializer.data, status=status.HTTP_200_OK)
