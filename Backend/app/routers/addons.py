from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database.connection import get_db
from app.database.models import (
    AddOn,
    AddOnOrder,
    Business,
    BusinessAddOn,
    FeatureEntitlement,
    User,
    Website,
    WebsitePage,
    Domain,
)
from app.routers.platform_admin import _require_platform_admin


business_router = APIRouter(prefix="/admin/add-ons", tags=["add-ons"])
platform_router = APIRouter(prefix="/platform-admin/add-ons", tags=["add-ons"])
website_router = APIRouter(prefix="/admin/websites", tags=["websites"])
CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentPlatformAdmin = Annotated[
    object,
    Depends(_require_platform_admin),
]


CATALOGUE = (
    {
        "code": "custom_website",
        "name": "Custom Website",
        "description": "A custom website for the business with integrated ReceptionAI chatbot.",
        "pricing_type": "one_time",
        "price_inr": 15000,
        "billing_interval": None,
    },
    {
        "code": "whatsapp_automation",
        "name": "WhatsApp Automation",
        "description": "WhatsApp campaigns and automated customer follow-ups.",
        "pricing_type": "subscription",
        "price_inr": 499,
        "billing_interval": "monthly",
    },
    {
        "code": "email_automation",
        "name": "Email Automation",
        "description": "Automated email confirmations and follow-ups.",
        "pricing_type": "subscription",
        "price_inr": 299,
        "billing_interval": "monthly",
    },
    {
        "code": "advanced_analytics",
        "name": "Advanced Analytics",
        "description": "Deeper conversion, booking and communication analytics.",
        "pricing_type": "subscription",
        "price_inr": 799,
        "billing_interval": "monthly",
    },
)


