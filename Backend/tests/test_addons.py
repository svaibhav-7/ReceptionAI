from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token, hash_password
from app.database.connection import Base, get_db
from app.database.models import (
    Business,
    FeatureEntitlement,
    PlatformAdmin,
    User,
)
from app.main import app


def _make_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with TestingSession() as db:
        business = Business(
            name="Add-on Clinic",
            slug="add-on-clinic",
            account_status="active",
        )
        db.add(business)
        db.flush()
        owner = User(
            business_id=business.id,
            email="owner@addon.test",
            full_name="Owner",
            password_hash=hash_password("StrongPass123!"),
        )
        admin = PlatformAdmin(
            email="admin@example.com",
            full_name="Admin",
            password_hash=hash_password("AdminPass123!"),
            is_super_admin=True,
            is_active=True,
        )
        db.add_all([owner, admin])
        db.commit()
        owner_id = owner.id

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    return client, TestingSession, owner_id


def test_add_on_order_completion_activates_entitlement():
    client, TestingSession, owner_id = _make_client()
    owner_headers = {
        "Authorization": f"Bearer {create_access_token(owner_id)}",
    }

    catalog = client.get("/admin/add-ons", headers=owner_headers)
    assert catalog.status_code == 200
    assert "custom_website" in {item["code"] for item in catalog.json()}

    created = client.post(
        "/admin/add-ons/orders",
        json={
            "add_on_code": "custom_website",
            "requirements": {"pages": ["Home", "Services"], "chatbot": True},
        },
        headers=owner_headers,
    )
    assert created.status_code == 201
    order_id = created.json()["id"]

    login = client.post(
        "/platform-admin/auth/login",
        data={"username": "admin@example.com", "password": "AdminPass123!"},
    )
    assert login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    updated = client.patch(
        f"/platform-admin/add-ons/orders/{order_id}",
        json={
            "status": "completed",
            "payment_status": "paid",
            "payment_reference": "manual-001",
        },
        headers=admin_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "completed"

    with TestingSession() as db:
        entitlement = db.scalar(
            select(FeatureEntitlement).where(
                FeatureEntitlement.feature_code == "custom_website"
            )
        )
        assert entitlement is not None
        assert entitlement.is_enabled is True

    app.dependency_overrides.clear()
