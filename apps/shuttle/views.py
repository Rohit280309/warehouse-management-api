from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.shuttle.models import Shuttle
from apps.shuttle.permissions import IsAdmin
from apps.shuttle.serializers import (
    ShuttleBatteryUpdateSerializer,
    ShuttleSerializer,
    ShuttleStatusUpdateSerializer,
)


def _update_shuttle_field(request, shuttle_id, serializer_cls, field_name: str) -> Response:
    shuttle = get_object_or_404(Shuttle, id=shuttle_id)
    serializer = serializer_cls(data=request.data)
    serializer.is_valid(raise_exception=True)
    setattr(shuttle, field_name, serializer.validated_data[field_name])
    shuttle.save(update_fields=[field_name, "updated_at"])
    return Response(ShuttleSerializer(shuttle).data, status=status.HTTP_200_OK)


class ShuttleListView(generics.ListAPIView):
    """List all shuttles."""

    permission_classes = [IsAuthenticated]
    serializer_class = ShuttleSerializer
    queryset = Shuttle.objects.all()


class ShuttleDetailView(generics.RetrieveAPIView):
    """Retrieve details for a single shuttle."""

    permission_classes = [IsAuthenticated]
    serializer_class = ShuttleSerializer
    queryset = Shuttle.objects.all()
    lookup_field = "id"


class ShuttleStatusUpdateView(APIView):
    """Allow Admin users to update shuttle operational status."""

    permission_classes = [IsAuthenticated, IsAdmin]

    def patch(self, request, id):
        return _update_shuttle_field(
            request,
            id,
            ShuttleStatusUpdateSerializer,
            "status",
        )


class ShuttleBatteryUpdateView(APIView):
    """Allow Admin users to update shuttle battery percentage."""

    permission_classes = [IsAuthenticated, IsAdmin]

    def patch(self, request, id):
        return _update_shuttle_field(
            request,
            id,
            ShuttleBatteryUpdateSerializer,
            "battery_percentage",
        )
