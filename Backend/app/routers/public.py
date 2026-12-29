from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Business, Service
from app.schemas.admin import ServiceResponse
from app.schemas.public import PublicBusinessResponse
from app.services.subscription_service import (
    refresh_subscription_status,
    subscription_features_allowed,
)


router = APIRouter(prefix="/public", tags=["public"])


BusinessKey = Annotated[
    str,
    Path(min_length=1, max_length=160, pattern=r"^[a-z0-9-]+$"),
]


def _business_by_key(db: Session, business_key: str) -> Business | None:
    if business_key.isdecimal():
        return db.get(Business, int(business_key))
    return db.scalar(select(Business).where(Business.slug == business_key))


def _is_available(db: Session, business: Business) -> bool:
    refresh_subscription_status(db, business)
    return (
        business.account_status == "active"
        and subscription_features_allowed(business)
    )


@router.get(
    "/businesses/{business_key}",
    response_model=PublicBusinessResponse,
)
def get_public_business(
    business_key: BusinessKey,
    db: Session = Depends(get_db),
) -> Business:
    business = _business_by_key(db, business_key)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    if not _is_available(db, business) or business.customer_page_enabled is not True:
        raise HTTPException(status_code=404, detail="Customer page is not enabled.")
    return business


@router.get(
    "/businesses/{business_key}/services",
    response_model=list[ServiceResponse],
)
def get_public_services(
    business_key: BusinessKey,
    db: Session = Depends(get_db),
) -> list[Service]:
    business = _business_by_key(db, business_key)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    if not _is_available(db, business) or business.customer_page_enabled is not True:
        raise HTTPException(status_code=404, detail="Customer page is not enabled.")
    return db.scalars(
        select(Service)
        .where(
            Service.business_id == business.id,
            Service.is_active.is_(True),
        )
        .order_by(Service.name)
    ).all()
