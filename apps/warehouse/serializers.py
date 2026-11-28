from rest_framework import serializers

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
