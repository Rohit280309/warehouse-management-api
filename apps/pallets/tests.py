from uuid import uuid4

from django.core.management import call_command
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.pallets.models import Pallet, PalletMovement
from apps.pallets.services import (
    ConflictError,
    ResourceNotFoundError,
    ValidationRuleError,
    load_pallet,
    unload_pallet,
)
from apps.shuttle.models import Shuttle
from apps.warehouse.models import WarehouseLocation


class PalletServiceTests(TestCase):
    """Tests for load_pallet and unload_pallet business rules and atomicity."""

    def setUp(self):
        call_command("seed_warehouse")
        self.technician = User.objects.create_user(
            username="tech1",
            password="test-password-123",
            role=User.Role.TECHNICIAN,
        )
        self.shuttle = Shuttle.objects.get(identifier="SH-001")

    def test_load_pallet_success(self):
        result = load_pallet(
            pallet_number="PLT-001",
            barcode="BC-001",
            product_name="Electronics",
            quantity=50,
            location_code="b2",
            performed_by=self.technician,
        )

        self.assertEqual(result.pallet.pallet_number, "PLT-001")
        assert result.pallet.location is not None
        self.assertEqual(result.pallet.location.code, "B2")
        self.assertTrue(result.pallet.is_in_warehouse)

        self.assertEqual(result.movement.operation, PalletMovement.Operation.LOAD)
        self.assertEqual(result.movement.source_location.code, "A1")
        self.assertEqual(result.movement.destination_location.code, "B2")
        self.assertEqual(result.movement.shuttle, self.shuttle)
        self.assertEqual(result.movement.performed_by, self.technician)

        self.shuttle.refresh_from_db()
        self.assertEqual(self.shuttle.status, Shuttle.Status.IDLE)

    def test_load_pallet_rejects_duplicate_pallet_number_and_barcode(self):
        load_pallet(
            pallet_number="PLT-001",
            barcode="BC-001",
            product_name="Electronics",
            quantity=50,
            location_code="B2",
            performed_by=self.technician,
        )

        with self.assertRaises(ConflictError):
            load_pallet(
                pallet_number="PLT-001",
                barcode="BC-002",
                product_name="Books",
                quantity=10,
                location_code="B3",
                performed_by=self.technician,
            )

        with self.assertRaises(ConflictError):
            load_pallet(
                pallet_number="PLT-002",
                barcode="BC-001",
                product_name="Books",
                quantity=10,
                location_code="B3",
                performed_by=self.technician,
            )

        self.assertEqual(Pallet.objects.count(), 1)
        self.assertEqual(PalletMovement.objects.count(), 1)

    def test_load_pallet_rejects_transfer_location_missing_or_occupied(self):
        with self.assertRaises(ValidationRuleError):
            load_pallet(
                pallet_number="PLT-001",
                barcode="BC-001",
                product_name="Electronics",
                quantity=50,
                location_code="A1",
                performed_by=self.technician,
            )

        with self.assertRaises(ResourceNotFoundError):
            load_pallet(
                pallet_number="PLT-001",
                barcode="BC-001",
                product_name="Electronics",
                quantity=50,
                location_code="Z9",
                performed_by=self.technician,
            )

        load_pallet(
            pallet_number="PLT-001",
            barcode="BC-001",
            product_name="Electronics",
            quantity=50,
            location_code="B2",
            performed_by=self.technician,
        )

        with self.assertRaises(ConflictError):
            load_pallet(
                pallet_number="PLT-002",
                barcode="BC-002",
                product_name="Books",
                quantity=10,
                location_code="B2",
                performed_by=self.technician,
            )

    def test_load_pallet_rejects_non_idle_shuttle_and_invalid_quantity(self):
        with self.assertRaises(ValidationRuleError):
            load_pallet(
                pallet_number="PLT-001",
                barcode="BC-001",
                product_name="Electronics",
                quantity=0,
                location_code="B2",
                performed_by=self.technician,
            )

        self.shuttle.status = Shuttle.Status.BUSY
        self.shuttle.save(update_fields=["status"])

        with self.assertRaises(ConflictError):
            load_pallet(
                pallet_number="PLT-001",
                barcode="BC-001",
                product_name="Electronics",
                quantity=50,
                location_code="B2",
                performed_by=self.technician,
            )

        self.assertEqual(Pallet.objects.count(), 0)
        self.assertEqual(PalletMovement.objects.count(), 0)

    def test_unload_pallet_success_preserves_pallet_and_history(self):
        loaded = load_pallet(
            pallet_number="PLT-001",
            barcode="BC-001",
            product_name="Electronics",
            quantity=50,
            location_code="B2",
            performed_by=self.technician,
        )

        unloaded = unload_pallet(
            location_code="B2",
            performed_by=self.technician,
        )

        self.assertEqual(unloaded.pallet.id, loaded.pallet.id)
        self.assertIsNone(unloaded.pallet.location)
        self.assertFalse(unloaded.pallet.is_in_warehouse)

        self.assertEqual(unloaded.movement.operation, PalletMovement.Operation.UNLOAD)
        self.assertEqual(unloaded.movement.source_location.code, "B2")
        self.assertEqual(unloaded.movement.destination_location.code, "A1")

        self.shuttle.refresh_from_db()
        self.assertEqual(self.shuttle.status, Shuttle.Status.IDLE)
        self.assertEqual(Pallet.objects.count(), 1)
        self.assertEqual(unloaded.pallet.movements.count(), 2)

        # B2 is available again for another pallet.
        reloaded = load_pallet(
            pallet_number="PLT-002",
            barcode="BC-002",
            product_name="Furniture",
            quantity=5,
            location_code="B2",
            performed_by=self.technician,
        )
        assert reloaded.pallet.location is not None
        self.assertEqual(reloaded.pallet.location.code, "B2")

    def test_unload_pallet_by_pallet_id_and_failure_cases(self):
        with self.assertRaises(ConflictError):
            unload_pallet(location_code="B3", performed_by=self.technician)

        with self.assertRaises(ValidationRuleError):
            unload_pallet(location_code="A1", performed_by=self.technician)

        loaded = load_pallet(
            pallet_number="PLT-001",
            barcode="BC-001",
            product_name="Electronics",
            quantity=50,
            location_code="B2",
            performed_by=self.technician,
        )

        self.shuttle.status = Shuttle.Status.OFFLINE
        self.shuttle.save(update_fields=["status"])

        with self.assertRaises(ConflictError):
            unload_pallet(
                pallet_id=loaded.pallet.id,
                performed_by=self.technician,
            )

        # Pallet remains stored at B2 when shuttle is unavailable.
        b2 = WarehouseLocation.objects.get(code="B2")
        loaded.pallet.refresh_from_db()
        self.assertEqual(loaded.pallet.location, b2)

        self.shuttle.status = Shuttle.Status.IDLE
        self.shuttle.save(update_fields=["status"])

        unloaded = unload_pallet(
            pallet_id=loaded.pallet.id,
            performed_by=self.technician,
        )
        self.assertIsNone(unloaded.pallet.location)

        with self.assertRaises(ConflictError):
            unload_pallet(
                pallet_id=loaded.pallet.id,
                performed_by=self.technician,
            )


