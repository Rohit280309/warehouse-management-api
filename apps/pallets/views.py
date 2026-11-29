from uuid import UUID

from django.db.models import Q
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdminOrTechnician
from apps.pallets.models import Pallet, PalletMovement
from apps.pallets.serializers import (
    LoadPalletSerializer,
    PalletDetailSerializer,
    PalletMovementSerializer,
    PalletSerializer,
    UnloadPalletSerializer,
)
from apps.pallets.services import PalletServiceError, load_pallet, unload_pallet


def _operation_response(result, message: str, http_status: int) -> Response:
    return Response(
        {
            "message": message,
            "pallet": PalletSerializer(result.pallet).data,
            "movement": PalletMovementSerializer(result.movement).data,
        },
        status=http_status,
    )


class LoadPalletView(APIView):
    """Load a pallet from transfer point A1 into a free storage location."""

    permission_classes = [IsAuthenticated, IsAdminOrTechnician]

    def post(self, request):
        serializer = LoadPalletSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            result = load_pallet(
                pallet_number=data["pallet_number"],
                barcode=data["barcode"],
                product_name=data["product_name"],
                quantity=data["quantity"],
                location_code=data["location_code"],
                performed_by=request.user,
                shuttle_identifier=data.get("shuttle_identifier"),
            )
        except PalletServiceError as exc:
            return Response({"detail": str(exc)}, status=exc.status_code)

        return _operation_response(
            result,
            message="Pallet loaded successfully.",
            http_status=status.HTTP_201_CREATED,
        )


class UnloadPalletView(APIView):
    """Unload a pallet from storage back to transfer point A1."""

    permission_classes = [IsAuthenticated, IsAdminOrTechnician]

    def post(self, request):
        serializer = UnloadPalletSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            result = unload_pallet(
                location_code=data.get("location_code"),
                pallet_id=data.get("pallet_id"),
                performed_by=request.user,
                shuttle_identifier=data.get("shuttle_identifier"),
            )
        except PalletServiceError as exc:
            return Response({"detail": str(exc)}, status=exc.status_code)

        return _operation_response(
            result,
            message="Pallet unloaded successfully.",
            http_status=status.HTTP_200_OK,
        )


class PalletListView(generics.ListAPIView):
    """List pallets with optional search (?q=) and occupancy (?in_warehouse=) filters."""

    permission_classes = [IsAuthenticated]
    serializer_class = PalletSerializer

    def get_queryset(self):
        queryset = Pallet.objects.select_related("location").all()
        query = self.request.query_params.get("q")
        if query:
            queryset = queryset.filter(
                Q(pallet_number__icontains=query)
                | Q(barcode__icontains=query)
                | Q(product_name__icontains=query)
            )
        in_warehouse = self.request.query_params.get("in_warehouse")
        if in_warehouse is not None:
            lowered = in_warehouse.lower()
            if lowered == "true":
                queryset = queryset.filter(location__isnull=False)
            elif lowered == "false":
                queryset = queryset.filter(location__isnull=True)
        return queryset


class PalletDetailView(generics.RetrieveAPIView):
    """Retrieve a single pallet and its movement history."""

    permission_classes = [IsAuthenticated]
    serializer_class = PalletDetailSerializer
    lookup_field = "id"
    queryset = Pallet.objects.select_related("location").prefetch_related(
        "movements__pallet",
        "movements__source_location",
        "movements__destination_location",
        "movements__shuttle",
        "movements__performed_by",
    )


class PalletMovementListView(generics.ListAPIView):
    """List pallet movement history with optional ?pallet_id= and ?operation= filters."""

    permission_classes = [IsAuthenticated]
    serializer_class = PalletMovementSerializer

    def get_queryset(self):
        queryset = PalletMovement.objects.select_related(
            "pallet",
            "source_location",
            "destination_location",
            "shuttle",
            "performed_by",
        ).all()
        pallet_id = self.request.query_params.get("pallet_id")
        if pallet_id:
            try:
                UUID(pallet_id)
            except ValueError as exc:
                raise ValidationError({"pallet_id": "Must be a valid UUID."}) from exc
            queryset = queryset.filter(pallet_id=pallet_id)
        operation = self.request.query_params.get("operation")
        if operation:
            queryset = queryset.filter(operation=operation.upper())
        return queryset
