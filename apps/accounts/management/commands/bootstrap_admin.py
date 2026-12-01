import os
from typing import TYPE_CHECKING, cast

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

if TYPE_CHECKING:
    from apps.accounts.models import User as AccountsUser


class Command(BaseCommand):
    help = "Idempotently bootstrap the initial ADMIN user from environment variables."

    def handle(self, *args, **options):
        required_vars = (
            "BOOTSTRAP_ADMIN_USERNAME",
            "BOOTSTRAP_ADMIN_EMAIL",
            "BOOTSTRAP_ADMIN_PASSWORD",
        )
        raw_values = {name: os.getenv(name, "") for name in required_vars}
        missing = [
            name for name, value in raw_values.items() if not value.strip()
        ]
        if missing:
            raise CommandError(
                "Missing required environment variable(s): "
                + ", ".join(missing)
                + "."
            )

        username = raw_values["BOOTSTRAP_ADMIN_USERNAME"].strip()
        email = raw_values["BOOTSTRAP_ADMIN_EMAIL"].strip()
        password = raw_values["BOOTSTRAP_ADMIN_PASSWORD"]

        User = cast("type[AccountsUser]", get_user_model())
        skip_message = (
            f"User '{username}' already exists. Skipping admin bootstrap."
        )

        if User.objects.filter(username=username).exists():
            self.stdout.write(skip_message)
            return

        try:
            with transaction.atomic():
                if User.objects.filter(username=username).exists():
                    self.stdout.write(skip_message)
                    return

                User.objects.create_user(
                    username=username,
                    email=email,
                    password=password,
                    role=User.Role.ADMIN,
                    is_staff=True,
                    is_superuser=True,
                )
        except IntegrityError:
            if User.objects.filter(username=username).exists():
                self.stdout.write(skip_message)
                return
            raise

        self.stdout.write(
            self.style.SUCCESS(f"Bootstrapped initial admin user '{username}'.")
        )
