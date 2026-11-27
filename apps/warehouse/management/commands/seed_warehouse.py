
from django.core.management.base import BaseCommand

from apps.warehouse.models import WarehouseLocation
from apps.shuttle.models import Shuttle

class Command(BaseCommand):
    help = "Seed initial warehouse locations and shuttle"

    def handle(self, *args, **options):
        self.stdout.write("Seeding warehouse locations...")

        created_count = 0

        for row in "ABCDE":
            for column in range(1, 6):
                code = f"{row}{column}"

                location_type = (
                    WarehouseLocation.LocationType.TRANSFER
                    if code == "A1"
                    else WarehouseLocation.LocationType.STORAGE
                )

                _, created = WarehouseLocation.objects.update_or_create(
                    code=code,
                    defaults={"location_type": location_type},
                )

                if created:
                    created_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Warehouse locations processed. "
                f"{created_count} new locations created."
            )
        )

        shuttle, created = Shuttle.objects.get_or_create(
            identifier="SH-001",
            defaults={
                "status": Shuttle.Status.IDLE,
                "battery_percentage": 100,
            },
        )

        if created:
            self.stdout.write(
                self.style.SUCCESS(f"Created shuttle: {shuttle.identifier}")
            )
        else:
            self.stdout.write(
                f"Shuttle already exists: {shuttle.identifier}"
            )

        self.stdout.write(
            self.style.SUCCESS("Warehouse seeding completed!")
        )
