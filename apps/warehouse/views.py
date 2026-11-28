from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from apps.warehouse.models import WarehouseLocation
from apps.warehouse.serializers import WarehouseLocationSerializer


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
