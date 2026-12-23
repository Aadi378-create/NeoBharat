"""Dashboard API Routes for NeoBharat (Phase 6A).

Exposes existing deterministic backend functionality through thin HTTP endpoints:
- GET /api/customers: List the authenticated customer's own record.
- GET /api/customers/<int:customer_id>: Retrieve a single customer record.
- GET /api/customers/<int:customer_id>/profile: Retrieve pre-calculated financial metrics profile.
- GET /api/customers/<int:customer_id>/guardian: Retrieve pre-evaluated Guardian assessment.
- GET /api/customers/<int:customer_id>/recommendation: Retrieve pre-evaluated Phase 3 recommendation.

These routes are pure serialization adapters. All business and financial calculations
are performed exclusively by existing Phase 1–3 domain engines and services.
"""

import logging
import math
import re
import sqlite3
from flask import Blueprint, jsonify, request, session
from datetime import datetime, timezone


try:
    from backend.domain.financial_metrics import calculate_financial_profile
    from backend.database.connection import get_db_connection
    from backend.repositories.customer_repository import (
        get_all_customers,
        get_customer_by_id, insert_customer,
    )
    from backend.repositories.transaction_repository import (
        get_all_transactions_for_customer_ordered, insert_transaction,
    )
    from backend.services.guardian_service import evaluate_customer_by_id
    from backend.services.recommendation_service import evaluate_recommendation_by_id
except ImportError:
    from domain.financial_metrics import calculate_financial_profile
    from database.connection import get_db_connection
    from repositories.customer_repository import (
        get_all_customers,
        get_customer_by_id, insert_customer,
    )
    from repositories.transaction_repository import (
        get_all_transactions_for_customer_ordered, insert_transaction,
    )
    from services.guardian_service import evaluate_customer_by_id
    from services.recommendation_service import evaluate_recommendation_by_id

logger = logging.getLogger(__name__)

dashboard_bp = Blueprint("dashboard_bp", __name__, url_prefix="/api")

def check_auth(customer_id: int):
    auth_id = session.get("customer_id")
    if not auth_id:
        return jsonify({"error": "Unauthorized"}), 401
    if auth_id != customer_id:
        return jsonify({"error": "Forbidden"}), 403
    return None




def _demo_amount(raw):
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
        raise ValueError("A number is required")
    value = float(raw)
    if not math.isfinite(value) or value < 0 or value > 1_000_000_000:
        raise ValueError("Demo amount out of range")
    return value


@dashboard_bp.route("/customers", methods=["POST"])
def create_customer():
    from flask import current_app
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be a valid JSON object"}), 400

    required_fields = ["name", "phone", "pin", "monthly_income", "age", "consent"]
    for field in required_fields:
        if field not in data:
            return jsonify({"error": f"Missing required field: {field}"}), 400

    name, phone, pin = data["name"], data["phone"], data["pin"]
    age = data["age"]
    language = data.get("language", "en")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        return jsonify({"error": "Invalid demo name"}), 400
    if not isinstance(phone, str) or not re.fullmatch(r"[0-9]{10}", phone.strip()):
        return jsonify({"error": "Enter a synthetic 10-digit phone"}), 400
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{6}", pin):
        return jsonify({"error": "Invalid PIN"}), 400
    if type(age) is not int or age < 18 or age > 120:
        return jsonify({"error": "Adult synthetic demo profiles only"}), 400
    if data["consent"] is not True:
        return jsonify({"error": "Explicit demo consent is required"}), 400
    if not isinstance(language, str) or language not in ("en", "hi", "hinglish"):
        return jsonify({"error": "Invalid language"}), 400
    try:
        income = _demo_amount(data["monthly_income"])
        emi = _demo_amount(data.get("monthly_emi", 0))
    except (ValueError, TypeError, OverflowError):
        return jsonify({"error": "Invalid demo income or EMI"}), 400

    from werkzeug.security import generate_password_hash
    customer_data = {
        "name": name.strip(), "phone": phone.strip(), "pin_hash": generate_password_hash(pin),
        "monthly_income": income, "monthly_emi": emi, "age": age, "language": language,
    }

    db_path = current_app.config.get("DATABASE_PATH")
    
    try:
        conn = get_db_connection(db_path)
        try:
            new_id = insert_customer(customer_data, conn=conn)
            conn.commit()
            
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM customers WHERE id = ?", (new_id,))
            row = cursor.fetchone()
            customer_record = dict(row) if row else None
        finally:
            conn.close()
            
        if customer_record and "pin_hash" in customer_record:
            del customer_record["pin_hash"]
            
        return jsonify(customer_record), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": "Demo profile could not be registered; check input or sign in"}), 400
    except Exception:
        logger.exception("Demo registration failed")
        return jsonify({"error": "Failed to register demo profile"}), 500


