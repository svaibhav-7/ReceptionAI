from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models import Business, FeatureEntitlement


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _status_at(business: Business, now: datetime) -> str:
    if business.subscription_status not in {"active", "past_due"}:
        return business.subscription_status
    expires_at = _as_utc(business.subscription_expires_at)
    if expires_at is None:
        return business.subscription_status
    if now <= expires_at:
        return "active"
    grace_ends_at = expires_at + timedelta(days=settings.SUBSCRIPTION_GRACE_DAYS)
    return "past_due" if now <= grace_ends_at else "expired"


def refresh_subscription_status(
    db: Session,
    business: Business,
    *,
    now: datetime | None = None,
) -> str:
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("Subscription scan time must include a timezone.")

    next_status = _status_at(business, current_time.astimezone(timezone.utc))
    if next_status != business.subscription_status:
        business.subscription_status = next_status
        db.commit()
        db.refresh(business)
    return business.subscription_status


def subscription_features_allowed(
    business: Business,
    *,
    now: datetime | None = None,
) -> bool:
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("Subscription check time must include a timezone.")
    current_time = current_time.astimezone(timezone.utc)
    status = _status_at(business, current_time)
    if status in {"trial", "active"}:
        return True
    if status != "past_due":
        return False
    expires_at = _as_utc(business.subscription_expires_at)
    if expires_at is None:
        return False
    grace_ends_at = expires_at + timedelta(days=settings.SUBSCRIPTION_GRACE_DAYS)
    return current_time <= grace_ends_at


CORE_FEATURE_CODES = {
    "starter": (
        "ai_receptionist",
        "booking",
        "hosted_booking_page",
        "customer_crm",
        "email",
    ),
    "professional": (
        "ai_receptionist",
        "booking",
        "hosted_booking_page",
        "customer_crm",
        "email",
        "whatsapp",
        "human_handoff",
    ),
    "business": (
        "ai_receptionist",
        "booking",
        "hosted_booking_page",
        "customer_crm",
        "email",
        "whatsapp",
        "human_handoff",
        "advanced_analytics",
    ),
}


def sync_core_entitlements(
    db: Session,
    business: Business,
) -> None:
    allowed = subscription_features_allowed(business)
    feature_codes = set(CORE_FEATURE_CODES.get(business.subscription_plan or "", ()))
    for code in (
        "ai_receptionist",
        "booking",
        "hosted_booking_page",
        "customer_crm",
        "email",
        "whatsapp",
        "human_handoff",
        "advanced_analytics",
    ):
        entitlement = db.scalar(
            select(FeatureEntitlement).where(
                FeatureEntitlement.business_id == business.id,
                FeatureEntitlement.feature_code == code,
            )
        )
        if entitlement is None:
            entitlement = FeatureEntitlement(
                business_id=business.id,
                feature_code=code,
            )
            db.add(entitlement)
        entitlement.is_enabled = allowed and code in feature_codes
        entitlement.source = "subscription"
        entitlement.expires_at = business.subscription_expires_at
    db.commit()


def feature_entitlement_enabled(
    db: Session,
    business: Business,
    feature_code: str,
) -> bool:
    now = datetime.now(timezone.utc)
    entitlement = db.scalar(
        select(FeatureEntitlement).where(
            FeatureEntitlement.business_id == business.id,
            FeatureEntitlement.feature_code == feature_code,
        )
    )
    if entitlement is not None:
        if entitlement.expires_at is not None:
            expires_at = _as_utc(entitlement.expires_at)
            if expires_at is not None and now > expires_at:
                return False
        if entitlement.is_enabled:
            return True
    if feature_code in CORE_FEATURE_CODES.get(business.subscription_plan or "", ()):
        return subscription_features_allowed(business)
    return False


def run_subscription_expiration_scan() -> int:
    with SessionLocal() as db:
        businesses = db.scalars(
            select(Business).where(
                Business.subscription_status.in_(("active", "past_due")),
                Business.subscription_expires_at.is_not(None),
            )
        ).all()
        changed_count = 0
        for business in businesses:
            previous_status = business.subscription_status
            refresh_subscription_status(db, business)
            if business.subscription_status != previous_status:
                changed_count += 1
        return changed_count
