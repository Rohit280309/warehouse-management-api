from django.core.management import call_command
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.pallets.services import load_pallet, unload_pallet
from apps.shuttle.models import Shuttle


class DashboardAPITests(APITestCase):
    """Tests for dashboard KPIs, occupancy, shuttle summary, and recent movements."""

    def setUp(self):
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

    def test_requires_authentication(self):
        for path in (
            "/api/v1/dashboard/",
            "/api/v1/dashboard/recent-movements/",
            "/api/v1/dashboard/occupancy/",
            "/api/v1/dashboard/shuttle/",
        ):
            self.assertEqual(
                self.client.get(path).status_code,
                status.HTTP_401_UNAUTHORIZED,
            )

    def test_unseeded_empty_database_returns_safe_defaults(self):
        self.client.force_authenticate(user=self.admin)

        overview = self.client.get("/api/v1/dashboard/")
        self.assertEqual(overview.status_code, status.HTTP_200_OK)
        self.assertEqual(overview.data["total_pallets"], 0)
        self.assertEqual(overview.data["total_storage_locations"], 0)
        self.assertEqual(overview.data["occupied_locations"], 0)
        self.assertEqual(overview.data["available_locations"], 0)
        self.assertEqual(overview.data["occupancy_percentage"], 0.0)
        self.assertIsNone(overview.data["shuttle_status"])
        self.assertIsNone(overview.data["battery_percentage"])
        self.assertIsNone(overview.data["shuttle"])
        self.assertEqual(overview.data["recent_movements"], [])

        shuttle_resp = self.client.get("/api/v1/dashboard/shuttle/")
        self.assertEqual(shuttle_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(shuttle_resp.data["shuttles"], [])

    def test_seeded_empty_warehouse_and_role_access(self):
        call_command("seed_warehouse")

        for user in (self.admin, self.technician, self.auditor):
            self.client.force_authenticate(user=user)

            overview = self.client.get("/api/v1/dashboard/")
            self.assertEqual(overview.status_code, status.HTTP_200_OK)
            self.assertEqual(overview.data["total_pallets"], 0)
            self.assertEqual(overview.data["total_storage_locations"], 24)
            self.assertEqual(overview.data["occupied_locations"], 0)
            self.assertEqual(overview.data["available_locations"], 24)
            self.assertEqual(overview.data["occupancy_percentage"], 0.0)
            self.assertEqual(overview.data["shuttle_status"], "IDLE")
            self.assertEqual(overview.data["battery_percentage"], 100)
            self.assertEqual(overview.data["shuttle"]["identifier"], "SH-001")
            self.assertEqual(overview.data["recent_movements"], [])

            movements = self.client.get("/api/v1/dashboard/recent-movements/")
            self.assertEqual(movements.status_code, status.HTTP_200_OK)
            self.assertEqual(movements.data, [])

            occupancy = self.client.get("/api/v1/dashboard/occupancy/")
            self.assertEqual(occupancy.status_code, status.HTTP_200_OK)
            self.assertEqual(occupancy.data["total_storage_locations"], 24)
            self.assertEqual(occupancy.data["available_locations"], 24)

            shuttle = self.client.get("/api/v1/dashboard/shuttle/")
            self.assertEqual(shuttle.status_code, status.HTTP_200_OK)
            self.assertEqual(shuttle.data["shuttle_status"], "IDLE")
            self.assertEqual(len(shuttle.data["shuttles"]), 1)

    def test_metrics_after_loads_unloads_and_shuttle_updates(self):
        call_command("seed_warehouse")

        load_pallet("PLT-001", "BC-001", "Item A", 10, "B1", self.technician)
        load_pallet("PLT-002", "BC-002", "Item B", 20, "B2", self.technician)
        load_pallet("PLT-003", "BC-003", "Item C", 30, "B3", self.technician)
        unload_pallet("B1", self.admin)

        shuttle = Shuttle.objects.get(identifier="SH-001")
        shuttle.status = Shuttle.Status.OFFLINE
        shuttle.battery_percentage = 65
        shuttle.save(update_fields=["status", "battery_percentage"])

        self.client.force_authenticate(user=self.auditor)
        overview = self.client.get("/api/v1/dashboard/")
        self.assertEqual(overview.status_code, status.HTTP_200_OK)
        self.assertEqual(overview.data["total_pallets"], 3)
        self.assertEqual(overview.data["total_storage_locations"], 24)
        self.assertEqual(overview.data["occupied_locations"], 2)
        self.assertEqual(overview.data["available_locations"], 22)
        self.assertEqual(overview.data["occupancy_percentage"], round((2 / 24) * 100, 2))
        self.assertEqual(overview.data["shuttle_status"], "OFFLINE")
        self.assertEqual(overview.data["battery_percentage"], 65)
        self.assertEqual(len(overview.data["recent_movements"]), 4)
        self.assertEqual(overview.data["recent_movements"][0]["operation"], "UNLOAD")
        self.assertEqual(overview.data["recent_movements"][0]["source_location_code"], "B1")
        self.assertEqual(overview.data["recent_movements"][0]["destination_location_code"], "A1")

        limited = self.client.get("/api/v1/dashboard/recent-movements/?limit=2")
        self.assertEqual(limited.status_code, status.HTTP_200_OK)
        self.assertEqual(len(limited.data), 2)

        for bad_limit in ("0", "abc"):
            resp = self.client.get(f"/api/v1/dashboard/recent-movements/?limit={bad_limit}")
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
