"""Appointment API Routes for NeoBharat.

Provides RESTful endpoints for the Financial Advisor appointment system:
- GET    /api/customers/<id>/appointments
- POST   /api/customers/<id>/appointments
- GET    /api/customers/<id>/advisor-context
- GET    /api/appointments/availability
- GET    /api/appointments/<appointment_id>
- PATCH  /api/appointments/<appointment_id>
- DELETE /api/appointments/<appointment_id>
"""

import logging
from flask import Blueprint, jsonify, request, session

from backend.services.appointment_service import (
    book_appointment,
    cancel_appointment,
    get_advisor_recommendation_for_customer,
    get_appointment,
    get_available_slots,
    list_customer_appointments,
    reschedule_appointment,
)

logger = logging.getLogger(__name__)

appointment_bp = Blueprint("appointment_bp", __name__, url_prefix="/api")


def _authorize_customer(customer_id: int):
    auth_id = session.get("customer_id")
    if not auth_id:
        return jsonify({"error": "Unauthorized"}), 401
    if auth_id != customer_id:
        return jsonify({"error": "Forbidden"}), 403
    return None


def _owned_appointment(appointment_id: str):
    """Authenticate before lookup, then check the record's immutable owner."""
    if not session.get("customer_id"):
        return None, (jsonify({"error": "Unauthorized"}), 401)
    appointment = get_appointment(appointment_id)
    if not appointment or appointment.get("customer_id") != session["customer_id"]:
        return None, (jsonify({"error": "Appointment not found"}), 404)
    return appointment, None


@appointment_bp.route("/customers/<int:customer_id>/appointments", methods=["GET"])
def get_customer_appointments_route(customer_id: int):
    """List all appointments for a specific customer."""
    error = _authorize_customer(customer_id)
    if error is not None:
        return error
    try:
        appointments = list_customer_appointments(customer_id)
        return jsonify(appointments), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        logger.error("Error retrieving appointments for customer %s: %s", customer_id, e)
        return jsonify({"error": "Failed to retrieve appointments"}), 500


@appointment_bp.route("/customers/<int:customer_id>/appointments", methods=["POST"])
def book_appointment_route(customer_id: int):
    """Book a new financial-advisor appointment for a customer."""
    error = _authorize_customer(customer_id)
    if error is not None:
        return error
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be a valid JSON object"}), 400

    try:
        appointment = book_appointment(customer_id, data)
        return jsonify(appointment), 201
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.error("Unexpected error booking appointment for customer %s: %s", customer_id, e)
        return jsonify({"error": "Internal server error while booking appointment"}), 500


@appointment_bp.route("/customers/<int:customer_id>/advisor-context", methods=["GET"])
def get_customer_advisor_context_route(customer_id: int):
    """Get context-aware advisor recommendation based on backend decision."""
    error = _authorize_customer(customer_id)
    if error is not None:
        return error
    try:
        context = get_advisor_recommendation_for_customer(customer_id)
        return jsonify(context), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        logger.error("Error getting advisor context for customer %s: %s", customer_id, e)
        return jsonify({"error": "Failed to evaluate advisor context"}), 500


@appointment_bp.route("/appointments/availability", methods=["GET"])
def get_availability_route():
    """Get prototype advisor availability for a given date."""
    target_date = request.args.get("date")
    if not target_date:
        return jsonify({"error": "Query parameter 'date' (YYYY-MM-DD) is required"}), 400

    advisor_type = request.args.get("advisor_type", "FINANCIAL_ADVISOR")

    try:
        availability = get_available_slots(target_date, advisor_type)
        return jsonify(availability), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.error("Error getting availability for %s: %s", target_date, e)
        return jsonify({"error": "Failed to check availability"}), 500


@appointment_bp.route("/appointments/<appointment_id>", methods=["GET"])
def get_appointment_route(appointment_id: str):
    """Fetch details of a single appointment."""
    appointment, error = _owned_appointment(appointment_id)
    if error is not None:
        return error
    return jsonify(appointment), 200


@appointment_bp.route("/appointments/<appointment_id>", methods=["PATCH"])
def patch_appointment_route(appointment_id: str):
    """Update or reschedule an appointment."""
    _, error = _owned_appointment(appointment_id)
    if error is not None:
        return error
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be a valid JSON object"}), 400

    try:
        if set(data) == {"date", "time"} and all(isinstance(data[k], str) for k in ("date", "time")):
            updated = reschedule_appointment(appointment_id, data["date"], data["time"])
        elif ("status" in data and set(data) <= {"status", "notes", "reason"}
              and isinstance(data["status"], str)
              and all(isinstance(data[k], str) for k in ("notes", "reason") if k in data)):
            from backend.services.appointment_service import update_appointment_status
            updated = update_appointment_status(appointment_id, data["status"], data.get("notes") or data.get("reason"))
        elif set(data) == {"notes"} and isinstance(data["notes"], str):
            from backend.repositories.appointment_repository import update_appointment as repo_up
            updated = repo_up(appointment_id, {"notes": data["notes"]})
        else:
            return jsonify({"error": "Unsupported appointment update"}), 400

        if not updated:
            return jsonify({"error": f"Appointment '{appointment_id}' not found"}), 404
        return jsonify(updated), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.error("Error updating appointment %s: %s", appointment_id, e)
        return jsonify({"error": "Failed to update appointment"}), 500


@appointment_bp.route("/appointments/<appointment_id>", methods=["DELETE"])
def delete_appointment_route(appointment_id: str):
    """Cancel / remove an appointment."""
    _, error = _owned_appointment(appointment_id)
    if error is not None:
        return error
    reason = request.args.get("reason")
    try:
        cancelled = cancel_appointment(appointment_id, reason)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    if not cancelled:
        return jsonify({"error": f"Appointment '{appointment_id}' not found"}), 404
    return jsonify({
        "message": f"Appointment '{appointment_id}' cancelled successfully",
        "appointment": cancelled,
        "status": "CANCELLED",
        "id": appointment_id,
    }), 200
