
import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class WarehouseHistory(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    snapshot_date = models.DateField(unique=True)

    occupied_count = models.PositiveSmallIntegerField(
        validators=[
            MinValueValidator(0),
            MaxValueValidator(24),
        ],
    )

    free_count = models.PositiveSmallIntegerField(
        validators=[
            MinValueValidator(0),
            MaxValueValidator(24),
        ],
    )

    created_at = models.DateTimeField(auto_now_add=True)

    objects = models.Manager()

    def __str__(self):
        return f"{self.snapshot_date} - {self.occupied_count}/24 occupied"

    class Meta:
        ordering = ["snapshot_date"]
