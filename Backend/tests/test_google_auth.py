import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.security import hash_password
from app.database.connection import Base, get_db
from app.database.models import Business, User
from app.main import app
from app.routers import auth as auth_router


@pytest.fixture
def google_auth_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        with testing_session() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, testing_session
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_google_signup_creates_owner_and_separate_business_email(
    google_auth_client,
    monkeypatch: pytest.MonkeyPatch,
):
    client, testing_session = google_auth_client
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-google-client-id")
    monkeypatch.setattr(
        auth_router.id_token,
        "verify_oauth2_token",
        lambda credential, request, audience: {
            "sub": "google-user-001",
            "email": "Owner@Example.com",
            "email_verified": True,
            "name": "Google Owner",
        },
    )

    response = client.post(
        "/auth/google",
        json={
            "credential": "x" * 24,
            "mode": "register",
            "business_name": "Care Clinic",
            "business_email": "contact@careclinic.example.com",
            "website_url": "https://careclinic.example.com",
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["user"]["email"] == "owner@example.com"
    with testing_session() as db:
        user = db.query(User).one()
        business = db.query(Business).one()
        assert user.google_sub == "google-user-001"
        assert user.full_name == "Google Owner"
        assert business.email == "contact@careclinic.example.com"
        assert business.has_website is True
        assert business.website_url == "https://careclinic.example.com/"


def test_password_signup_without_website_leaves_website_unconfigured(
    google_auth_client,
):
    client, testing_session = google_auth_client

    response = client.post(
        "/auth/register",
        json={
            "email": "owner@example.com",
            "password": "Owner-Password-123",
            "full_name": "Owner",
            "business_name": "Care Clinic",
        },
    )

    assert response.status_code == 201, response.text
    with testing_session() as db:
        business = db.query(Business).one()
        assert business.has_website is None
        assert business.website_url is None


def test_google_login_links_existing_owner_by_verified_email(
    google_auth_client,
    monkeypatch: pytest.MonkeyPatch,
):
    client, testing_session = google_auth_client
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-google-client-id")
    monkeypatch.setattr(
        auth_router.id_token,
        "verify_oauth2_token",
        lambda credential, request, audience: {
            "sub": "google-user-002",
            "email": "owner@example.com",
            "email_verified": True,
        },
    )
    with testing_session() as db:
        business = Business(name="Care Clinic", slug="care-clinic")
        db.add(business)
        db.flush()
        db.add(
            User(
                business_id=business.id,
                email="owner@example.com",
                password_hash=hash_password("Owner-Password-123"),
                full_name="Owner",
            )
        )
        db.commit()

    response = client.post(
        "/auth/google",
        json={"credential": "x" * 24, "mode": "login"},
    )

    assert response.status_code == 200
    with testing_session() as db:
        assert db.query(User).one().google_sub == "google-user-002"


def test_google_auth_rejects_unverified_email(
    google_auth_client,
    monkeypatch: pytest.MonkeyPatch,
):
    client, _ = google_auth_client
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-google-client-id")
    monkeypatch.setattr(
        auth_router.id_token,
        "verify_oauth2_token",
        lambda credential, request, audience: {
            "sub": "google-user-003",
            "email": "owner@example.com",
            "email_verified": False,
        },
    )

    response = client.post(
        "/auth/google",
        json={"credential": "x" * 24, "mode": "login"},
    )

    assert response.status_code == 401
