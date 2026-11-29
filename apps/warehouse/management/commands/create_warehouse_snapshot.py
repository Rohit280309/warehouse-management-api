from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.warehouse.services import create_warehouse_snapshot_record


class Command(BaseCommand):
    help = "Create or update the daily warehouse occupancy snapshot"

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            type=str,
            help="Optional snapshot date in YYYY-MM-DD format (defaults to today).",
        )

    def handle(self, *args, **options):
        raw_date = options.get("date")
        snapshot_date = None
        if raw_date:
            try:
                snapshot_date = date.fromisoformat(raw_date)
            except ValueError as exc:
                raise CommandError(
                    f"Invalid date '{raw_date}'. Expected YYYY-MM-DD format."
                ) from exc

        snapshot, created = create_warehouse_snapshot_record(snapshot_date=snapshot_date)
        action = "Created" if created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"{action} warehouse snapshot for {snapshot.snapshot_date}: "
                f"{snapshot.occupied_count} occupied, {snapshot.free_count} free."
            )
        )