@dashboard_bp.route("/customers/<int:customer_id>/transactions", methods=["POST"])
def add_customer_transaction(customer_id: int):
    from flask import current_app
    auth_err = check_auth(customer_id)
    if auth_err: return auth_err

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be a valid JSON object"}), 400

    try:
        amount = _demo_amount(data.get("amount", -1))
        if amount <= 0: raise ValueError()
    except (ValueError, TypeError, OverflowError):
        return jsonify({"error": "Invalid amount"}), 400

    type_ = data.get("type", "")
    if type_ not in ["CREDIT", "DEBIT"]:
        return jsonify({"error": "Invalid type"}), 400

    VALID_CATEGORIES = {'SALARY', 'FOOD', 'SHOPPING', 'TRANSPORT', 'BILLS', 'EMI', 'ENTERTAINMENT', 'INVESTMENT', 'HEALTH', 'OTHER'}
    cat = str(data.get("category", "OTHER")).upper()
    if cat not in VALID_CATEGORIES:
        cat = "OTHER"

    merchant = data.get("merchant", "Test Merchant")
    status = data.get("status", "SUCCESS")
    if not isinstance(merchant, str) or not merchant.strip() or len(merchant) > 100:
        return jsonify({"error": "Invalid synthetic merchant"}), 400
    if status not in ("SUCCESS", "FAILED", "PENDING"):
        return jsonify({"error": "Invalid status"}), 400
    now_iso = datetime.now(timezone.utc).isoformat()
    timestamp = data.get("timestamp", now_iso)
    try:
        if not isinstance(timestamp, str) or len(timestamp) > 40:
            raise ValueError()
        parsed = datetime.fromisoformat(timestamp)
        if parsed.tzinfo is None:
            raise ValueError()
        timestamp = parsed.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        return jsonify({"error": "Timestamp must be an ISO datetime with timezone"}), 400
    txn_data = {
        "customer_id": customer_id,
        "amount": amount,
        "type": type_,
        "category": cat,
        "merchant": merchant.strip(),
        "status": status,
        "timestamp": timestamp,
        "created_at": now_iso
    }

    db_path = current_app.config.get("DATABASE_PATH")

    try:
        conn = get_db_connection(db_path)
        try:
            new_id = insert_transaction(txn_data, conn=conn)
            conn.commit()
        finally:
            conn.close()
            
        txn_data["id"] = new_id
        
        return jsonify(txn_data), 201
    except Exception:
        logger.exception("Demo transaction failed")
        return jsonify({"error": "Failed to record demo transaction"}), 500
@dashboard_bp.route("/customers/<int:customer_id>/transactions", methods=["GET"])
def get_customer_transactions(customer_id: int):
    auth_err = check_auth(customer_id)
    if auth_err: return auth_err

    customer = get_customer_by_id(customer_id)
    if not customer:
        return jsonify({"error": f"Customer with ID {customer_id} not found"}), 404

    transactions = get_all_transactions_for_customer_ordered(customer_id, order="DESC")
    return jsonify(transactions), 200


@dashboard_bp.route("/customers", methods=["GET"])
def list_customers():
    """Keep the compatibility list shape but never enumerate other profiles."""
    auth_id = session.get("customer_id")
    if not auth_id:
        return jsonify({"error": "Unauthorized"}), 401
    customer = get_customer_by_id(auth_id)
    if not customer:
        return jsonify({"error": "Profile not found"}), 404
    safe = {k: v for k, v in customer.items() if k not in ("pin", "pin_hash")}
    return jsonify([safe]), 200


@dashboard_bp.route("/customers/<int:customer_id>", methods=["GET"])
def get_customer(customer_id: int):
    auth_err = check_auth(customer_id)
    if auth_err: return auth_err
    customer = get_customer_by_id(customer_id)
    if not customer:
        return jsonify({"error": f"Customer with ID {customer_id} not found"}), 404
    customer.pop("pin_hash", None)
    customer.pop("pin", None)
    return jsonify(customer), 200


@dashboard_bp.route("/customers/<int:customer_id>/profile", methods=["GET"])
def get_customer_profile(customer_id: int):
    auth_err = check_auth(customer_id)
    if auth_err: return auth_err
    """Return the deterministic financial profile for a customer."""
    customer = get_customer_by_id(customer_id)
    if not customer:
        return jsonify({"error": f"Customer with ID {customer_id} not found"}), 404

    transactions = get_all_transactions_for_customer_ordered(customer_id, order="ASC")
    profile = calculate_financial_profile(transactions, customer)
    return jsonify(profile), 200


@dashboard_bp.route("/customers/<int:customer_id>/guardian", methods=["GET"])
def get_customer_guardian(customer_id: int):
    auth_err = check_auth(customer_id)
    if auth_err: return auth_err
    """Return the deterministic Guardian evaluation for a customer."""
    customer = get_customer_by_id(customer_id)
    if not customer:
        return jsonify({"error": f"Customer with ID {customer_id} not found"}), 404

    guardian_assessment = evaluate_customer_by_id(customer_id)
    return jsonify(guardian_assessment), 200


@dashboard_bp.route("/customers/<int:customer_id>/recommendation", methods=["GET"])
def get_customer_recommendation(customer_id: int):
    auth_err = check_auth(customer_id)
    if auth_err: return auth_err
    """Return the deterministic recommendation and decision for a customer."""
    customer = get_customer_by_id(customer_id)
    if not customer:
        return jsonify({"error": f"Customer with ID {customer_id} not found"}), 404

    recommendation = evaluate_recommendation_by_id(customer_id)
    return jsonify(recommendation), 200
