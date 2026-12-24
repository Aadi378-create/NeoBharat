"""Security gate tests: synthetic SQLite fixtures and no external services."""
from flask import Flask, jsonify, request
from backend.security import FixedWindowLimiter, install_security


def test_fixed_window_is_bounded_atomic_and_expires():
    gate = FixedWindowLimiter(max_keys=2)
    assert gate.check([("a", 2, 10), ("b", 2, 10)], now=1) is None
    assert gate.check([("a", 2, 10), ("b", 2, 10)], now=1) is None
    assert gate.check([("a", 2, 10), ("b", 2, 10)], now=2) == 9
    assert gate.check([("third", 2, 10)], now=2) == 30
    assert gate.check([("third", 2, 10)], now=40) is None


def guarded_app():
    app = Flask(__name__)
    app.config.update(TESTING=True, SECRET_KEY="synthetic-fixture-only",
                      MAX_CONTENT_LENGTH=64 * 1024,
                      DEMO_LOGIN_IP_LIMIT=6, DEMO_LOGIN_ACCOUNT_LIMIT=2,
                      DEMO_SIGNUP_IP_LIMIT=2, DEMO_CHAT_LIMIT=1)
    install_security(app)

    @app.route("/api/auth/login", methods=["POST"])
    @app.route("/api/customers", methods=["POST"])
    @app.route("/api/chat", methods=["POST"])
    def test_route():
        return jsonify({"result": request.is_json})

    return app


def test_login_limits_account_across_sources_and_rejects_spoofed_forwarded_address():
    client = guarded_app().test_client()
    fixture = {"phone":"0000000000","pin":"123456"}
    assert client.post("/api/auth/login", json=fixture, environ_overrides={"REMOTE_ADDR":"192.0.2.1"}).status_code == 200
    assert client.post("/api/auth/login", json=fixture, environ_overrides={"REMOTE_ADDR":"192.0.2.2"}).status_code == 200
    limited=client.post("/api/auth/login", json=fixture, environ_overrides={"REMOTE_ADDR":"192.0.2.3"})
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0
    for i in range(6):
        assert client.post("/api/auth/login", json={"phone":f"00000000{i+10}"}, headers={"X-Forwarded-For":f"192.0.2.{i}"}).status_code == 200
    assert client.post("/api/auth/login", json={"phone":"0000000099"}, headers={"X-Forwarded-For":"192.0.2.200"}).status_code == 429


def test_signup_and_chat_limits_separate():
    client=guarded_app().test_client()
    for _ in range(2):
        assert client.post("/api/customers", json={}).status_code==200
    assert client.post("/api/customers",json={}).status_code==429
    assert client.post("/api/chat",json={}).status_code==200
    assert client.post("/api/chat",json={}).status_code==429


def test_cross_origin_state_changes_and_dev_proxy(monkeypatch):
    monkeypatch.delenv("NEOBHARAT_TRUSTED_ORIGINS", raising=False)
    client=guarded_app().test_client()
    assert client.post("/api/auth/login", json={}, headers={"Origin":"https://other.invalid","Sec-Fetch-Site":"cross-site"}).status_code==403
    assert client.post("/api/auth/login", json={}, headers={"Sec-Fetch-Site":"cross-site"}).status_code==403
    assert client.post("/api/auth/login", json={}, headers={"Origin":"null"}).status_code==403
    assert client.post("/api/auth/login", json={}, headers={"Origin":"http://localhost","Sec-Fetch-Site":"same-origin"}).status_code==200
    assert client.post("/api/auth/login", base_url="http://127.0.0.1:5000",json={}, headers={"Origin":"http://localhost:5173","Sec-Fetch-Site":"same-origin"}).status_code==200


def test_oversize_and_no_store_security_headers():
    app=guarded_app()
    app.config["SESSION_COOKIE_SECURE"]=True
    client=app.test_client()
    response=client.post("/api/auth/login",data=b"x"*(64*1024+1),content_type="application/json")
    assert response.status_code==413
    assert response.headers["Content-Type"]=="application/json"
    assert response.headers["Cache-Control"]=="no-store"
    assert response.headers["X-Content-Type-Options"]=="nosniff"
    assert response.headers["X-Frame-Options"]=="DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["Strict-Transport-Security"]=="max-age=31536000"

