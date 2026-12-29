from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token, hash_password
from app.database.connection import Base, get_db
from app.database.models import Business, Conversation, Customer, Message, User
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


def _seed_owner_with_conversations(db):
    business = Business(name="CRM Clinic", slug="crm-clinic", timezone="UTC")
    db.add(business)
    db.flush()
    owner = User(
        business_id=business.id,
        email="owner@crmclinic.test",
        full_name="Clinic Owner",
        password_hash=hash_password("StrongPass123!"),
    )
    db.add(owner)
    alice = Customer(
        business_id=business.id,
        full_name="Alice Johnson",
        email="alice@example.com",
        phone="+15550101",
    )
    bob = Customer(
        business_id=business.id,
        full_name="Bob Smith",
        email="bob@example.com",
        phone="+15550202",
    )
    db.add_all([alice, bob])
    db.flush()

    wa_conv = Conversation(
        business_id=business.id,
        customer_id=alice.id,
        channel="whatsapp",
        status="open",
    )
    web_conv = Conversation(
        business_id=business.id,
        customer_id=bob.id,
        channel="web",
        status="open",
    )
    db.add_all([wa_conv, web_conv])
    db.flush()

    db.add_all([
        Message(conversation_id=wa_conv.id, sender="customer", content="Hi, can I reschedule?"),
        Message(conversation_id=wa_conv.id, sender="customer", content="Need Friday afternoon."),
        Message(conversation_id=web_conv.id, sender="customer", content="What are your prices?"),
    ])
    db.commit()
    token = create_access_token(owner.id)
    return {"Authorization": f"Bearer {token}"}, wa_conv.id, web_conv.id


def test_crm_inbox_filters_unread_summary_archive_and_retention():
    client, TestingSession = _make_test_client()
    try:
        with TestingSession() as db:
            headers, wa_id, web_id = _seed_owner_with_conversations(db)

        wa_list = client.get("/admin/conversations?channel=whatsapp", headers=headers)
        assert wa_list.status_code == 200
        assert [item["id"] for item in wa_list.json()] == [wa_id]
        assert wa_list.json()[0]["unread_count"] == 2

        phone_search = client.get("/admin/conversations?search=0202", headers=headers)
        assert phone_search.status_code == 200
        assert [item["id"] for item in phone_search.json()] == [web_id]

        msgs = client.get(f"/admin/conversations/{wa_id}/messages", headers=headers)
        assert msgs.status_code == 200
        assert len(msgs.json()) == 2
        after_read = client.get("/admin/conversations?status=unread", headers=headers)
        assert [item["id"] for item in after_read.json()] == [web_id]

        takeover = client.patch(f"/admin/conversations/{wa_id}", json={"status": "human"}, headers=headers)
        assert takeover.status_code == 200
        assert takeover.json()["status"] == "human"

        resolved = client.patch(f"/admin/conversations/{wa_id}", json={"status": "resolved"}, headers=headers)
        assert resolved.status_code == 200
        assert resolved.json()["status"] == "resolved"

        summary = client.post(f"/admin/conversations/{wa_id}/summary", headers=headers)
        assert summary.status_code == 200
        assert len(summary.json()["summary"]) > 10

        archived = client.patch(f"/admin/conversations/{wa_id}", json={"is_archived": True}, headers=headers)
        assert archived.status_code == 200
        assert archived.json()["is_archived"] is True
        active_inbox = client.get("/admin/conversations", headers=headers)
        assert [item["id"] for item in active_inbox.json()] == [web_id]

        blocked_perm = client.delete(f"/admin/conversations/{web_id}?permanent=true", headers=headers)
        assert blocked_perm.status_code == 409

        soft_del = client.delete(f"/admin/conversations/{web_id}", headers=headers)
        assert soft_del.status_code == 200
        assert soft_del.json()["deleted_at"] is not None
        assert soft_del.json()["retention_until"] is not None

        restored = client.post(f"/admin/conversations/{web_id}/restore", headers=headers)
        assert restored.status_code == 200
        assert restored.json()["deleted_at"] is None

        client.delete(f"/admin/conversations/{web_id}", headers=headers)
        perm_del = client.delete(f"/admin/conversations/{web_id}?permanent=true", headers=headers)
        assert perm_del.status_code == 200
        with TestingSession() as db:
            assert db.scalar(select(Conversation).where(Conversation.id == web_id)) is None
    finally:
        app.dependency_overrides.clear()
