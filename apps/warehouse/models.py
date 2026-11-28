import uuid
from django.db import models

class WarehouseLocation(models.Model):
    class LocationType(models.TextChoices):
        TRANSFER = "TRANSFER", "Transfer Point"
        STORAGE = "STORAGE", "Storage"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=2, unique=True)
    location_type = models.CharField(max_length=10, choices=LocationType.choices)

    created_at = models.DateTimeField(auto_now_add=True)

    objects = models.Manager()

    def __str__(self):
        return f"{self.code} ({self.location_type})"

    class Meta:
        ordering = ["code"]


