from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database.connection import get_db
from app.database.models import Business, User
from app.schemas.whatsapp import (
    WhatsAppIntegrationResponse,
    WhatsAppIntegrationUpdate,
)
from app.services.whatsapp_service import (
    WhatsAppConfigurationError,
    encrypt_access_token,
)


router = APIRouter(prefix="/admin/whatsapp", tags=["WhatsApp integration"])
CurrentUser = Annotated[User, Depends(get_current_user)]


def _response(business: Business) -> WhatsAppIntegrationResponse:
    return WhatsAppIntegrationResponse(
        configured=bool(
            business.whatsapp_phone_number_id
            and business.whatsapp_access_token_encrypted
        ),
        phone_number_id=business.whatsapp_phone_number_id,
        access_token_saved=bool(business.whatsapp_access_token_encrypted),
    )


@router.get("", response_model=WhatsAppIntegrationResponse)
def get_whatsapp_integration(
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> WhatsAppIntegrationResponse:
    business = db.get(Business, user.business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    return _response(business)


@router.put("", response_model=WhatsAppIntegrationResponse)
def save_whatsapp_integration(
    request: WhatsAppIntegrationUpdate,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> WhatsAppIntegrationResponse:
    business = db.get(Business, user.business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    try:
        encrypted_token = encrypt_access_token(request.access_token)
    except WhatsAppConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error

    business.whatsapp_phone_number_id = request.phone_number_id
    business.whatsapp_access_token_encrypted = encrypted_token
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That WhatsApp phone number is already connected to another business.",
        ) from error
    db.refresh(business)
    return _response(business)


@router.delete("", response_model=WhatsAppIntegrationResponse)
def remove_whatsapp_integration(
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> WhatsAppIntegrationResponse:
    business = db.get(Business, user.business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    business.whatsapp_phone_number_id = None
    business.whatsapp_access_token_encrypted = None
    db.commit()
    return _response(business)
