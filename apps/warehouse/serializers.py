from rest_framework import serializers

from apps.dashboard.models import WarehouseHistory
from apps.pallets.models import Pallet
from apps.warehouse.models import WarehouseLocation


class PalletSummarySerializer(serializers.ModelSerializer):
    """Compact pallet representation nested inside a warehouse location."""

    class Meta:
        model = Pallet
        fields = [
            "id",
            "pallet_number",
            "barcode",
            "product_name",
            "quantity",
        ]


class WarehouseLocationSerializer(serializers.ModelSerializer):
    """Serializes a warehouse location with occupancy state and nested pallet."""

    is_occupied = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = WarehouseLocation
        fields = [
            "id",
            "code",
            "location_type",
            "is_occupied",
            "pallet",
        ]

    def _get_pallet(self, obj: WarehouseLocation) -> Pallet | None:
        return getattr(obj, "pallet", None)

    def get_is_occupied(self, obj: WarehouseLocation) -> bool:
        return self._get_pallet(obj) is not None

    def get_pallet(self, obj: WarehouseLocation):
        pallet = self._get_pallet(obj)
        if pallet is None:
            return None
        return PalletSummarySerializer(pallet).data


class WarehouseHistorySerializer(serializers.ModelSerializer):
    """Serializes daily warehouse occupancy snapshots (read-only)."""

    occupancy_percentage = serializers.SerializerMethodField()

    class Meta:
        model = WarehouseHistory
        fields = [
            "id",
            "snapshot_date",
            "occupied_count",
            "free_count",
            "occupancy_percentage",
            "created_at",
        ]
        read_only_fields = fields

    def get_occupancy_percentage(self, obj: WarehouseHistory) -> float:
        total = obj.occupied_count + obj.free_count
        if total <= 0:
            return 0.0
        return round((obj.occupied_count / total) * 100, 2)


class WarehouseHistoryCurrentSerializer(serializers.Serializer):
    """Serializes live storage occupancy metrics."""

    total_storage_locations = serializers.IntegerField()
    occupied_locations = serializers.IntegerField()
    available_locations = serializers.IntegerField()
    occupancy_percentage = serializers.FloatField()


class WarehouseHistoryComparisonSerializer(serializers.Serializer):
    """Serializes 7-day occupancy comparison metrics."""

    days_recorded = serializers.IntegerField()
    average_occupied = serializers.FloatField()
    average_free = serializers.FloatField()
    occupied_change_from_first = serializers.IntegerField()
    occupied_change_from_latest = serializers.IntegerField()
    latest_snapshot_date = serializers.DateField(allow_null=True)


class WarehouseHistorySummarySerializer(serializers.Serializer):
    """Serializes current occupancy alongside 7-day history and comparison."""

    current = WarehouseHistoryCurrentSerializer()
    history = WarehouseHistorySerializer(many=True)
    comparison = WarehouseHistoryComparisonSerializer()
