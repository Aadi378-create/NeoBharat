"""Request-level guardrails for the single-process synthetic demo."""
import hashlib
import hmac
import math
import os
import re
import time
from datetime import timedelta
from threading import Lock

from flask import jsonify, request, session


class FixedWindowLimiter:
    """Bounded, atomic per-process request quotas; no raw account IDs are logged."""
    def __init__(self, max_keys=4096):
        self.max_keys = max_keys
        self.windows = {}
        self.lock = Lock()
        self.next_cleanup = 0.0

    def check(self, rules, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            if now >= self.next_cleanup:
                self.windows = {k: v for k, v in self.windows.items() if v[0] > now}
                self.next_cleanup = now + 30
            pending = {}
            for key, quota, seconds in rules:
                expires, count = self.windows.get(key, (0, 0))
                if expires <= now:
                    expires, count = now + seconds, 0
                if count >= quota:
                    return max(1, math.ceil(expires - now))
                pending[key] = (expires, count + 1)
            if len(self.windows) + len(set(pending) - self.windows.keys()) > self.max_keys:
                return 30
            self.windows.update(pending)
            return None


def install_security(app):
    app.config.setdefault("DEMO_API_RATE_LIMIT", 240)
    app.config.setdefault("DEMO_LOGIN_IP_LIMIT", 15)
    app.config.setdefault("DEMO_LOGIN_ACCOUNT_LIMIT", 5)
    app.config.setdefault("DEMO_SIGNUP_IP_LIMIT", 20)
    app.config.setdefault("DEMO_CHAT_LIMIT", 20)
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=8)
    app.extensions["demo_security_limiter"] = limiter = FixedWindowLimiter()
    # Use no forwarded-header trust by default. Behind a real reverse proxy,
    # configure an independently reviewed shared limiter and trusted IP handling.
    account_secret = os.urandom(32)

    @app.before_request
    def protect_api():
        if not request.path.startswith("/api/") and request.path != "/api":
            return None

        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("Origin")
            site = request.headers.get("Sec-Fetch-Site", "").lower()
            allowed = {request.host_url.rstrip("/")}
            allowed.update(v.strip().rstrip("/") for v in
                           os.environ.get("NEOBHARAT_TRUSTED_ORIGINS", "").split(",") if v.strip())
            if not app.config["SESSION_COOKIE_SECURE"] and request.host in {"127.0.0.1:5000", "localhost:5000"}:
                # Vite's loopback dev proxy rewrites Host to the API backend.
                allowed.update({"http://localhost:5173", "http://127.0.0.1:5173"})
            if (origin is not None and origin not in allowed) or (site in {"cross-site", "same-site"} and origin not in allowed):
                return jsonify({"error": "Cross-origin request blocked"}), 403

        if request.content_length is not None and request.content_length > app.config["MAX_CONTENT_LENGTH"]:
            return jsonify({"error": "Request too large"}), 413

        source = request.remote_addr or "unknown"
        rules = [(("api", source), app.config["DEMO_API_RATE_LIMIT"], 60)]
        if request.path == "/api/auth/login" and request.method == "POST":
            rules.append((("login_ip", source), app.config["DEMO_LOGIN_IP_LIMIT"], 300))
            # Only inspect a bounded JSON body, and never retain a raw phone.
            payload = request.get_json(silent=True)
            phone = payload.get("phone") if isinstance(payload, dict) else None
            if isinstance(phone, str) and re.fullmatch(r"[0-9]{10}", phone.strip()):
                account = hmac.new(account_secret, phone.strip().encode(), hashlib.sha256).digest()
                rules.append((("login_account", account), app.config["DEMO_LOGIN_ACCOUNT_LIMIT"], 300))
        if request.path == "/api/customers" and request.method == "POST":
            rules.append((("signup", source), app.config["DEMO_SIGNUP_IP_LIMIT"], 300))
        if request.path == "/api/chat" and request.method == "POST":
            rules.append((("chat", session.get("customer_id") or source), app.config["DEMO_CHAT_LIMIT"], 60))

        retry_after = limiter.check(rules)
        if retry_after is not None:
            response = jsonify({"error": "Too many requests. Try again later."})
            response.status_code = 429
            response.headers["Retry-After"] = str(retry_after)
            return response

    @app.after_request
    def set_security_headers(response):
        # This Flask process serves JSON, not the Vite frontend.
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if app.config["SESSION_COOKIE_SECURE"]:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify({"error": "Request too large"}), 413

