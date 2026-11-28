
import uuid
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

class Pallet(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    pallet_number = models.CharField(
        max_length=50,
        unique=True,
    )

    barcode = models.CharField(
        max_length=100,
        unique=True,
    )

    product_name = models.CharField(max_length=255)

    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )

    location = models.OneToOneField(
        "warehouse.WarehouseLocation",
        on_delete=models.PROTECT,
        related_name="pallet",
        null=True,
        blank=True,
        limit_choices_to={"location_type": "STORAGE"},
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = models.Manager()

    def __str__(self) -> str:
        return self.pallet_number

    @property
    def is_in_warehouse(self):
        return self.location is not None

    class Meta:
        ordering = ["-created_at"]


class PalletMovement(models.Model):
    class Operation(models.TextChoices):
        LOAD = "LOAD", "Load"
        UNLOAD = "UNLOAD", "Unload"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    pallet = models.ForeignKey(
        Pallet,
        on_delete=models.PROTECT,
        related_name="movements",
    )

    operation = models.CharField(
        max_length=10,
        choices=Operation.choices,
    )

    source_location = models.ForeignKey(
        "warehouse.WarehouseLocation",
        on_delete=models.PROTECT,
        related_name="outgoing_movements",
    )

    destination_location = models.ForeignKey(
        "warehouse.WarehouseLocation",
        on_delete=models.PROTECT,
        related_name="incoming_movements",
    )

    shuttle = models.ForeignKey(
        "shuttle.Shuttle",
        on_delete=models.PROTECT,
        related_name="movements",
    )

    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="pallet_movements",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    objects = models.Manager()

    def __str__(self):
        return f"{self.operation} - {self.pallet.pallet_number}"

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["created_at"]),
            models.Index(fields=["operation"]),
        ]
