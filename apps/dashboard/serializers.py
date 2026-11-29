from rest_framework import serializers

from apps.pallets.serializers import PalletMovementSerializer
from apps.shuttle.serializers import ShuttleSerializer


class DashboardOccupancySerializer(serializers.Serializer):
    """Serializes storage capacity and occupancy metrics (excluding transfer point A1)."""

    total_storage_locations = serializers.IntegerField()
    occupied_locations = serializers.IntegerField()
    available_locations = serializers.IntegerField()
    occupancy_percentage = serializers.FloatField()


class DashboardShuttleSerializer(serializers.Serializer):
    """Serializes shuttle status and battery summary for the dashboard."""

    shuttle_status = serializers.CharField(allow_null=True)
    battery_percentage = serializers.IntegerField(allow_null=True)
    shuttle = ShuttleSerializer(allow_null=True)
    shuttles = ShuttleSerializer(many=True)


class DashboardSerializer(DashboardOccupancySerializer):
    """Serializes overall dashboard KPIs, shuttle summary, and recent movements."""

    total_pallets = serializers.IntegerField()
    shuttle_status = serializers.CharField(allow_null=True)
    battery_percentage = serializers.IntegerField(allow_null=True)
    shuttle = ShuttleSerializer(allow_null=True)
    recent_movements = PalletMovementSerializer(many=True)
