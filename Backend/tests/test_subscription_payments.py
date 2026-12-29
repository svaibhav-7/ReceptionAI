from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.database.connection import Base, get_db
from app.database.models import Business, User
from app.main import app


def _make_test_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), TestingSession


def _seed_business(db, *, expired=False):
    business = Business(
        name="Care Clinic",
        slug="care-clinic",
        timezone="UTC",
        account_status="active",
        website_chat_enabled=False,
        whatsapp_enabled=False,
        subscription_status="active" if expired else "trial",
        subscription_expires_at=(
            datetime.now(timezone.utc) - timedelta(days=2) if expired else None
        ),
    )
    db.add(business)
    db.flush()
    owner = User(
        business_id=business.id,
        email="owner@careclinic.test",
        full_name="Owner",
        password_hash=hash_password("StrongPass123!"),
    )
    db.add(owner)
    db.commit()
    token = create_access_token(owner.id)
    return {"Authorization": f"Bearer {token}"}, business.id


def test_subscription_checkout_signature_verification_and_activation():
    client, TestingSession = _make_test_client()
    try:
        with TestingSession() as db:
            headers, _ = _seed_business(db)

        overview = client.get("/admin/subscription", headers=headers)
        assert overview.status_code == 200
        plans = {p["id"]: p for p in overview.json()["plans"]}
        assert plans["starter"]["monthly_inr"] == 999
        assert plans["starter"]["yearly_inr"] == 9999
        assert plans["professional"]["monthly_inr"] == 1499
        assert plans["professional"]["yearly_inr"] == 14999
        assert plans["business"]["monthly_inr"] == 2999
        assert plans["business"]["yearly_inr"] == 29999

        # Failed payment branch: stays failed and does not activate business
        failed_order = client.post(
            "/admin/subscription/checkout",
            json={"plan": "starter", "interval": "monthly"},
            headers=headers,
        ).json()
        assert failed_order["amount_inr"] == 999
        failed_verify = client.post(
            "/admin/subscription/verify",
            json={"order_id": failed_order["order_id"], "simulate_failure": True},
            headers=headers,
        )
        assert failed_verify.status_code == 200
        assert failed_verify.json()["status"] == "failed"
        assert failed_verify.json()["subscription"]["subscription_status"] == "trial"
        assert failed_verify.json()["subscription"]["website_chat_enabled"] is False

        # Invalid signature rejected
        bad_order = client.post(
            "/admin/subscription/checkout",
            json={"plan": "professional", "interval": "yearly"},
            headers=headers,
        ).json()
        assert bad_order["amount_inr"] == 14999
        bad_sig = client.post(
            "/admin/subscription/verify",
            json={
                "order_id": bad_order["order_id"],
                "payment_id": bad_order["sandbox_payment_id"],
                "signature": "invalid-signature",
            },
            headers=headers,
        )
        assert bad_sig.status_code == 400

        # Valid signature activates the plan without changing saved channel choices.
        good_order = client.post(
            "/admin/subscription/checkout",
            json={"plan": "professional", "interval": "yearly"},
            headers=headers,
        ).json()
        verified = client.post(
            "/admin/subscription/verify",
            json={
                "order_id": good_order["order_id"],
                "payment_id": good_order["sandbox_payment_id"],
                "signature": good_order["sandbox_signature"],
            },
            headers=headers,
        )
        assert verified.status_code == 200
        sub = verified.json()["subscription"]
        assert verified.json()["status"] == "paid"
        assert sub["subscription_plan"] == "professional"
        assert sub["subscription_interval"] == "yearly"
        assert sub["subscription_status"] == "active"
        assert sub["account_status"] == "active"
        assert sub["website_chat_enabled"] is False
        assert sub["whatsapp_enabled"] is False
        assert sub["days_remaining"] >= 364
    finally:
        app.dependency_overrides.clear()


def test_subscription_expiry_monitoring_marks_expired():
    client, TestingSession = _make_test_client()
    try:
        with TestingSession() as db:
            headers, _ = _seed_business(db, expired=True)

        overview = client.get("/admin/subscription", headers=headers)
        assert overview.status_code == 200
        assert overview.json()["subscription_status"] == "past_due"
        assert overview.json()["grace_days_remaining"] > 0
    finally:
        app.dependency_overrides.clear()


def test_production_checkout_never_uses_sandbox(
    monkeypatch: pytest.MonkeyPatch,
):
    client, TestingSession = _make_test_client()
    try:
        with TestingSession() as db:
            headers, _ = _seed_business(db)

        monkeypatch.setattr(settings, "ENVIRONMENT", "development")
        monkeypatch.setattr(settings, "RAZORPAY_KEY_ID", "")
        monkeypatch.setattr(settings, "RAZORPAY_KEY_SECRET", "")
        order = client.post(
            "/admin/subscription/checkout",
            json={"plan": "starter", "interval": "monthly"},
            headers=headers,
        )
        assert order.status_code == 200

        monkeypatch.setattr(settings, "ENVIRONMENT", "production")
        blocked_checkout = client.post(
            "/admin/subscription/checkout",
            json={"plan": "starter", "interval": "monthly"},
            headers=headers,
        )
        assert blocked_checkout.status_code == 503

        blocked_verification = client.post(
            "/admin/subscription/verify",
            json={
                "order_id": order.json()["order_id"],
                "payment_id": order.json()["sandbox_payment_id"],
                "signature": order.json()["sandbox_signature"],
            },
            headers=headers,
        )
        assert blocked_verification.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_expired_subscription_loses_customer_features_but_can_be_renewed():
    client, TestingSession = _make_test_client()
    try:
        with TestingSession() as db:
            headers, business_id = _seed_business(db, expired=True)
            business = db.get(Business, business_id)
            business.customer_page_enabled = True
            business.website_chat_enabled = True

            db.commit()

        grace_overview = client.get("/admin/subscription", headers=headers)
        assert grace_overview.status_code == 200
        assert grace_overview.json()["subscription_status"] == "past_due"
        assert client.get("/public/businesses/care-clinic").status_code == 200

        with TestingSession() as db:
            business = db.get(Business, business_id)
            business.subscription_expires_at = (
                datetime.now(timezone.utc) - timedelta(days=8)
            )
            db.commit()

        overview = client.get("/admin/subscription", headers=headers)
        assert overview.status_code == 200
        assert overview.json()["subscription_status"] == "expired"
        assert overview.json()["account_status"] == "active"
        assert client.get("/public/businesses/care-clinic").status_code == 404
        assert client.post(
            f"/chatbot/{business_id}/message",
            json={"message": "Hello"},
        ).status_code == 404
    finally:
        app.dependency_overrides.clear()