class PalletAPITests(APITestCase):
    """Endpoint, permission, and serialization tests for /api/v1/pallets/."""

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

    def test_unauthenticated_requests_rejected(self):
        self.assertEqual(
            self.client.get("/api/v1/pallets/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.get("/api/v1/pallets/movements/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.post("/api/v1/pallets/load/", {}).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.post("/api/v1/pallets/unload/", {}).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_auditor_has_read_only_access(self):
        loaded = load_pallet(
            pallet_number="PLT-001",
            barcode="BC-001",
            product_name="Electronics",
            quantity=50,
            location_code="B2",
            performed_by=self.technician,
        )

        self.client.force_authenticate(user=self.auditor)

        load_resp = self.client.post(
            "/api/v1/pallets/load/",
            {
                "pallet_number": "PLT-002",
                "barcode": "BC-002",
                "product_name": "Books",
                "quantity": 10,
                "location_code": "B3",
            },
            format="json",
        )
        self.assertEqual(load_resp.status_code, status.HTTP_403_FORBIDDEN)

        unload_resp = self.client.post(
            "/api/v1/pallets/unload/",
            {"location_code": "B2"},
            format="json",
        )
        self.assertEqual(unload_resp.status_code, status.HTTP_403_FORBIDDEN)

        self.assertEqual(
            self.client.get("/api/v1/pallets/").status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/pallets/{loaded.pallet.id}/").status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get("/api/v1/pallets/movements/").status_code,
            status.HTTP_200_OK,
        )

    def test_load_and_unload_workflow_via_api(self):
        self.client.force_authenticate(user=self.technician)

        load_resp = self.client.post(
            "/api/v1/pallets/load/",
            {
                "pallet_number": "PLT-001",
                "barcode": "BC-001",
                "product_name": "Electronics",
                "quantity": 50,
                "location_code": "B2",
            },
            format="json",
        )
        self.assertEqual(load_resp.status_code, status.HTTP_201_CREATED)
        pallet_id = load_resp.data["pallet"]["id"]
        self.assertEqual(load_resp.data["pallet"]["location_code"], "B2")
        self.assertTrue(load_resp.data["pallet"]["is_in_warehouse"])
        self.assertEqual(load_resp.data["movement"]["operation"], "LOAD")
        self.assertEqual(load_resp.data["movement"]["source_location_code"], "A1")
        self.assertEqual(load_resp.data["movement"]["destination_location_code"], "B2")
        self.assertEqual(load_resp.data["movement"]["performed_by_username"], "tech1")

        # Duplicate / conflict returns 409, transfer point returns 400, missing returns 404.
        dup_resp = self.client.post(
            "/api/v1/pallets/load/",
            {
                "pallet_number": "PLT-001",
                "barcode": "BC-999",
                "product_name": "Electronics",
                "quantity": 10,
                "location_code": "B3",
            },
            format="json",
        )
        self.assertEqual(dup_resp.status_code, status.HTTP_409_CONFLICT)

        transfer_resp = self.client.post(
            "/api/v1/pallets/load/",
            {
                "pallet_number": "PLT-002",
                "barcode": "BC-002",
                "product_name": "Books",
                "quantity": 10,
                "location_code": "A1",
            },
            format="json",
        )
        self.assertEqual(transfer_resp.status_code, status.HTTP_400_BAD_REQUEST)

        missing_resp = self.client.post(
            "/api/v1/pallets/load/",
            {
                "pallet_number": "PLT-002",
                "barcode": "BC-002",
                "product_name": "Books",
                "quantity": 10,
                "location_code": "Z9",
            },
            format="json",
        )
        self.assertEqual(missing_resp.status_code, status.HTTP_404_NOT_FOUND)

        # Admin can unload.
        self.client.force_authenticate(user=self.admin)
        unload_resp = self.client.post(
            "/api/v1/pallets/unload/",
            {"location_code": "B2"},
            format="json",
        )
        self.assertEqual(unload_resp.status_code, status.HTTP_200_OK)
        self.assertIsNone(unload_resp.data["pallet"]["location"])
        self.assertIsNone(unload_resp.data["pallet"]["location_code"])
        self.assertFalse(unload_resp.data["pallet"]["is_in_warehouse"])
        self.assertEqual(unload_resp.data["movement"]["operation"], "UNLOAD")
        self.assertEqual(unload_resp.data["movement"]["source_location_code"], "B2")
        self.assertEqual(unload_resp.data["movement"]["destination_location_code"], "A1")

        # List, detail, and movements endpoints preserve unloaded pallet and history.
        list_resp = self.client.get("/api/v1/pallets/")
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_resp.data), 1)
        self.assertFalse(list_resp.data[0]["is_in_warehouse"])

        detail_resp = self.client.get(f"/api/v1/pallets/{pallet_id}/")
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(detail_resp.data["movements"]), 2)

        missing_detail = self.client.get(f"/api/v1/pallets/{uuid4()}/")
        self.assertEqual(missing_detail.status_code, status.HTTP_404_NOT_FOUND)

        movements_resp = self.client.get("/api/v1/pallets/movements/")
        self.assertEqual(movements_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(movements_resp.data), 2)

        filtered_resp = self.client.get(
            f"/api/v1/pallets/movements/?pallet_id={pallet_id}&operation=UNLOAD"
        )
        self.assertEqual(filtered_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(filtered_resp.data), 1)
        self.assertEqual(filtered_resp.data[0]["operation"], "UNLOAD")

        bad_uuid_resp = self.client.get("/api/v1/pallets/movements/?pallet_id=invalid")
        self.assertEqual(bad_uuid_resp.status_code, status.HTTP_400_BAD_REQUEST)
