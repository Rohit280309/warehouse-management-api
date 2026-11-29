from uuid import uuid4

from django.core.management import call_command
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.shuttle.models import Shuttle


class ShuttleAPITests(APITestCase):
    """Tests for shuttle list, detail, status/battery updates, permissions, and pallet gating."""

    def setUp(self):
        call_command("seed_warehouse")
        self.admin = User.objects.create_user(
            username="admin1",
            password="test-password-123",
            role=User.Role.ADMIN,
        )
        self.technician = User.objects.create_user(
            username="tech1",
            password="test-password-123",
            role=User.Role.TECHNICIAN,
        )
        self.auditor = User.objects.create_user(
            username="auditor1",
            password="test-password-123",
            role=User.Role.AUDITOR,
        )
        self.shuttle = Shuttle.objects.get(identifier="SH-001")

    def test_requires_authentication(self):
        self.assertEqual(
            self.client.get("/api/v1/shuttle/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/shuttle/{self.shuttle.id}/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/shuttle/{self.shuttle.id}/status/",
                {"status": "OFFLINE"},
                format="json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/shuttle/{self.shuttle.id}/battery/",
                {"battery_percentage": 50},
                format="json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_all_authenticated_roles_can_view_shuttles(self):
        expected_keys = {
            "id",
            "identifier",
            "status",
            "battery_percentage",
            "created_at",
            "updated_at",
        }
        for user in (self.admin, self.technician, self.auditor):
            self.client.force_authenticate(user=user)
            list_resp = self.client.get("/api/v1/shuttle/")
            self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
            self.assertEqual(len(list_resp.data), 1)
            self.assertEqual(set(list_resp.data[0].keys()), expected_keys)
            self.assertEqual(list_resp.data[0]["identifier"], "SH-001")

            detail_resp = self.client.get(f"/api/v1/shuttle/{self.shuttle.id}/")
            self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
            self.assertEqual(set(detail_resp.data.keys()), expected_keys)
            self.assertEqual(detail_resp.data["status"], "IDLE")
            self.assertEqual(detail_resp.data["battery_percentage"], 100)

        missing_resp = self.client.get(f"/api/v1/shuttle/{uuid4()}/")
        self.assertEqual(missing_resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_only_admin_can_update_status_and_battery(self):
        for user in (self.technician, self.auditor):
            self.client.force_authenticate(user=user)
            status_resp = self.client.patch(
                f"/api/v1/shuttle/{self.shuttle.id}/status/",
                {"status": "OFFLINE"},
                format="json",
            )
            self.assertEqual(status_resp.status_code, status.HTTP_403_FORBIDDEN)

            battery_resp = self.client.patch(
                f"/api/v1/shuttle/{self.shuttle.id}/battery/",
                {"battery_percentage": 50},
                format="json",
            )
            self.assertEqual(battery_resp.status_code, status.HTTP_403_FORBIDDEN)

        self.shuttle.refresh_from_db()
        self.assertEqual(self.shuttle.status, Shuttle.Status.IDLE)
        self.assertEqual(self.shuttle.battery_percentage, 100)

    def test_admin_update_status_validation_and_transitions(self):
        self.client.force_authenticate(user=self.admin)

        for target_status in ("BUSY", "OFFLINE", "IDLE"):
            resp = self.client.patch(
                f"/api/v1/shuttle/{self.shuttle.id}/status/",
                {"status": target_status},
                format="json",
            )
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            self.assertEqual(resp.data["status"], target_status)

        for invalid_payload in ({}, {"status": "CHARGING"}, {"status": None}):
            resp = self.client.patch(
                f"/api/v1/shuttle/{self.shuttle.id}/status/",
                invalid_payload,
                format="json",
            )
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

        put_resp = self.client.put(
            f"/api/v1/shuttle/{self.shuttle.id}/status/",
            {"status": "OFFLINE"},
            format="json",
        )
        self.assertEqual(put_resp.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

        missing_resp = self.client.patch(
            f"/api/v1/shuttle/{uuid4()}/status/",
            {"status": "OFFLINE"},
            format="json",
        )
        self.assertEqual(missing_resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_admin_update_battery_boundaries_and_validation(self):
        self.client.force_authenticate(user=self.admin)

        for value in (0, 42, 100):
            resp = self.client.patch(
                f"/api/v1/shuttle/{self.shuttle.id}/battery/",
                {"battery_percentage": value},
                format="json",
            )
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            self.assertEqual(resp.data["battery_percentage"], value)

        for invalid_payload in (
            {},
            {"battery_percentage": -1},
            {"battery_percentage": 101},
            {"battery_percentage": "high"},
            {"battery_percentage": None},
        ):
            resp = self.client.patch(
                f"/api/v1/shuttle/{self.shuttle.id}/battery/",
                invalid_payload,
                format="json",
            )
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_shuttle_status_gates_pallet_load_and_unload(self):
        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/v1/shuttle/{self.shuttle.id}/status/",
            {"status": "BUSY"},
            format="json",
        )

        self.client.force_authenticate(user=self.technician)
        blocked_load = self.client.post(
            "/api/v1/pallets/load/",
            {
                "pallet_number": "PLT-001",
                "barcode": "BC-001",
                "product_name": "Electronics",
                "quantity": 10,
                "location_code": "B2",
            },
            format="json",
        )
        self.assertEqual(blocked_load.status_code, status.HTTP_409_CONFLICT)

        # Return to IDLE so load succeeds, then mark OFFLINE to block unload.
        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/v1/shuttle/{self.shuttle.id}/status/",
            {"status": "IDLE"},
            format="json",
        )

        self.client.force_authenticate(user=self.technician)
        ok_load = self.client.post(
            "/api/v1/pallets/load/",
            {
                "pallet_number": "PLT-001",
                "barcode": "BC-001",
                "product_name": "Electronics",
                "quantity": 10,
                "location_code": "B2",
            },
            format="json",
        )
        self.assertEqual(ok_load.status_code, status.HTTP_201_CREATED)

        self.client.force_authenticate(user=self.admin)
        self.client.patch(
            f"/api/v1/shuttle/{self.shuttle.id}/status/",
            {"status": "OFFLINE"},
            format="json",
        )

        self.client.force_authenticate(user=self.technician)
        blocked_unload = self.client.post(
            "/api/v1/pallets/unload/",
            {"location_code": "B2"},
            format="json",
        )
        self.assertEqual(blocked_unload.status_code, status.HTTP_409_CONFLICT)
