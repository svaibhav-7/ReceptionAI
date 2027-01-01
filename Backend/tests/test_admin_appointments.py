from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token, hash_password
from app.database.connection import Base, get_db
from app.database.models import Business, Service, User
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


def test_admin_create_reschedule_and_complete_appointment():
    client, TestingSession = _make_test_client()
    try:
        with TestingSession() as db:
            business = Business(
                name="Demo Clinic",
                slug="demo-clinic",
                timezone="UTC",
                opening_hours={
                    "monday": [{"open": "09:00", "close": "17:00"}],
                    "tuesday": [{"open": "09:00", "close": "17:00"}],
                    "wednesday": [{"open": "09:00", "close": "17:00"}],
                    "thursday": [{"open": "09:00", "close": "17:00"}],
                    "friday": [{"open": "09:00", "close": "17:00"}],
                    "saturday": [{"open": "09:00", "close": "17:00"}],
                    "sunday": [{"open": "09:00", "close": "17:00"}],
                },
            )
            db.add(business)
            db.flush()
            owner = User(
                business_id=business.id,
                email="owner@democlinic.test",
                full_name="Owner",
                password_hash=hash_password("StrongPass123!"),
            )
            service = Service(
                business_id=business.id,
                name="Consultation",
                duration_minutes=30,
                price=500,
                is_active=True,
            )
            db.add_all([owner, service])
            db.commit()
            headers = {"Authorization": f"Bearer {create_access_token(owner.id)}"}
            service_id = service.id

        target_date = (datetime.now(timezone.utc) + timedelta(days=2)).date().isoformat()
        avail = client.get(
            f"/admin/appointments/availability?service_id={service_id}&requested_date={target_date}",
            headers=headers,
        )
        assert avail.status_code == 200
        slots = avail.json()["slots"]
        assert len(slots) >= 2

        created = client.post(
            "/admin/appointments",
            json={
                "service_id": service_id,
                "customer_name": "Riya Sharma",
                "customer_phone": "+919876543210",
                "start_time": slots[0],
            },
            headers=headers,
        )
        assert created.status_code == 201
        appt_id = created.json()["id"]
        assert created.json()["status"] == "confirmed"

        rescheduled = client.patch(
            f"/admin/appointments/{appt_id}",
            json={"start_time": slots[1]},
            headers=headers,
        )
        assert rescheduled.status_code == 200
        assert rescheduled.json()["start_time"] != created.json()["start_time"]

        completed = client.patch(
            f"/admin/appointments/{appt_id}",
            json={"status": "completed"},
            headers=headers,
        )
        assert completed.status_code == 200
        assert completed.json()["status"] == "completed"
    finally:
        app.dependency_overrides.clear()
