import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Query, status
from jose import JWTError, jwt
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi.security import OAuth2PasswordBearer

from app.core.config import settings
from app.core.security import ALGORITHM, hash_password, verify_password
from app.database.connection import get_db
from app.database.models import (
    Appointment,
    AppointmentReminder,
    Business,
    BusinessClosure,
    BusinessFAQ,
    Conversation,
    Customer,
    Message,
    PaymentTransaction,
    PlatformAdmin,
    Service,
    User,
    AuditLog,
    AdminAction,
    WhatsAppOutboundMessage,
)


router = APIRouter(prefix="/platform-admin", tags=["platform administration"])
platform_admin_oauth = OAuth2PasswordBearer(
    tokenUrl="/platform-admin/auth/login"
)


class PlatformAdminSummary(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    is_super_admin: bool


class PlatformAdminAuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    admin: PlatformAdminSummary


class PlatformAdminCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=12, max_length=72)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().casefold()

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name must not be blank.")
        return value

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be no more than 72 UTF-8 bytes.")
        return value


class BusinessCreateRequest(BaseModel):
    business_name: str = Field(min_length=1, max_length=255)
    owner_name: str = Field(min_length=1, max_length=255)
    owner_email: EmailStr
    owner_password: str = Field(min_length=12, max_length=72)
    phone: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=500)

    @field_validator("owner_email")
    @classmethod
    def normalize_owner_email(cls, value: EmailStr) -> str:
        return str(value).strip().casefold()

    @field_validator("business_name", "owner_name")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This value must not be blank.")
        return value

    @field_validator("owner_password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be no more than 72 UTF-8 bytes.")
        return value


class BusinessControlUpdate(BaseModel):
    account_status: Literal["active", "suspended"] | None = None
    subscription_plan: str | None = Field(default=None, max_length=64)
    subscription_interval: Literal["monthly", "yearly"] | None = None
    subscription_status: Literal[
        "trial", "active", "past_due", "cancelled", "expired"
    ] | None = None
    subscription_expires_at: datetime | None = None

    @field_validator("subscription_plan")
    @classmethod
    def normalize_plan(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Plan name must not be blank.")
        return value


class BusinessAdminItem(BaseModel):
    id: int
    name: str
    slug: str
    email: str | None
    phone: str | None
    address: str | None
    account_status: str
    subscription_plan: str | None
    subscription_interval: str | None
    subscription_status: str
    subscription_expires_at: datetime | None
    owners: list[dict[str, str]]


class PlatformOverview(BaseModel):
    businesses_total: int
    businesses_active: int
    businesses_suspended: int
    owners_total: int
    subscriptions_active: int
    subscriptions_past_due: int


def _admin_summary(admin: PlatformAdmin) -> PlatformAdminSummary:
    return PlatformAdminSummary(
        id=admin.id,
        email=admin.email,
        full_name=admin.full_name,
        is_super_admin=admin.is_super_admin,
    )


def _platform_admin_token(admin_id: int) -> str:
    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    return jwt.encode(
        {
            "sub": str(admin_id),
            "exp": expires_at,
            "token_type": "platform_admin",
        },
        settings.SECRET_KEY,
        algorithm=ALGORITHM,
    )


def _require_platform_admin(
    token: Annotated[str, Depends(platform_admin_oauth)],
    db: Session = Depends(get_db),
) -> PlatformAdmin:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Platform administrator authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        subject = payload.get("sub")
        if payload.get("token_type") != "platform_admin" or not isinstance(subject, str):
            raise unauthorized
        admin_id = int(subject)
    except (JWTError, ValueError) as error:
        raise unauthorized from error

    admin = db.get(PlatformAdmin, admin_id)
    if admin is None or not admin.is_active:
        raise unauthorized
    return admin


CurrentPlatformAdmin = Annotated[PlatformAdmin, Depends(_require_platform_admin)]


def _require_super_admin(admin: CurrentPlatformAdmin) -> PlatformAdmin:
    if not admin.is_super_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a super administrator can manage administrator accounts.",
        )
    return admin


SuperPlatformAdmin = Annotated[PlatformAdmin, Depends(_require_super_admin)]


