from uuid import UUID

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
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
from apps.shuttle.models import Shuttle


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


PALLET_ORDERING_FIELDS = {
    "pallet_number": "pallet_number",
    "-pallet_number": "-pallet_number",
    "quantity": "quantity",
    "-quantity": "-quantity",
    "location_code": "location__code",
    "-location_code": "-location__code",
    "created_at": "created_at",
    "-created_at": "-created_at",
}


MOVEMENT_ORDERING_FIELDS = {
    "pallet_number": "pallet__pallet_number",
    "-pallet_number": "-pallet__pallet_number",
    "shuttle_identifier": "shuttle__identifier",
    "-shuttle_identifier": "-shuttle__identifier",
    "performed_by_username": "performed_by__username",
    "-performed_by_username": "-performed_by__username",
    "created_at": "created_at",
    "-created_at": "-created_at",
}


class StandardResultsPagination(PageNumberPagination):
    """Shared page-number pagination with optional aggregate summary metadata."""

    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_paginated_response(self, data):
        payload = {
            "count": self.page.paginator.count,
            "next": self.get_next_link(),
            "previous": self.get_previous_link(),
            "results": data,
        }
        summary = getattr(self, "summary", None)
        if summary is not None:
            payload["summary"] = summary
        return Response(payload)


class PalletListView(generics.ListAPIView):
    """List paginated pallets with optional ?q=, ?in_warehouse=, ?ordering=, ?page=, and ?page_size= filters."""

    permission_classes = [IsAuthenticated]
    serializer_class = PalletSerializer
    pagination_class = StandardResultsPagination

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
        ordering = self.request.query_params.get("ordering")
        if ordering:
            mapped_ordering = PALLET_ORDERING_FIELDS.get(ordering)
            if mapped_ordering is None:
                raise ValidationError(
                    {
                        "ordering": (
                            "Invalid ordering field. Allowed values: "
                            + ", ".join(sorted(PALLET_ORDERING_FIELDS))
                        )
                    }
                )
            queryset = queryset.order_by(mapped_ordering, "-created_at")
        return queryset

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        aggregates = Pallet.objects.aggregate(
            total_pallets=Count("id"),
            in_warehouse_count=Count("id", filter=Q(location__isnull=False)),
            total_quantity=Coalesce(Sum("quantity"), 0),
        )
        total_pallets = aggregates["total_pallets"]
        in_warehouse_count = aggregates["in_warehouse_count"]
        summary = {
            "total_pallets": total_pallets,
            "in_warehouse_count": in_warehouse_count,
            "unloaded_count": total_pallets - in_warehouse_count,
            "total_quantity": aggregates["total_quantity"],
        }

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            self.paginator.summary = summary
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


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
    """List paginated pallet movement history with optional filters, ordering, and summary."""

    permission_classes = [IsAuthenticated]
    serializer_class = PalletMovementSerializer
    pagination_class = StandardResultsPagination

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

        shuttle_id = self.request.query_params.get("shuttle_id")
        if shuttle_id:
            try:
                UUID(shuttle_id)
            except ValueError as exc:
                raise ValidationError({"shuttle_id": "Must be a valid UUID."}) from exc
            queryset = queryset.filter(shuttle_id=shuttle_id)

        operation = self.request.query_params.get("operation")
        if operation:
            queryset = queryset.filter(operation=operation.upper())

        pallet_number = self.request.query_params.get("pallet_number")
        if pallet_number:
            queryset = queryset.filter(
                pallet__pallet_number__icontains=pallet_number.strip()
            )

        shuttle_identifier = self.request.query_params.get("shuttle_identifier")
        if shuttle_identifier:
            queryset = queryset.filter(
                shuttle__identifier=shuttle_identifier.strip()
            )

        operator = self.request.query_params.get("operator")
        if operator:
            queryset = queryset.filter(
                performed_by__username=operator.strip()
            )

        date_from = self.request.query_params.get("date_from")
        if date_from:
            parsed_from = parse_date(date_from)
            if parsed_from is None:
                raise ValidationError(
                    {"date_from": "Must be a valid YYYY-MM-DD date."}
                )
            queryset = queryset.filter(created_at__date__gte=parsed_from)

        date_to = self.request.query_params.get("date_to")
        if date_to:
            parsed_to = parse_date(date_to)
            if parsed_to is None:
                raise ValidationError(
                    {"date_to": "Must be a valid YYYY-MM-DD date."}
                )
            queryset = queryset.filter(created_at__date__lte=parsed_to)

        ordering = self.request.query_params.get("ordering")
        if ordering:
            mapped_ordering = MOVEMENT_ORDERING_FIELDS.get(ordering)
            if mapped_ordering is None:
                raise ValidationError(
                    {
                        "ordering": (
                            "Invalid ordering field. Allowed values: "
                            + ", ".join(sorted(MOVEMENT_ORDERING_FIELDS))
                        )
                    }
                )
            queryset = queryset.order_by(mapped_ordering, "-created_at")

        return queryset

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        today = timezone.localdate()
        aggregates = PalletMovement.objects.aggregate(
            total=Count("id"),
            load_count=Count("id", filter=Q(operation=PalletMovement.Operation.LOAD)),
            unload_count=Count(
                "id", filter=Q(operation=PalletMovement.Operation.UNLOAD)
            ),
            today_count=Count("id", filter=Q(created_at__date=today)),
        )
        shuttle_options = list(
            Shuttle.objects.order_by("identifier").values_list("identifier", flat=True)
        )
        operator_options = list(
            PalletMovement.objects.order_by("performed_by__username")
            .values_list("performed_by__username", flat=True)
            .distinct()
        )
        summary = {
            "total": aggregates["total"],
            "load_count": aggregates["load_count"],
            "unload_count": aggregates["unload_count"],
            "today_count": aggregates["today_count"],
            "shuttle_options": shuttle_options,
            "operator_options": operator_options,
        }

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            self.paginator.summary = summary
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
