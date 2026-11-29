from rest_framework import serializers

from apps.shuttle.models import Shuttle


class ShuttleSerializer(serializers.ModelSerializer):
    """Serializes shuttle state, battery percentage, and timestamps."""

    class Meta:
        model = Shuttle
        fields = [
            "id",
            "identifier",
            "status",
            "battery_percentage",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "identifier",
            "created_at",
            "updated_at",
        ]


class ShuttleStatusUpdateSerializer(serializers.Serializer):
    """Validates shuttle operational status updates."""

    status = serializers.ChoiceField(
        choices=Shuttle.Status.choices,
        required=True,
    )


class ShuttleBatteryUpdateSerializer(serializers.Serializer):
    """Validates shuttle battery percentage updates (0-100)."""

    battery_percentage = serializers.IntegerField(
        min_value=0,
        max_value=100,
        required=True,
    )
