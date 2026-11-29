from datetime import date, timedelta

from django.core.management import call_command
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.dashboard.models import WarehouseHistory
from apps.pallets.models import Pallet
from apps.warehouse.models import WarehouseLocation


class WarehouseLocationAPITests(APITestCase):
    """Tests for the warehouse location list, detail, available, and occupied endpoints."""

    def setUp(self):
        call_command("seed_warehouse")
        self.user = User.objects.create_user(
            username="tester",
            password="test-password-123",
        )
        self.b2 = WarehouseLocation.objects.get(code="B2")
        self.pallet = Pallet.objects.create(
            pallet_number="PLT-001",
            barcode="BC-001",
            product_name="Electronics",
            quantity=50,
            location=self.b2,
        )
        self.client.force_authenticate(user=self.user)

    def test_requires_authentication(self):
        self.client.force_authenticate(user=None)
        response = self.client.get("/api/v1/warehouse/locations/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_all_locations(self):
        response = self.client.get("/api/v1/warehouse/locations/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 25)

        by_code = {item["code"]: item for item in response.data}
        self.assertEqual(by_code["A1"]["location_type"], "TRANSFER")
        self.assertFalse(by_code["A1"]["is_occupied"])
        self.assertIsNone(by_code["A1"]["pallet"])

        self.assertTrue(by_code["B2"]["is_occupied"])
        self.assertEqual(
            by_code["B2"]["pallet"],
            {
                "id": str(self.pallet.id),
                "pallet_number": "PLT-001",
                "barcode": "BC-001",
                "product_name": "Electronics",
                "quantity": 50,
            },
        )

        self.assertFalse(by_code["B3"]["is_occupied"])
        self.assertIsNone(by_code["B3"]["pallet"])

    def test_location_detail(self):
        response = self.client.get("/api/v1/warehouse/locations/b2/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["code"], "B2")
        self.assertTrue(response.data["is_occupied"])
        self.assertEqual(response.data["pallet"]["pallet_number"], "PLT-001")

        empty_response = self.client.get("/api/v1/warehouse/locations/B3/")
        self.assertEqual(empty_response.status_code, status.HTTP_200_OK)
        self.assertFalse(empty_response.data["is_occupied"])
        self.assertIsNone(empty_response.data["pallet"])

        missing_response = self.client.get("/api/v1/warehouse/locations/Z9/")
        self.assertEqual(missing_response.status_code, status.HTTP_404_NOT_FOUND)

    def test_available_locations_exclude_transfer_and_occupied(self):
        response = self.client.get("/api/v1/warehouse/locations/available/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        codes = {item["code"] for item in response.data}
        self.assertEqual(len(codes), 23)
        self.assertNotIn("A1", codes)
        self.assertNotIn("B2", codes)
        self.assertIn("B3", codes)

    def test_occupied_locations_only_return_occupied_storage(self):
        response = self.client.get("/api/v1/warehouse/locations/occupied/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["code"], "B2")
        self.assertTrue(response.data[0]["is_occupied"])
        self.assertEqual(response.data[0]["pallet"]["barcode"], "BC-001")


class WarehouseHistoryTests(APITestCase):
    """Tests for daily warehouse snapshots and read-only history endpoints."""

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

    def test_snapshot_calculates_occupied_and_free_excluding_a1(self):
        b2 = WarehouseLocation.objects.get(code="B2")
        b3 = WarehouseLocation.objects.get(code="B3")
        Pallet.objects.create(
            pallet_number="PLT-001",
            barcode="BC-001",
            product_name="Electronics",
            quantity=10,
            location=b2,
        )
        Pallet.objects.create(
            pallet_number="PLT-002",
            barcode="BC-002",
            product_name="Books",
            quantity=20,
            location=b3,
        )

        call_command("create_warehouse_snapshot")

        self.assertEqual(WarehouseHistory.objects.count(), 1)
        snapshot = WarehouseHistory.objects.get(snapshot_date=timezone.localdate())
        self.assertEqual(snapshot.occupied_count, 2)
        self.assertEqual(snapshot.free_count, 22)
        self.assertEqual(snapshot.occupied_count + snapshot.free_count, 24)

    def test_rerunning_snapshot_command_is_idempotent(self):
        today = timezone.localdate()
        b2 = WarehouseLocation.objects.get(code="B2")
        Pallet.objects.create(
            pallet_number="PLT-001",
            barcode="BC-001",
            product_name="Electronics",
            quantity=10,
            location=b2,
        )

        call_command("create_warehouse_snapshot")
        self.assertEqual(WarehouseHistory.objects.count(), 1)
        self.assertEqual(
            WarehouseHistory.objects.get(snapshot_date=today).occupied_count,
            1,
        )

        # Add another pallet and re-run on the same day: updates instead of duplicating.
        b3 = WarehouseLocation.objects.get(code="B3")
        Pallet.objects.create(
            pallet_number="PLT-002",
            barcode="BC-002",
            product_name="Books",
            quantity=5,
            location=b3,
        )
        call_command("create_warehouse_snapshot")

        self.assertEqual(WarehouseHistory.objects.count(), 1)
        snapshot = WarehouseHistory.objects.get(snapshot_date=today)
        self.assertEqual(snapshot.occupied_count, 2)
        self.assertEqual(snapshot.free_count, 22)

    def test_history_api_returns_latest_7_days_for_auditor_and_other_roles(self):
        base_date = date(2026, 11, 20)
        for offset in range(10):
            WarehouseHistory.objects.create(
                snapshot_date=base_date + timedelta(days=offset),
                occupied_count=offset,
                free_count=24 - offset,
            )

        self.assertEqual(
            self.client.get("/api/v1/warehouse/history/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.get("/api/v1/warehouse/history/summary/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        for user in (self.auditor, self.technician, self.admin):
            self.client.force_authenticate(user=user)
            response = self.client.get("/api/v1/warehouse/history/")
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(len(response.data), 7)

            dates = [item["snapshot_date"] for item in response.data]
            self.assertEqual(
                dates,
                [(base_date + timedelta(days=i)).isoformat() for i in range(3, 10)],
            )
            self.assertEqual(response.data[0]["occupied_count"], 3)
            self.assertEqual(response.data[-1]["occupied_count"], 9)

    def test_history_cannot_be_modified_through_api(self):
        self.client.force_authenticate(user=self.admin)

        payload = {
            "snapshot_date": "2026-11-29",
            "occupied_count": 5,
            "free_count": 19,
        }
        for path in (
            "/api/v1/warehouse/history/",
            "/api/v1/warehouse/history/summary/",
        ):
            self.assertEqual(
                self.client.post(path, payload, format="json").status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            )
            self.assertEqual(
                self.client.put(path, payload, format="json").status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            )
            self.assertEqual(
                self.client.patch(path, payload, format="json").status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            )
            self.assertEqual(
                self.client.delete(path).status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            )

    def test_history_summary_endpoint(self):
        self.client.force_authenticate(user=self.auditor)

        empty_resp = self.client.get("/api/v1/warehouse/history/summary/")
        self.assertEqual(empty_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(empty_resp.data["current"]["total_storage_locations"], 24)
        self.assertEqual(empty_resp.data["current"]["occupied_locations"], 0)
        self.assertEqual(empty_resp.data["comparison"]["days_recorded"], 0)
        self.assertIsNone(empty_resp.data["comparison"]["latest_snapshot_date"])

        base_date = date(2026, 11, 23)
        for offset, occ in enumerate([10, 12, 15, 13, 17, 16, 15]):
            WarehouseHistory.objects.create(
                snapshot_date=base_date + timedelta(days=offset),
                occupied_count=occ,
                free_count=24 - occ,
            )

        b2 = WarehouseLocation.objects.get(code="B2")
        Pallet.objects.create(
            pallet_number="PLT-001",
            barcode="BC-001",
            product_name="Electronics",
            quantity=10,
            location=b2,
        )

        resp = self.client.get("/api/v1/warehouse/history/summary/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["current"]["occupied_locations"], 1)
        self.assertEqual(resp.data["current"]["available_locations"], 23)
        self.assertEqual(len(resp.data["history"]), 7)
        self.assertEqual(resp.data["comparison"]["days_recorded"], 7)
        self.assertEqual(resp.data["comparison"]["occupied_change_from_first"], -9)
        self.assertEqual(resp.data["comparison"]["occupied_change_from_latest"], -14)
        self.assertEqual(resp.data["comparison"]["latest_snapshot_date"], "2026-11-29")
