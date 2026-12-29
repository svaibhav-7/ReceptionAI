import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password
from app.database.connection import Base, get_db
from app.database.models import (
    Business,
    Conversation,
    Customer,
    Message,
    PlatformAdmin,
    User,
    WhatsAppOutboundMessage,
)
from app.main import app
from app.services import ai_engine, whatsapp_service


@pytest.fixture
def platform_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)
    with testing_session() as db:
        business = Business(
            name="Admin Test Clinic",
            slug="admin-test-clinic",
            email="owner@example.com",
            account_status="active",
            customer_page_enabled=True,
        )
        db.add(business)
        db.flush()
        db.add(
            User(
                business_id=business.id,
                email="owner@example.com",
                password_hash=hash_password("Owner-Passphrase-123"),
                full_name="Clinic Owner",
            )
        )
        db.add(
            PlatformAdmin(
                email="root@example.com",
                password_hash=hash_password("Admin-Passphrase-123"),
                full_name="Platform Owner",
                is_super_admin=True,
                is_active=True,
            )
        )
        db.commit()

    def override_get_db():
        with testing_session() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _admin_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/platform-admin/auth/login",
        data={
            "username": "root@example.com",
            "password": "Admin-Passphrase-123",
        },
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_platform_admin_can_add_and_remove_admins(platform_client: TestClient):
    headers = _admin_headers(platform_client)
    assert platform_client.get("/admin/settings", headers=headers).status_code == 401
    created = platform_client.post(
        "/platform-admin/admins",
        headers=headers,
        json={
            "email": "new-admin@example.com",
            "full_name": "New Admin",
            "password": "New-Admin-Passphrase-1",
        },
    )
    assert created.status_code == 201
    new_admin_id = created.json()["id"]

    admin_login = platform_client.post(
        "/platform-admin/auth/login",
        data={
            "username": "new-admin@example.com",
            "password": "New-Admin-Passphrase-1",
        },
    )
    assert admin_login.status_code == 200
    non_super_headers = {
        "Authorization": f"Bearer {admin_login.json()['access_token']}"
    }
    assert platform_client.get(
        "/platform-admin/admins", headers=non_super_headers
    ).status_code == 403
    assert platform_client.delete(
        f"/platform-admin/admins/{new_admin_id}", headers=headers
    ).status_code == 204


def test_suspending_business_blocks_owner_and_public_access(platform_client: TestClient):
    headers = _admin_headers(platform_client)
    changed = platform_client.patch(
        "/platform-admin/businesses/1",
        headers=headers,
        json={"account_status": "suspended"},
    )
    assert changed.status_code == 200
    assert changed.json()["account_status"] == "suspended"

    owner_login = platform_client.post(
        "/auth/login",
        data={
            "username": "owner@example.com",
            "password": "Owner-Passphrase-123",
        },
    )
    assert owner_login.status_code == 403
    public_page = platform_client.get("/public/businesses/admin-test-clinic")
    assert public_page.status_code == 404


def test_owner_can_save_assistant_settings_and_disable_website_chat(
    platform_client: TestClient,
):
    owner_login = platform_client.post(
        "/auth/login",
        data={
            "username": "owner@example.com",
            "password": "Owner-Passphrase-123",
        },
    )
    owner_headers = {
        "Authorization": f"Bearer {owner_login.json()['access_token']}"
    }
    saved = platform_client.patch(
        "/admin/settings",
        headers=owner_headers,
        json={
            "assistant_name": "Clinic Guide",
            "assistant_tone": "friendly",
            "supported_languages": ["English", "Hindi"],
            "escalation_rules": "For urgent changes, ask customers to call.",
            "website_chat_enabled": False,
            "whatsapp_enabled": True,
        },
    )
    assert saved.status_code == 200
    assert saved.json()["assistant_name"] == "Clinic Guide"
    assert saved.json()["supported_languages"] == ["English", "Hindi"]

    public_business = platform_client.get(
        "/public/businesses/admin-test-clinic"
    )
    assert public_business.status_code == 200
    assert public_business.json()["website_chat_enabled"] is False
    assert public_business.json()["assistant_name"] == "Clinic Guide"
    assert platform_client.post(
        "/chatbot/1/message",
        json={"message": "Can I book?"},
    ).status_code == 404


def test_owner_inbox_includes_conversation_channel_and_customer_phone(
    platform_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(ai_engine.settings, "AI_MODE", "mock")
    owner_login = platform_client.post(
        "/auth/login",
        data={
            "username": "owner@example.com",
            "password": "Owner-Passphrase-123",
        },
    )
    owner_headers = {
        "Authorization": f"Bearer {owner_login.json()['access_token']}"
    }

    created = platform_client.post(
        "/chatbot/1/message",
        json={"message": "What are your hours?"},
    )
    assert created.status_code == 200

    inbox = platform_client.get("/admin/conversations", headers=owner_headers)
    assert inbox.status_code == 200
    assert inbox.json()[0]["channel"] == "web"
    assert inbox.json()[0]["customer_phone"] is None


def test_owner_token_cannot_authenticate_as_platform_admin(platform_client: TestClient):
    owner_login = platform_client.post(
        "/auth/login",
        data={
            "username": "owner@example.com",
            "password": "Owner-Passphrase-123",
        },
    )
    assert owner_login.status_code == 200
    response = platform_client.get(
        "/platform-admin/overview",
        headers={"Authorization": f"Bearer {owner_login.json()['access_token']}"},
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("account_status", "whatsapp_enabled"),
    [("suspended", True), ("active", False)],
)
def test_unavailable_business_stops_queued_whatsapp_delivery(
    monkeypatch,
    account_status: str,
    whatsapp_enabled: bool,
):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)
    with testing_session() as db:
        business = Business(
            name="Suspended Clinic",
            slug="suspended-clinic",
            account_status=account_status,
            whatsapp_enabled=whatsapp_enabled,
            whatsapp_phone_number_id="phone-123",
            whatsapp_access_token_encrypted="encrypted-token",
        )
        db.add(business)
        db.flush()
        customer = Customer(business_id=business.id, full_name="Test Customer")
        db.add(customer)
        db.flush()
        conversation = Conversation(
            business_id=business.id,
            customer_id=customer.id,
            channel="whatsapp",
        )
        db.add(conversation)
        db.flush()
        message = Message(
            conversation_id=conversation.id,
            sender="assistant",
            content="Queued reply",
        )
        db.add(message)
        db.flush()
        delivery = WhatsAppOutboundMessage(
            message_id=message.id,
            recipient="+10000000000",
            status="pending",
        )
        db.add(delivery)
        db.commit()
        delivery_id = delivery.id

    def fail_if_sent(*args, **kwargs):
        raise AssertionError("A suspended business must not send WhatsApp messages.")

    monkeypatch.setattr(whatsapp_service, "send_whatsapp_message", fail_if_sent)
    with testing_session() as db:
        whatsapp_service.process_whatsapp_delivery(db, delivery_id)
        assert db.get(WhatsAppOutboundMessage, delivery_id).status == "cancelled"
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
