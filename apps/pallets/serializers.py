from rest_framework import serializers

from apps.pallets.models import Pallet, PalletMovement


class LoadPalletSerializer(serializers.Serializer):
    """Validates request payload for loading a pallet into storage."""

    pallet_number = serializers.CharField(max_length=50)
    barcode = serializers.CharField(max_length=100)
    product_name = serializers.CharField(max_length=255)
    quantity = serializers.IntegerField(min_value=1)
    location_code = serializers.CharField(max_length=10)
    shuttle_identifier = serializers.CharField(
        max_length=50,
        required=False,
        allow_null=True,
        default=None,
    )


class UnloadPalletSerializer(serializers.Serializer):
    """Validates request payload for unloading a pallet back to A1."""

    location_code = serializers.CharField(
        max_length=10,
        required=False,
        allow_null=True,
        default=None,
    )
    pallet_id = serializers.UUIDField(
        required=False,
        allow_null=True,
        default=None,
    )
    shuttle_identifier = serializers.CharField(
        max_length=50,
        required=False,
        allow_null=True,
        default=None,
    )

    def validate(self, attrs):
        if not attrs.get("location_code") and not attrs.get("pallet_id"):
            raise serializers.ValidationError(
                "Either location_code or pallet_id is required."
            )
        return attrs


class PalletMovementSerializer(serializers.ModelSerializer):
    """Serializes a pallet movement record with readable location/user/shuttle labels."""

    pallet_id = serializers.UUIDField(source="pallet.id", read_only=True)
    pallet_number = serializers.CharField(source="pallet.pallet_number", read_only=True)
    barcode = serializers.CharField(source="pallet.barcode", read_only=True)
    source_location_code = serializers.CharField(
        source="source_location.code",
        read_only=True,
    )
    destination_location_code = serializers.CharField(
        source="destination_location.code",
        read_only=True,
    )
    shuttle_identifier = serializers.CharField(
        source="shuttle.identifier",
        read_only=True,
    )
    performed_by_username = serializers.CharField(
        source="performed_by.username",
        read_only=True,
    )

    class Meta:
        model = PalletMovement
        fields = [
            "id",
            "pallet_id",
            "pallet_number",
            "barcode",
            "operation",
            "source_location",
            "source_location_code",
            "destination_location",
            "destination_location_code",
            "shuttle",
            "shuttle_identifier",
            "performed_by",
            "performed_by_username",
            "created_at",
        ]


class PalletSerializer(serializers.ModelSerializer):
    """Serializes a pallet and its current warehouse storage location."""

    location_code = serializers.CharField(
        source="location.code",
        read_only=True,
        allow_null=True,
    )
    is_in_warehouse = serializers.BooleanField(read_only=True)

    class Meta:
        model = Pallet
        fields = [
            "id",
            "pallet_number",
            "barcode",
            "product_name",
            "quantity",
            "location",
            "location_code",
            "is_in_warehouse",
            "created_at",
            "updated_at",
        ]


class PalletDetailSerializer(PalletSerializer):
    """Serializes a pallet along with its movement history."""

    movements = PalletMovementSerializer(many=True, read_only=True)

    class Meta(PalletSerializer.Meta):
        fields = PalletSerializer.Meta.fields + ["movements"]
