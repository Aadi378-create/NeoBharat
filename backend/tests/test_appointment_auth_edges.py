"""Synthetic route-level appointment authorization regression tests.
No Firestore, model API, real customer, or real booking is used.
Run: python -m unittest discover -s backend/tests -p test_appointment_auth_edges.py
"""
import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

from flask import Flask


class AppointmentAuthEdges(unittest.TestCase):
    def setUp(self):
        self.mock_service = ModuleType("backend.services.appointment_service")
        for name in (
            "book_appointment", "cancel_appointment",
            "get_advisor_recommendation_for_customer", "get_appointment",
            "get_available_slots", "list_customer_appointments",
            "reschedule_appointment", "update_appointment_status",
        ):
            setattr(self.mock_service, name, Mock())
        self.mock_service.get_appointment.return_value = {
            "id": "fixture-appointment", "customer_id": 1, "status": "SCHEDULED"
        }
        self.mock_service.list_customer_appointments.return_value = []
        self.mock_service.book_appointment.return_value = {"id": "fixture-new"}
        self.mock_service.reschedule_appointment.return_value = {"id": "fixture-appointment"}
        self.mock_service.cancel_appointment.return_value = {"id": "fixture-appointment"}
        path = Path(__file__).resolve().parents[1] / "routes" / "appointment_routes.py"
        spec = importlib.util.spec_from_file_location("isolated_appointment_routes", path)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {self.mock_service.__name__: self.mock_service}):
            spec.loader.exec_module(module)
        self.app = Flask(__name__)
        self.app.config.update(TESTING=True, SECRET_KEY="isolated-fixture-only")
        self.app.register_blueprint(module.appointment_bp)
        self.client = self.app.test_client()
        self.client.disable_auto_auth = True

    def login(self, customer_id):
        with self.client.session_transaction() as s:
            s["customer_id"] = customer_id

    def test_logged_out_requests_never_reach_customer_or_booking_service(self):
        for method, url in (
            ("GET", "/api/customers/1/appointments"),
            ("POST", "/api/customers/1/appointments"),
            ("GET", "/api/customers/1/advisor-context"),
            ("GET", "/api/appointments/fixture-appointment"),
            ("PATCH", "/api/appointments/fixture-appointment"),
            ("DELETE", "/api/appointments/fixture-appointment"),
        ):
            with self.subTest(method=method, url=url):
                self.assertEqual(self.client.open(url, method=method, json={}).status_code, 401)
        self.mock_service.get_appointment.assert_not_called()
        self.mock_service.book_appointment.assert_not_called()

    def test_cross_account_paths_fail_without_mutation(self):
        self.login(2)
        for method, url, status in (
            ("GET", "/api/customers/1/appointments", 403),
            ("POST", "/api/customers/1/appointments", 403),
            ("GET", "/api/customers/1/advisor-context", 403),
            ("GET", "/api/appointments/fixture-appointment", 404),
            ("PATCH", "/api/appointments/fixture-appointment", 404),
            ("DELETE", "/api/appointments/fixture-appointment", 404),
        ):
            with self.subTest(method=method, url=url):
                self.assertEqual(self.client.open(url, method=method, json={}).status_code, status)
        self.mock_service.book_appointment.assert_not_called()
        self.mock_service.cancel_appointment.assert_not_called()
        self.mock_service.reschedule_appointment.assert_not_called()

    def test_owner_can_list_read_book_and_reschedule(self):
        self.login(1)
        self.assertEqual(self.client.get("/api/customers/1/appointments").status_code, 200)
        self.assertEqual(self.client.get("/api/appointments/fixture-appointment").status_code, 200)
        self.assertEqual(self.client.post("/api/customers/1/appointments", json={}).status_code, 201)
        self.assertEqual(self.client.patch("/api/appointments/fixture-appointment",
            json={"date": "2027-01-01", "time": "09:00"}).status_code, 200)
        self.mock_service.reschedule_appointment.assert_called_once_with(
            "fixture-appointment", "2027-01-01", "09:00")

    def test_unsupported_or_malformed_updates_are_rejected(self):
        self.login(1)
        for payload in ({"customer_id": 2}, {"id": "unrelated"}, {"status": 1},
                        {"date": "2027-01-01"}, {"notes": []},
                        {"date": "2027-01-01", "time": "09:00", "customer_id": 2}):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.patch("/api/appointments/fixture-appointment",
                    json=payload).status_code, 400)
        self.mock_service.reschedule_appointment.assert_not_called()
        self.mock_service.update_appointment_status.assert_not_called()

    def test_cancel_terminal_state_returns_client_error(self):
        self.login(1)
        self.mock_service.cancel_appointment.side_effect = ValueError("Cannot cancel completed appointment")
        self.assertEqual(self.client.delete("/api/appointments/fixture-appointment").status_code, 400)

if __name__ == "__main__":
    unittest.main()
