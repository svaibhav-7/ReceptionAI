from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.connection import Base
from app.database import models
from app.services.booking_engine import (
    SlotUnavailableError,
    book_appointment,
)


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    yield engine


def test_duplicate_confirmed_slot_is_rejected(db):
    with Session(db) as setup:
        business = models.Business(
            name="Test Clinic",
            slug="test-clinic-1",
            timezone="UTC",
            opening_hours={
                "monday": [{"open": "09:00", "close": "12:00"}],
            },
        )
        setup.add(business)
        setup.flush()
        service = models.Service(
            business_id=business.id,
            name="Consultation",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        setup.add(service)
        setup.commit()
        business_id = business.id
        service_id = service.id

    start = datetime.combine(
        date.today() + timedelta(days=7),
        time(hour=10, minute=0),
        tzinfo=timezone.utc,
    )
    while start.strftime("%A").lower() != "monday":
        start += timedelta(days=1)

    with Session(db) as booking_db:
        book_appointment(
            booking_db,
            business_id=business_id,
            service_id=service_id,
            customer_name="First Customer",
            customer_phone="+10000000001",
            customer_email=None,
            start_time=start,
        )
    with Session(db) as booking_db:
        try:
            book_appointment(
                booking_db,
                business_id=business_id,
                service_id=service_id,
                customer_name="Second Customer",
                customer_phone="+10000000002",
                customer_email=None,
                start_time=start,
            )
        except SlotUnavailableError:
            return
    raise AssertionError("The duplicate booking should be rejected")
