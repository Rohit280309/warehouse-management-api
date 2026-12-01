import os
from io import StringIO
from typing import TYPE_CHECKING, cast
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

if TYPE_CHECKING:
    from apps.accounts.models import User as AccountsUser


class BootstrapAdminCommandTests(TestCase):
    """Tests for the idempotent bootstrap_admin management command."""

    def test_creates_admin_user_with_hashed_password_and_hides_secrets(self):
        User = cast("type[AccountsUser]", get_user_model())
        stdout = StringIO()
        secret_password = "Str0ng!Bootstrap#Password99"

        with patch.dict(
            os.environ,
            {
                "BOOTSTRAP_ADMIN_USERNAME": "prod_admin",
                "BOOTSTRAP_ADMIN_EMAIL": "admin@warehouse.example",
                "BOOTSTRAP_ADMIN_PASSWORD": secret_password,
            },
            clear=False,
        ):
            call_command("bootstrap_admin", stdout=stdout)

        user = User.objects.get(username="prod_admin")
        self.assertEqual(user.email, "admin@warehouse.example")
        self.assertEqual(user.role, User.Role.ADMIN)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_active)
        self.assertNotEqual(user.password, secret_password)
        self.assertTrue(user.check_password(secret_password))

        output = stdout.getvalue()
        self.assertIn("prod_admin", output)
        self.assertNotIn(secret_password, output)

    def test_fails_clearly_when_required_env_vars_are_missing(self):
        User = cast("type[AccountsUser]", get_user_model())
        base_env = {
            "BOOTSTRAP_ADMIN_USERNAME": "prod_admin",
            "BOOTSTRAP_ADMIN_EMAIL": "admin@warehouse.example",
            "BOOTSTRAP_ADMIN_PASSWORD": "Str0ng!Bootstrap#Password99",
        }

        for missing_var in (
            "BOOTSTRAP_ADMIN_USERNAME",
            "BOOTSTRAP_ADMIN_EMAIL",
            "BOOTSTRAP_ADMIN_PASSWORD",
        ):
            env_without_one = {**base_env, missing_var: "   "}
            with patch.dict(os.environ, env_without_one, clear=False):
                with self.assertRaises(CommandError) as ctx:
                    call_command("bootstrap_admin")
            self.assertIn(missing_var, str(ctx.exception))

        self.assertEqual(User.objects.count(), 0)

    def test_repeated_execution_is_idempotent_and_never_overwrites_password(self):
        User = cast("type[AccountsUser]", get_user_model())
        initial_password = "Initial!Password#123"
        rotated_password = "Rotated!Password#456"

        with patch.dict(
            os.environ,
            {
                "BOOTSTRAP_ADMIN_USERNAME": "prod_admin",
                "BOOTSTRAP_ADMIN_EMAIL": "admin@warehouse.example",
                "BOOTSTRAP_ADMIN_PASSWORD": initial_password,
            },
            clear=False,
        ):
            call_command("bootstrap_admin", stdout=StringIO())

        user = User.objects.get(username="prod_admin")
        user.set_password(rotated_password)
        user.save(update_fields=["password"])

        second_stdout = StringIO()
        new_env_password = "Different!Deploy#Password789"
        with patch.dict(
            os.environ,
            {
                "BOOTSTRAP_ADMIN_USERNAME": "prod_admin",
                "BOOTSTRAP_ADMIN_EMAIL": "other@warehouse.example",
                "BOOTSTRAP_ADMIN_PASSWORD": new_env_password,
            },
            clear=False,
        ):
            call_command("bootstrap_admin", stdout=second_stdout)

        self.assertEqual(User.objects.filter(username="prod_admin").count(), 1)
        refreshed = User.objects.get(username="prod_admin")
        self.assertTrue(refreshed.check_password(rotated_password))
        self.assertFalse(refreshed.check_password(new_env_password))
        self.assertEqual(refreshed.email, "admin@warehouse.example")

        output = second_stdout.getvalue()
        self.assertIn("already exists", output)
        self.assertNotIn(new_env_password, output)
        self.assertNotIn(rotated_password, output)
