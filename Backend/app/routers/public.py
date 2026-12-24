from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Business, Service
from app.schemas.admin import ServiceResponse
from app.schemas.public import PublicBusinessResponse


router = APIRouter(prefix="/public", tags=["public"])


@router.get(
    "/businesses/{business_id}",
    response_model=PublicBusinessResponse,
)
def get_public_business(
    business_id: Annotated[int, Path(ge=1)],
    db: Session = Depends(get_db),
) -> Business:
    business = db.get(Business, business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    return business


@router.get(
    "/businesses/{business_id}/services",
    response_model=list[ServiceResponse],
)
def get_public_services(
    business_id: Annotated[int, Path(ge=1)],
    db: Session = Depends(get_db),
) -> list[Service]:
    if db.get(Business, business_id) is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    return db.scalars(
        select(Service)
        .where(
            Service.business_id == business_id,
            Service.is_active.is_(True),
        )
        .order_by(Service.name)
    ).all()