class AddOnResponse(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    pricing_type: str
    price_inr: int
    billing_interval: str | None
    purchased: bool = False


class AddOnOrderCreate(BaseModel):
    add_on_code: str = Field(min_length=2, max_length=64)
    requirements: dict = Field(default_factory=dict)
    payment_reference: str | None = Field(default=None, max_length=255)


class AddOnOrderResponse(BaseModel):
    id: int
    add_on_code: str
    add_on_name: str
    status: str
    payment_status: str
    amount_inr: int
    requirements: dict | None
    admin_notes: str | None
    created_at: datetime
    completed_at: datetime | None


class AddOnOrderUpdate(BaseModel):
    status: Literal[
        "requirements_submitted",
        "payment_pending",
        "paid",
        "in_development",
        "review",
        "completed",
        "cancelled",
    ]
    payment_status: Literal["pending", "paid", "refunded"] | None = None
    payment_reference: str | None = Field(default=None, max_length=255)
    admin_notes: str | None = None


def _seed_add_ons(db: Session) -> None:
    for item in CATALOGUE:
        existing = db.scalar(select(AddOn).where(AddOn.code == item["code"]))
        if existing is None:
            db.add(AddOn(**item))
    db.commit()


def _owned_business(db: Session, user: User) -> Business:
    business = db.get(Business, user.business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    return business


def set_feature_entitlement(
    db: Session,
    business_id: int,
    feature_code: str,
    *,
    enabled: bool,
    source: str = "addon",
) -> FeatureEntitlement:
    entitlement = db.scalar(
        select(FeatureEntitlement).where(
            FeatureEntitlement.business_id == business_id,
            FeatureEntitlement.feature_code == feature_code,
        )
    )
    if entitlement is None:
        entitlement = FeatureEntitlement(
            business_id=business_id,
            feature_code=feature_code,
        )
        db.add(entitlement)
    entitlement.is_enabled = enabled
    entitlement.source = source
    return entitlement


@business_router.get("", response_model=list[AddOnResponse])
def list_add_ons(
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> list[AddOnResponse]:
    _seed_add_ons(db)
    business = _owned_business(db, user)
    purchased_ids = set(
        db.scalars(
            select(BusinessAddOn.add_on_id).where(
                BusinessAddOn.business_id == business.id,
                BusinessAddOn.status == "active",
            )
        ).all()
    )
    add_ons = db.scalars(
        select(AddOn).where(AddOn.is_active.is_(True)).order_by(AddOn.name)
    ).all()
    return [
        AddOnResponse(
            id=add_on.id,
            code=add_on.code,
            name=add_on.name,
            description=add_on.description,
            pricing_type=add_on.pricing_type,
            price_inr=add_on.price_inr,
            billing_interval=add_on.billing_interval,
            purchased=add_on.id in purchased_ids,
        )
        for add_on in add_ons
    ]


@business_router.post("/orders", response_model=AddOnOrderResponse, status_code=201)
def create_add_on_order(
    request: AddOnOrderCreate,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> AddOnOrderResponse:
    _seed_add_ons(db)
    business = _owned_business(db, user)
    add_on = db.scalar(select(AddOn).where(
        AddOn.code == request.add_on_code,
        AddOn.is_active.is_(True),
    ))
    if add_on is None:
        raise HTTPException(status_code=404, detail="Add-on not found.")

    existing = db.scalar(select(AddOnOrder).where(
        AddOnOrder.business_id == business.id,
        AddOnOrder.add_on_id == add_on.id,
        AddOnOrder.status.not_in(("completed", "cancelled")),
    ))
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="There is already an active order for this add-on.",
        )

    order = AddOnOrder(
        business_id=business.id,
        add_on_id=add_on.id,
        status="requirements_submitted",
        requirements=request.requirements,
        payment_status="paid" if request.payment_reference else "pending",
        payment_reference=request.payment_reference,
        amount_inr=add_on.price_inr,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return AddOnOrderResponse(
        id=order.id,
        add_on_code=add_on.code,
        add_on_name=add_on.name,
        status=order.status,
        payment_status=order.payment_status,
        amount_inr=order.amount_inr,
        requirements=order.requirements,
        admin_notes=order.admin_notes,
        created_at=order.created_at,
        completed_at=order.completed_at,
    )


@business_router.get("/orders", response_model=list[AddOnOrderResponse])
def list_add_on_orders(
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> list[AddOnOrderResponse]:
    business = _owned_business(db, user)
    rows = db.execute(
        select(AddOnOrder, AddOn)
        .join(AddOn, AddOn.id == AddOnOrder.add_on_id)
        .where(AddOnOrder.business_id == business.id)
        .order_by(AddOnOrder.created_at.desc())
    ).all()
    return [
        AddOnOrderResponse(
            id=order.id,
            add_on_code=add_on.code,
            add_on_name=add_on.name,
            status=order.status,
            payment_status=order.payment_status,
            amount_inr=order.amount_inr,
            requirements=order.requirements,
            admin_notes=order.admin_notes,
            created_at=order.created_at,
            completed_at=order.completed_at,
        )
        for order, add_on in rows
    ]


@platform_router.get("/orders")
def list_platform_add_on_orders(
    admin: CurrentPlatformAdmin,
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(AddOnOrder, AddOn, Business)
        .join(AddOn, AddOn.id == AddOnOrder.add_on_id)
        .join(Business, Business.id == AddOnOrder.business_id)
        .order_by(AddOnOrder.created_at.desc())
    ).all()
    return [
        {
            "id": order.id,
            "business_id": business.id,
            "business_name": business.name,
            "add_on_code": add_on.code,
            "add_on_name": add_on.name,
            "status": order.status,
            "payment_status": order.payment_status,
            "payment_reference": order.payment_reference,
            "amount_inr": order.amount_inr,
            "requirements": order.requirements,
            "admin_notes": order.admin_notes,
            "created_at": order.created_at,
            "completed_at": order.completed_at,
        }
        for order, add_on, business in rows
    ]


@platform_router.patch("/orders/{order_id}")
def update_platform_add_on_order(
    order_id: int,
    request: AddOnOrderUpdate,
    admin: CurrentPlatformAdmin,
    db: Session = Depends(get_db),
):
    order = db.get(AddOnOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Add-on order not found.")
    add_on = db.get(AddOn, order.add_on_id)

    order.status = request.status
    if request.payment_status is not None:
        order.payment_status = request.payment_status
    if request.payment_reference is not None:
        order.payment_reference = request.payment_reference
    if request.admin_notes is not None:
        order.admin_notes = request.admin_notes

    if request.status == "completed":
        order.completed_at = datetime.now(timezone.utc)
        business_add_on = db.scalar(
            select(BusinessAddOn).where(
                BusinessAddOn.business_id == order.business_id,
                BusinessAddOn.add_on_id == order.add_on_id,
            )
        )
        if business_add_on is None:
            business_add_on = BusinessAddOn(
                business_id=order.business_id,
                add_on_id=order.add_on_id,
            )
            db.add(business_add_on)
        business_add_on.status = "active"
        business_add_on.activated_at = datetime.now(timezone.utc)
        set_feature_entitlement(
            db,
            order.business_id,
            add_on.code,
            enabled=True,
        )
    elif request.status == "cancelled":
        business_add_on = db.scalar(
            select(BusinessAddOn).where(
                BusinessAddOn.business_id == order.business_id,
                BusinessAddOn.add_on_id == order.add_on_id,
            )
        )
        if business_add_on is not None:
            business_add_on.status = "cancelled"
        set_feature_entitlement(
            db,
            order.business_id,
            add_on.code,
            enabled=False,
        )

    db.commit()
    db.refresh(order)
    return {"id": order.id, "status": order.status, "payment_status": order.payment_status}


class WebsiteStatusUpdate(BaseModel):
    status: Literal[
        "requirements_submitted",
        "in_development",
        "review",
        "published",
        "cancelled",
    ]
    staging_url: str | None = Field(default=None, max_length=2048)
    published_url: str | None = Field(default=None, max_length=2048)
    chatbot_enabled: bool | None = None


class WebsitePageCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=255)
    content: dict | None = None
    is_published: bool = False


class DomainCreate(BaseModel):
    hostname: str = Field(min_length=3, max_length=255)


@website_router.get("")
def get_business_website(
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    website = db.scalar(
        select(Website)
        .where(Website.business_id == user.business_id)
        .order_by(Website.id.desc())
    )
    if website is None:
        return None
    pages = db.scalars(
        select(WebsitePage).where(WebsitePage.website_id == website.id)
    ).all()
    domains = db.scalars(
        select(Domain).where(Domain.website_id == website.id)
    ).all()
    return {
        "id": website.id,
        "status": website.status,
        "staging_url": website.staging_url,
        "published_url": website.published_url,
        "chatbot_enabled": website.chatbot_enabled,
        "pages": [
            {
                "id": page.id,
                "slug": page.slug,
                "title": page.title,
                "content": page.content,
                "is_published": page.is_published,
            }
            for page in pages
        ],
        "domains": [
            {
                "id": domain.id,
                "hostname": domain.hostname,
                "status": domain.status,
                "dns_verified_at": domain.dns_verified_at,
            }
            for domain in domains
        ],
    }


@platform_router.patch("/websites/{business_id}")
def update_business_website(
    business_id: int,
    request: WebsiteStatusUpdate,
    admin: CurrentPlatformAdmin,
    db: Session = Depends(get_db),
):
    business = db.get(Business, business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    website = db.scalar(
        select(Website)
        .where(Website.business_id == business_id)
        .order_by(Website.id.desc())
    )
    if website is None:
        website = Website(business_id=business_id)
        db.add(website)
        db.flush()
    website.status = request.status
    if request.staging_url is not None:
        website.staging_url = request.staging_url
    if request.published_url is not None:
        website.published_url = request.published_url
    if request.chatbot_enabled is not None:
        website.chatbot_enabled = request.chatbot_enabled
    db.commit()
    db.refresh(website)
    return {"id": website.id, "status": website.status}


@website_router.post("/pages", status_code=201)
def create_website_page(
    request: WebsitePageCreate,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    website = db.scalar(
        select(Website).where(Website.business_id == user.business_id)
    )
    if website is None:
        raise HTTPException(status_code=404, detail="Website project not found.")
    page = WebsitePage(website_id=website.id, **request.model_dump())
    db.add(page)
    db.commit()
    db.refresh(page)
    return {
        "id": page.id,
        "slug": page.slug,
        "title": page.title,
        "content": page.content,
        "is_published": page.is_published,
    }


@website_router.post("/domains", status_code=201)
def create_domain(
    request: DomainCreate,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    website = db.scalar(
        select(Website).where(Website.business_id == user.business_id)
    )
    if website is None:
        raise HTTPException(status_code=404, detail="Website project not found.")
    hostname = request.hostname.strip().lower().rstrip(".")
    if "." not in hostname:
        raise HTTPException(status_code=422, detail="A valid hostname is required.")
    domain = Domain(website_id=website.id, hostname=hostname)
    db.add(domain)
    db.commit()
    db.refresh(domain)
    return {
        "id": domain.id,
        "hostname": domain.hostname,
        "status": domain.status,
        "dns_verified_at": domain.dns_verified_at,
    }
