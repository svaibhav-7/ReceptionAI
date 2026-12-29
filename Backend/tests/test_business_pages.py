from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import models
from app.database.connection import Base
from app.routers.auth import _business_slug
from app.routers.public import _business_by_key


def test_business_slug_is_readable_and_unique_by_id():
    assert _business_slug("Smile & Dental").startswith("smile-dental-")
    assert _business_slug("東京").startswith("business-")


def test_public_business_lookup_supports_slug_and_existing_numeric_id():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        business = models.Business(
            name="Glow Salon",
            slug="glow-salon-1",
            logo_url=None,
        )
        db.add(business)
        db.commit()

        assert _business_by_key(db, business.slug).id == business.id
        assert _business_by_key(db, str(business.id)).id == business.id
        assert _business_by_key(db, "missing-business") is None


def test_customer_page_can_be_disabled():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        business = models.Business(
            name="Website First",
            slug="website-first-1",
            has_website=True,
            website_url="https://example.com",
            customer_page_enabled=False,
        )
        db.add(business)
        db.commit()

        assert business.has_website is True
        assert business.website_url == "https://example.com"
        assert business.customer_page_enabled is False
