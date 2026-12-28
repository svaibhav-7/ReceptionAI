import hashlib
import hmac

from fastapi.testclient import TestClient

from app.main import app
from app.core.config import settings


client = TestClient(app)


def test_webhook_verification_uses_shared_token():
    challenge = "expected-challenge"
    original = settings.WHATSAPP_VERIFY_TOKEN
    settings.WHATSAPP_VERIFY_TOKEN = "test-verify-token"
    try:
        response = client.get(
            "/whatsapp/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "test-verify-token",
                "hub.challenge": challenge,
            },
        )
        assert response.status_code == 200
        assert response.text == challenge
    finally:
        settings.WHATSAPP_VERIFY_TOKEN = original


def test_webhook_rejects_invalid_signature():
    original = settings.META_APP_SECRET
    settings.META_APP_SECRET = "test-app-secret"
    try:
        body = b'{"object":"whatsapp_business_account","entry":[]}'
        response = client.post(
            "/whatsapp/webhook",
            content=body,
            headers={"X-Hub-Signature-256": "sha256=invalid"},
        )
        assert response.status_code == 401
    finally:
        settings.META_APP_SECRET = original


def test_webhook_accepts_valid_signature_and_empty_entries():
    original = settings.META_APP_SECRET
    settings.META_APP_SECRET = "test-app-secret"
    try:
        body = b'{"object":"whatsapp_business_account","entry":[]}'
        signature = "sha256=" + hmac.new(
            settings.META_APP_SECRET.encode("utf-8"),
            body,
            hashlib.sha256,
        ).hexdigest()
        response = client.post(
            "/whatsapp/webhook",
            content=body,
            headers={"X-Hub-Signature-256": signature},
        )
        assert response.status_code == 200
        assert response.json() == {"status": "received"}
    finally:
        settings.META_APP_SECRET = original


def test_security_headers_are_present():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
