"""Isolated, synthetic demo security regressions (no network or model clients)."""
from contextlib import closing
import importlib.util
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Blueprint
from werkzeug.security import generate_password_hash


BACKEND = Path(__file__).resolve().parents[1]


def load_src(path, name):
    spec = importlib.util.spec_from_file_location(name, BACKEND / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stub(name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    return module


class DemoBoundaries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "synthetic.db")
        def connect(db_path=None):
            c = sqlite3.connect(self.db)
            c.row_factory = sqlite3.Row
            return c
        def init_db(*args):
            with closing(connect()) as c, c:
                c.executescript((BACKEND / "database/schema.sql").read_text())
        db_module = stub("backend.database.connection", get_db_connection=connect, init_db=init_db)
        with patch.dict(sys.modules, {db_module.__name__: db_module}):
            customer_repo = load_src("repositories/customer_repository.py", "test_customer_repo")
            txn_repo = load_src("repositories/transaction_repository.py", "test_txn_repo")
        mocks = {
            db_module.__name__: db_module,
            "backend.repositories.customer_repository": customer_repo,
            "backend.repositories.transaction_repository": txn_repo,
            "backend.domain.financial_metrics": stub("backend.domain.financial_metrics", calculate_financial_profile=lambda *a: {}),
            "backend.services.guardian_service": stub("backend.services.guardian_service", evaluate_customer_by_id=lambda *a: {}),
            "backend.services.recommendation_service": stub("backend.services.recommendation_service", evaluate_recommendation_by_id=lambda *a: {}),
        }
        with patch.dict(sys.modules, mocks):
            dashboard = load_src("routes/dashboard_routes.py", "test_dashboard")
            auth = load_src("routes/auth_routes.py", "test_auth")
        mocks.update({
            "backend.routes.chat_routes": stub("backend.routes.chat_routes", chat_bp=Blueprint("chat_stub", __name__)),
            "backend.routes.appointment_routes": stub("backend.routes.appointment_routes", appointment_bp=Blueprint("appointment_stub", __name__)),
            "backend.routes.dashboard_routes": dashboard,
            "backend.routes.auth_routes": auth,
        })
        with patch.dict(sys.modules, mocks), patch.dict("os.environ", {"NEOBHARAT_SESSION_SECRET": "", "NEOBHARAT_HTTPS": ""}):
            app_module = load_src("app.py", "test_demo_app")
            self.app = app_module.create_app({"TESTING": True, "DATABASE_PATH": self.db})
            self.second = app_module.create_app({"TESTING": True, "DATABASE_PATH": self.db})
        self.client = self.app.test_client()
        self.client.disable_auto_auth = True
        self.fixture = {"name":"Synthetic Demo", "phone":"0000000001", "pin":"123456", "age":22,
                        "consent":True, "monthly_income":1000, "monthly_emi":0}
        with closing(connect()) as c, c:
            c.execute("INSERT INTO customers(name,phone,pin_hash,age,monthly_income,monthly_emi) VALUES(?,?,?,?,?,?)",
                      ("Fixture Owner", "0000000002", generate_password_hash("654321"), 22, 1000, 0))
            c.execute("INSERT INTO customers(name,phone,pin_hash,age,monthly_income,monthly_emi) VALUES(?,?,?,?,?,?)",
                      ("Fixture Other", "0000000003", generate_password_hash("765432"), 29, 900, 0))

    def login(self):
        self.assertEqual(self.client.post("/api/auth/login",json={"phone":"0000000002","pin":"654321"}).status_code,200)

    def test_separate_app_instances_have_unpredictable_session_keys(self):
        self.assertNotEqual(self.app.secret_key, self.second.secret_key)
        self.assertGreaterEqual(len(self.app.secret_key), 32)

    def test_customer_list_is_own_account_only(self):
        self.assertEqual(self.client.get("/api/customers").status_code,401)
        self.login()
        response=self.client.get("/api/customers")
        self.assertEqual(response.status_code,200)
        self.assertEqual([r["name"] for r in response.json],["Fixture Owner"])
        self.assertNotIn("pin_hash",response.json[0])

    def test_signup_demands_adult_affirmative_consent_and_finite_values(self):
        for changed in ({"age":17},{"age":22.5},{"consent":False},{"consent":"false"},{"monthly_income":"NaN"},
                        {"monthly_income":"Infinity"},{"monthly_income":-1},{"monthly_emi":True},{"phone":[]},{"pin":123456}):
            with self.subTest(changed=changed):
                self.assertEqual(self.client.post("/api/customers",json={**self.fixture,**changed}).status_code,400)
        self.assertEqual(self.client.post("/api/customers",json={k:v for k,v in self.fixture.items() if k!="consent"}).status_code,400)
        registered=self.client.post("/api/customers",json=self.fixture)
        self.assertEqual(registered.status_code,201)
        self.assertNotIn("pin_hash",registered.json)
        self.assertEqual(self.client.post("/api/customers",json=self.fixture).status_code,400)

    def test_transaction_input_validates_amount_and_timezone(self):
        self.login()
        path="/api/customers/1/transactions"
        record={"amount":10,"type":"DEBIT","category":"FOOD","merchant":"Demo","timestamp":"2026-12-22T14:00:00+05:30"}
        for changed in ({"amount":"NaN"},{"amount":"Infinity"},{"amount":True},{"amount":0},{"status":"wrong"},
                        {"merchant":[]},{"timestamp":"2026-12-22T14:00:00"},{"timestamp":"not-a-date"}):
            with self.subTest(changed=changed):
                self.assertEqual(self.client.post(path,json={**record,**changed}).status_code,400)
        accepted=self.client.post(path,json=record)
        self.assertEqual(accepted.status_code,201)
        self.assertEqual(accepted.json["timestamp"],"2026-12-22T08:30:00+00:00")

    def test_replayed_synthetic_transaction_creates_exactly_one_record(self):
        self.login()
        path = "/api/customers/1/transactions"
        key = {"Idempotency-Key": "synthetic-test-request-001"}
        payload = {"amount": 10, "type": "DEBIT", "category": "FOOD", "merchant": "O'Connor"}
        first = self.client.post(path, json=payload, headers=key)
        self.assertEqual(first.status_code, 201)
        retry = self.client.post(path, json=payload, headers=key)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.headers["Idempotent-Replayed"], "true")
        self.assertEqual(first.json, retry.json)
        conflict = self.client.post(path, json={**payload, "amount": 20}, headers=key)
        self.assertEqual(conflict.status_code, 409)
        rows = self.client.get(path)
        self.assertEqual(len(rows.json), 1)
        self.assertEqual(rows.json[0]["merchant"], "O'Connor")
        self.assertEqual(self.client.post(path, json=payload, headers={"Idempotency-Key": "oops"}).status_code, 400)
        self.assertEqual(self.client.post("/api/customers/2/transactions", json=payload, headers=key).status_code, 403)

    def test_concurrent_same_demo_request_creates_one_record(self):
        from concurrent.futures import ThreadPoolExecutor
        key = {"Idempotency-Key": "synthetic-concurrent-key"}
        payload = {"amount": 15, "type": "DEBIT", "merchant": "Synthetic concurrent fixture"}
        def attempt(_):
            c = self.app.test_client()
            c.disable_auto_auth = True
            with c.session_transaction() as sess:
                sess["customer_id"] = 1
            return c.post("/api/customers/1/transactions", json=payload, headers=key).status_code
        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(attempt, range(4)))
        self.assertEqual(sorted(statuses), [200, 200, 200, 201])
        self.login()
        self.assertEqual(len(self.client.get("/api/customers/1/transactions").json), 1)

    def test_apostrophe_in_name_is_preserved(self):
        response = self.client.post("/api/customers", json={**self.fixture, "name":"O'Connor"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["name"], "O'Connor")

    def test_malformed_numeric_pin_does_not_authenticate(self):
        self.assertEqual(self.client.post("/api/auth/login",json={"phone":"0000000002","pin":654321}).status_code,401)

if __name__=="__main__":
    unittest.main()