@router.post("/auth/login", response_model=PlatformAdminAuthResponse)
def platform_admin_login(
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: Session = Depends(get_db),
) -> PlatformAdminAuthResponse:
    admin = db.scalar(
        select(PlatformAdmin).where(
            PlatformAdmin.email == username.strip().casefold(),
            PlatformAdmin.is_active.is_(True),
        )
    )
    if admin is None or not verify_password(password, admin.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return PlatformAdminAuthResponse(
        access_token=_platform_admin_token(admin.id),
        admin=_admin_summary(admin),
    )


@router.get("/auth/me", response_model=PlatformAdminSummary)
def get_platform_admin_profile(admin: CurrentPlatformAdmin) -> PlatformAdminSummary:
    return _admin_summary(admin)


@router.get("/overview", response_model=PlatformOverview)
def get_platform_overview(
    admin: CurrentPlatformAdmin,
    db: Session = Depends(get_db),
) -> PlatformOverview:
    return PlatformOverview(
        businesses_total=db.scalar(select(func.count(Business.id))) or 0,
        businesses_active=db.scalar(
            select(func.count(Business.id)).where(Business.account_status == "active")
        )
        or 0,
        businesses_suspended=db.scalar(
            select(func.count(Business.id)).where(Business.account_status == "suspended")
        )
        or 0,
        owners_total=db.scalar(select(func.count(User.id))) or 0,
        subscriptions_active=db.scalar(
            select(func.count(Business.id)).where(
                Business.subscription_status == "active"
            )
        )
        or 0,
        subscriptions_past_due=db.scalar(
            select(func.count(Business.id)).where(
                Business.subscription_status == "past_due"
            )
        )
        or 0,
    )


def _business_item(db: Session, business: Business) -> BusinessAdminItem:
    owners = db.scalars(
        select(User)
        .where(User.business_id == business.id)
        .order_by(User.id)
    ).all()
    return BusinessAdminItem(
        id=business.id,
        name=business.name,
        slug=business.slug,
        email=business.email,
        phone=business.phone,
        address=business.address,
        account_status=business.account_status,
        subscription_plan=business.subscription_plan,
        subscription_interval=business.subscription_interval,
        subscription_status=business.subscription_status,
        subscription_expires_at=business.subscription_expires_at,
        owners=[
            {"name": owner.full_name, "email": owner.email}
            for owner in owners
        ],
    )


@router.get("/businesses", response_model=list[BusinessAdminItem])
def list_platform_businesses(
    admin: CurrentPlatformAdmin,
    db: Session = Depends(get_db),
    search: str | None = Query(default=None, max_length=200),
) -> list[BusinessAdminItem]:
    statement = select(Business).order_by(Business.id.desc())
    if search and search.strip():
        term = f"%{search.strip()}%"
        owner_business_ids = select(User.business_id).where(
            or_(User.email.ilike(term), User.full_name.ilike(term))
        )
        statement = statement.where(
            or_(
                Business.name.ilike(term),
                Business.email.ilike(term),
                Business.phone.ilike(term),
                Business.id.in_(owner_business_ids),
            )
        )
    businesses = db.scalars(statement.limit(500)).all()
    return [_business_item(db, business) for business in businesses]


@router.post(
    "/businesses",
    response_model=BusinessAdminItem,
    status_code=status.HTTP_201_CREATED,
)
def create_platform_business(
    request: BusinessCreateRequest,
    admin: CurrentPlatformAdmin,
    db: Session = Depends(get_db),
) -> BusinessAdminItem:
    slug_base = re.sub(
        r"[^a-z0-9]+", "-", request.business_name.casefold()
    ).strip("-") or "business"
    business = Business(
        name=request.business_name,
        slug=f"{slug_base[:145].rstrip('-')}-{secrets.token_hex(3)}",
        email=request.owner_email,
        phone=request.phone,
        address=request.address,
        account_status="active",
        subscription_status="trial",
    )
    try:
        with db.begin():
            db.add(business)
            db.flush()
            db.add(
                User(
                    business_id=business.id,
                    email=request.owner_email,
                    password_hash=hash_password(request.owner_password),
                    full_name=request.owner_name,
                )
            )
            db.flush()
    except IntegrityError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A business or owner already uses that email.",
        ) from error
    db.refresh(business)
    return _business_item(db, business)


@router.patch("/businesses/{business_id}", response_model=BusinessAdminItem)
def update_platform_business(
    business_id: int,
    request: BusinessControlUpdate,
    admin: CurrentPlatformAdmin,
    db: Session = Depends(get_db),
) -> BusinessAdminItem:
    business = db.get(Business, business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    updates = request.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="No changes were provided.")
    if any(
        updates.get(field) is None
        for field in ("account_status", "subscription_status")
        if field in updates
    ):
        raise HTTPException(status_code=422, detail="Status values cannot be blank.")
    for field, value in updates.items():
        setattr(business, field, value)
    db.commit()
    db.refresh(business)
    return _business_item(db, business)


