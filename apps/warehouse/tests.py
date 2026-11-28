from django.core.management import call_command
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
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