@router.delete(
    "/businesses/{business_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_platform_business(
    business_id: int,
    admin: CurrentPlatformAdmin,
    db: Session = Depends(get_db),
) -> None:
    business = db.get(Business, business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")

    conversation_ids = select(Conversation.id).where(
        Conversation.business_id == business_id
    )
    message_ids = select(Message.id).where(
        Message.conversation_id.in_(conversation_ids)
    )
    appointment_ids = select(Appointment.id).where(
        Appointment.business_id == business_id
    )

    db.execute(
        delete(WhatsAppOutboundMessage).where(
            WhatsAppOutboundMessage.message_id.in_(message_ids)
        )
    )
    db.execute(delete(Message).where(Message.conversation_id.in_(conversation_ids)))
    db.execute(delete(Conversation).where(Conversation.business_id == business_id))
    db.execute(
        delete(AppointmentReminder).where(
            AppointmentReminder.appointment_id.in_(appointment_ids)
        )
    )
    db.execute(delete(Appointment).where(Appointment.business_id == business_id))
    db.execute(
        delete(PaymentTransaction).where(
            PaymentTransaction.business_id == business_id
        )
    )
    db.execute(delete(BusinessFAQ).where(BusinessFAQ.business_id == business_id))
    db.execute(
        delete(BusinessClosure).where(BusinessClosure.business_id == business_id)
    )
    db.execute(delete(Service).where(Service.business_id == business_id))
    db.execute(delete(Customer).where(Customer.business_id == business_id))
    db.execute(delete(User).where(User.business_id == business_id))
    db.delete(business)
    db.commit()


@router.get("/admins", response_model=list[PlatformAdminSummary])
def list_platform_admins(
    admin: SuperPlatformAdmin,
    db: Session = Depends(get_db),
) -> list[PlatformAdminSummary]:
    admins = db.scalars(
        select(PlatformAdmin).order_by(PlatformAdmin.created_at, PlatformAdmin.id)
    ).all()
    return [_admin_summary(item) for item in admins]


@router.post(
    "/admins",
    response_model=PlatformAdminSummary,
    status_code=status.HTTP_201_CREATED,
)
def create_platform_admin(
    request: PlatformAdminCreate,
    admin: SuperPlatformAdmin,
    db: Session = Depends(get_db),
) -> PlatformAdminSummary:
    new_admin = PlatformAdmin(
        email=str(request.email),
        full_name=request.full_name,
        password_hash=hash_password(request.password),
        is_super_admin=False,
        is_active=True,
    )
    db.add(new_admin)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An administrator already uses that email.",
        ) from error
    db.refresh(new_admin)
    return _admin_summary(new_admin)


@router.delete("/admins/{admin_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_platform_admin(
    admin_id: int,
    admin: SuperPlatformAdmin,
    db: Session = Depends(get_db),
) -> None:
    target = db.get(PlatformAdmin, admin_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Administrator not found.")
    if target.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You cannot remove your own administrator account.",
        )
    if target.is_super_admin:
        active_super_admins = db.scalar(
            select(func.count(PlatformAdmin.id)).where(
                PlatformAdmin.is_super_admin.is_(True),
                PlatformAdmin.is_active.is_(True),
            )
        ) or 0
        if active_super_admins <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The last active super administrator cannot be removed.",
            )
    db.delete(target)
    db.commit()


@router.get("/audit")
def get_platform_audit(
    admin: CurrentPlatformAdmin,
    db: Session = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict]:
    logs = db.scalars(
        select(AuditLog)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": log.id,
            "business_id": log.business_id,
            "actor_type": log.actor_type,
            "actor_id": log.actor_id,
            "action": log.action,
            "target_type": log.target_type,
            "target_id": log.target_id,
            "metadata": log.metadata_,
            "created_at": log.created_at,
        }
        for log in logs
    ]


@router.get("/analytics")
def get_platform_analytics(
    admin: CurrentPlatformAdmin,
    db: Session = Depends(get_db),
) -> dict:
    business_count = db.scalar(select(func.count(Business.id))) or 0
    active_count = db.scalar(
        select(func.count(Business.id)).where(Business.account_status == "active")
    ) or 0
    subscription_count = db.scalar(
        select(func.count(Business.id)).where(
            Business.subscription_status == "active"
        )
    ) or 0
    customer_count = db.scalar(select(func.count(Customer.id))) or 0
    appointment_count = db.scalar(select(func.count(Appointment.id))) or 0
    completed_count = db.scalar(
        select(func.count(Appointment.id)).where(
            Appointment.status == "completed"
        )
    ) or 0
    conversation_count = db.scalar(select(func.count(Conversation.id))) or 0
    paid_revenue = db.scalar(
        select(func.coalesce(func.sum(PaymentTransaction.amount_inr), 0)).where(
            PaymentTransaction.status == "paid"
        )
    ) or 0
    return {
        "businesses": business_count,
        "active_businesses": active_count,
        "active_subscriptions": subscription_count,
        "customers": customer_count,
        "appointments": appointment_count,
        "completed_appointments": completed_count,
        "conversations": conversation_count,
        "paid_revenue_inr": int(paid_revenue),
    }
