from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import math
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user
from app.database.connection import get_db
from app.database.models import (
    Business,
    Invoice,
    PaymentRefund,
    PaymentTransaction,
    User,
)
from app.services.subscription_service import (
    refresh_subscription_status,
    sync_core_entitlements,
)


router = APIRouter(prefix="/admin/subscription", tags=["subscription"])
CurrentUser = Annotated[User, Depends(get_current_user)]

PLAN_CATALOG = [
    {
        "id": "starter",
        "name": "Starter",
        "tagline": "For solo clinics and small practices getting started with AI.",
        "monthly_inr": 999,
        "yearly_inr": 9999,
        "features": [
            "Website AI Receptionist widget",
            "Appointment booking & calendar",
            "Customer CRM & inbox",
            "Email & dashboard reminders",
        ],
    },
    {
        "id": "professional",
        "name": "Professional",
        "tagline": "For growing teams needing WhatsApp AI and human handover.",
        "monthly_inr": 1499,
        "yearly_inr": 14999,
        "popular": True,
        "features": [
            "Everything in Starter",
            "WhatsApp Business AI integration",
            "AI-to-human handover & summaries",
            "Automated 24h & 2h reminders",
        ],
    },
    {
        "id": "business",
        "name": "Business",
        "tagline": "For multi-channel clinics with high volume and priority support.",
        "monthly_inr": 2999,
        "yearly_inr": 29999,
        "features": [
            "Everything in Professional",
            "Higher conversation & booking volume",
            "Custom escalation & AI tone rules",
            "Priority onboarding & support",
        ],
    },
]

PLAN_BY_ID = {plan["id"]: plan for plan in PLAN_CATALOG}


class PlanInfo(BaseModel):
    id: str
    name: str
    tagline: str
    monthly_inr: int
    yearly_inr: int
    popular: bool = False
    features: list[str]


class PaymentTransactionItem(BaseModel):
    id: int
    plan: str
    interval: str
    amount_inr: int
    currency: str
    gateway: str
    order_id: str
    payment_id: str | None
    status: str
    failure_reason: str | None
    created_at: datetime
    verified_at: datetime | None


class SubscriptionOverviewResponse(BaseModel):
    business_id: int
    business_name: str
    account_status: str
    subscription_plan: str | None
    subscription_interval: str | None
    subscription_status: str
    subscription_expires_at: datetime | None
    days_remaining: int | None
    grace_days_remaining: int | None
    is_expiring_soon: bool
    website_chat_enabled: bool
    whatsapp_enabled: bool
    pricing_note: str
    plans: list[PlanInfo]
    transactions: list[PaymentTransactionItem]


class CheckoutRequest(BaseModel):
    plan: Literal["starter", "professional", "business"]
    interval: Literal["monthly", "yearly"]


class CheckoutResponse(BaseModel):
    order_id: str
    plan: str
    interval: str
    amount_inr: int
    currency: str
    gateway: str
    key_id: str | None = None
    sandbox_payment_id: str | None = None
    sandbox_signature: str | None = None


class VerifyPaymentRequest(BaseModel):
    order_id: str = Field(min_length=4, max_length=128)
    payment_id: str | None = Field(default=None, max_length=128)
    signature: str | None = Field(default=None, max_length=256)
    simulate_failure: bool = False
    failure_reason: str | None = Field(default=None, max_length=255)


class VerifyPaymentResponse(BaseModel):
    status: Literal["paid", "failed"]
    message: str
    subscription: SubscriptionOverviewResponse


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _signing_secret(gateway: str) -> str:
    if gateway == "razorpay" and settings.RAZORPAY_KEY_SECRET:
        return settings.RAZORPAY_KEY_SECRET
    return settings.SECRET_KEY


def _compute_signature(order_id: str, payment_id: str, secret: str) -> str:
    payload = f"{order_id}|{payment_id}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def _build_overview(db: Session, business: Business) -> SubscriptionOverviewResponse:
    now = datetime.now(timezone.utc)
    refresh_subscription_status(db, business, now=now)
    expires_at = _as_utc(business.subscription_expires_at)

    days_remaining: int | None = None
    grace_days_remaining: int | None = None
    is_expiring_soon = False
    if expires_at is not None:
        delta = expires_at - now
        days_remaining = max(0, math.ceil(delta.total_seconds() / 86400))
        is_expiring_soon = 0 <= delta.total_seconds() <= 7 * 86400
        if business.subscription_status == "past_due":
            grace_ends_at = expires_at + timedelta(
                days=settings.SUBSCRIPTION_GRACE_DAYS
            )
            grace_days_remaining = max(
                0,
                math.ceil((grace_ends_at - now).total_seconds() / 86400),
            )

    transactions = db.scalars(
        select(PaymentTransaction)
        .where(PaymentTransaction.business_id == business.id)
        .order_by(PaymentTransaction.created_at.desc(), PaymentTransaction.id.desc())
        .limit(20)
    ).all()

    return SubscriptionOverviewResponse(
        business_id=business.id,
        business_name=business.name,
        account_status=business.account_status,
        subscription_plan=business.subscription_plan,
        subscription_interval=business.subscription_interval,
        subscription_status=business.subscription_status,
        subscription_expires_at=business.subscription_expires_at,
        days_remaining=days_remaining,
        grace_days_remaining=grace_days_remaining,
        is_expiring_soon=is_expiring_soon,
        website_chat_enabled=business.website_chat_enabled,
        whatsapp_enabled=business.whatsapp_enabled,
        pricing_note="Proposed launch prices (INR) — subject to final pricing.",
        plans=[PlanInfo(**plan) for plan in PLAN_CATALOG],
        transactions=[
            PaymentTransactionItem(
                id=tx.id,
                plan=tx.plan,
                interval=tx.interval,
                amount_inr=tx.amount_inr,
                currency=tx.currency,
                gateway=tx.gateway,
                order_id=tx.order_id,
                payment_id=tx.payment_id,
                status=tx.status,
                failure_reason=tx.failure_reason,
                created_at=tx.created_at,
                verified_at=tx.verified_at,
            )
            for tx in transactions
        ],
    )


def _owned_business(db: Session, user: User) -> Business:
    business = db.get(Business, user.business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    return business


@router.get("", response_model=SubscriptionOverviewResponse)
def get_subscription_overview(
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> SubscriptionOverviewResponse:
    business = _owned_business(db, user)
    return _build_overview(db, business)


@router.post("/checkout", response_model=CheckoutResponse)
def create_checkout_order(
    request: CheckoutRequest,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> CheckoutResponse:
    business = _owned_business(db, user)
    plan = PLAN_BY_ID[request.plan]
    amount_inr = plan["monthly_inr"] if request.interval == "monthly" else plan["yearly_inr"]

    is_production = settings.ENVIRONMENT.lower() in {"production", "prod"}
    has_any_razorpay_key = bool(
        settings.RAZORPAY_KEY_ID or settings.RAZORPAY_KEY_SECRET
    )
    has_razorpay_keys = bool(
        settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET
    )
    if is_production and not has_razorpay_keys:
        raise HTTPException(
            status_code=503,
            detail="Subscription checkout is unavailable until Razorpay is configured.",
        )
    if has_any_razorpay_key and not has_razorpay_keys:
        raise HTTPException(
            status_code=503,
            detail="Both Razorpay credentials must be configured.",
        )

    gateway = "razorpay" if has_razorpay_keys else "sandbox"
    order_id = f"order_{secrets.token_hex(10)}"
    key_id: str | None = None

    if gateway == "razorpay":
        try:
            response = httpx.post(
                "https://api.razorpay.com/v1/orders",
                auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                json={
                    "amount": amount_inr * 100,
                    "currency": "INR",
                    "receipt": f"biz_{business.id}_{secrets.token_hex(4)}",
                    "notes": {
                        "business_id": str(business.id),
                        "plan": request.plan,
                        "interval": request.interval,
                    },
                },
                timeout=10.0,
            )
            response.raise_for_status()
            order_id = response.json()["id"]
            gateway = "razorpay"
            key_id = settings.RAZORPAY_KEY_ID
        except Exception as error:
            raise HTTPException(
                status_code=502,
                detail="Payment gateway unavailable. Please try again.",
            ) from error

    tx = PaymentTransaction(
        business_id=business.id,
        plan=request.plan,
        interval=request.interval,
        amount_inr=amount_inr,
        currency="INR",
        gateway=gateway,
        order_id=order_id,
        status="pending",
    )
    db.add(tx)
    db.commit()

    sandbox_payment_id = None
    sandbox_signature = None
    if gateway == "sandbox":
        sandbox_payment_id = f"pay_{secrets.token_hex(10)}"
        sandbox_signature = _compute_signature(
            order_id,
            sandbox_payment_id,
            _signing_secret("sandbox"),
        )

    return CheckoutResponse(
        order_id=order_id,
        plan=request.plan,
        interval=request.interval,
        amount_inr=amount_inr,
        currency="INR",
        gateway=gateway,
        key_id=key_id,
        sandbox_payment_id=sandbox_payment_id,
        sandbox_signature=sandbox_signature,
    )


@router.post("/webhook")
async def razorpay_subscription_webhook(
    request: Request,
    x_razorpay_signature: Annotated[
        str | None,
        Header(alias="X-Razorpay-Signature"),
    ] = None,
    db: Session = Depends(get_db),
) -> dict:
    if not settings.RAZORPAY_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="Razorpay webhook secret is not configured.")
    raw_body = await request.body()
    if len(raw_body) > 1_000_000:
        raise HTTPException(status_code=413, detail="Webhook payload is too large.")
    expected = hmac.new(
        settings.RAZORPAY_WEBHOOK_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    if x_razorpay_signature is None or not hmac.compare_digest(
        expected,
        x_razorpay_signature,
    ):
        raise HTTPException(status_code=400, detail="Invalid Razorpay webhook signature.")
    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as error:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.") from error

    event = payload.get("event")
    entity = (
        payload.get("payload", {})
        .get("payment", {})
        .get("entity", {})
    )
    if event in {"payment.captured", "order.paid"}:
        order_id = (
            entity.get("order_id")
            or payload.get("payload", {}).get("order", {}).get("entity", {}).get("id")
        )
        payment_id = entity.get("id")
        if not order_id:
            return {"received": True}
        tx = db.scalar(
            select(PaymentTransaction).where(PaymentTransaction.order_id == order_id)
        )
        if tx is None:
            return {"received": True}
        if tx.status != "paid":
            now = datetime.now(timezone.utc)
            tx.status = "paid"
            tx.payment_id = payment_id
            tx.verified_at = now
            business = db.get(Business, tx.business_id)
            if business is not None:
                current_expiry = _as_utc(business.subscription_expires_at)
                grace_ends_at = (
                    current_expiry + timedelta(days=settings.SUBSCRIPTION_GRACE_DAYS)
                    if current_expiry is not None
                    else None
                )
                base_time = (
                    current_expiry
                    if current_expiry is not None
                    and (
                        current_expiry > now
                        or (grace_ends_at and now <= grace_ends_at)
                    )
                    else now
                )
                duration_days = 30 if tx.interval == "monthly" else 365
                business.subscription_plan = tx.plan
                business.subscription_interval = tx.interval
                business.subscription_status = "active"
                business.subscription_expires_at = base_time + timedelta(
                    days=duration_days
                )
                sync_core_entitlements(db, business)
                db.flush()
                existing_invoice = db.scalar(
                    select(Invoice).where(
                        Invoice.payment_transaction_id == tx.id
                    )
                )
                if existing_invoice is None:
                    db.add(
                        Invoice(
                            business_id=business.id,
                            payment_transaction_id=tx.id,
                            invoice_number=f"INV-{tx.id:08d}",
                            amount_inr=tx.amount_inr,
                            currency=tx.currency,
                        )
                    )
        db.commit()

    if event == "refund.processed":
        refund_entity = (
            payload.get("payload", {})
            .get("refund", {})
            .get("entity", {})
        )
        payment_id = refund_entity.get("payment_id")
        refund_id = refund_entity.get("id")
        if payment_id and refund_id:
            tx = db.scalar(
                select(PaymentTransaction).where(
                    PaymentTransaction.payment_id == payment_id
                )
            )
            if tx is not None:
                existing = db.scalar(
                    select(PaymentRefund).where(PaymentRefund.refund_id == refund_id)
                )
                if existing is None:
                    db.add(
                        PaymentRefund(
                            payment_transaction_id=tx.id,
                            refund_id=refund_id,
                            amount_inr=int(refund_entity.get("amount", 0)) // 100,
                            status="processed",
                        )
                    )
                    tx.status = "refunded"
                    db.commit()
    return {"received": True}


@router.post("/verify", response_model=VerifyPaymentResponse)
def verify_checkout_payment(
    request: VerifyPaymentRequest,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> VerifyPaymentResponse:
    business = _owned_business(db, user)
    tx = db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.order_id == request.order_id,
            PaymentTransaction.business_id == business.id,
        )
    )
    if tx is None:
        raise HTTPException(status_code=404, detail="Payment order not found.")
    if (
        tx.gateway == "sandbox"
        and settings.ENVIRONMENT.lower() in {"production", "prod"}
    ):
        raise HTTPException(
            status_code=403,
            detail="Sandbox payment verification is disabled in production.",
        )
    if tx.status == "paid":
        return VerifyPaymentResponse(
            status="paid",
            message="Payment already verified and subscription active.",
            subscription=_build_overview(db, business),
        )

    if request.simulate_failure:
        tx.status = "failed"
        tx.failure_reason = request.failure_reason or "Payment was declined or cancelled."
        db.commit()
        return VerifyPaymentResponse(
            status="failed",
            message=tx.failure_reason,
            subscription=_build_overview(db, business),
        )

    if not request.payment_id or not request.signature:
        raise HTTPException(
            status_code=422,
            detail="Payment ID and signature are required to verify payment.",
        )

    expected_signature = _compute_signature(
        tx.order_id,
        request.payment_id,
        _signing_secret(tx.gateway),
    )
    if not hmac.compare_digest(expected_signature, request.signature):
        tx.status = "failed"
        tx.payment_id = request.payment_id
        tx.failure_reason = "Invalid payment signature."
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid payment signature.")

    now = datetime.now(timezone.utc)
    tx.status = "paid"
    tx.payment_id = request.payment_id
    tx.signature = request.signature
    tx.failure_reason = None
    tx.verified_at = now

    current_expiry = _as_utc(business.subscription_expires_at)
    grace_ends_at = (
        current_expiry + timedelta(days=settings.SUBSCRIPTION_GRACE_DAYS)
        if current_expiry is not None
        else None
    )
    base_time = (
        current_expiry
        if current_expiry is not None
        and (current_expiry > now or (grace_ends_at and now <= grace_ends_at))
        else now
    )
    duration_days = 30 if tx.interval == "monthly" else 365

    business.subscription_plan = tx.plan
    business.subscription_interval = tx.interval
    business.subscription_status = "active"
    business.subscription_expires_at = base_time + timedelta(days=duration_days)
    db.commit()
    db.refresh(business)
    sync_core_entitlements(db, business)
    return VerifyPaymentResponse(
        status="paid",
        message="Payment verified! Subscription created, business activated, and AI features enabled.",
        subscription=_build_overview(db, business),
    )


@router.post("/webhook/razorpay")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: Annotated[str | None, Header()] = None,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if not settings.RAZORPAY_KEY_SECRET:
        raise HTTPException(status_code=503, detail="Razorpay webhook is not configured.")
    if not x_razorpay_signature:
        raise HTTPException(status_code=400, detail="Missing X-Razorpay-Signature header.")

    raw_body = await request.body()
    expected = hmac.new(
        settings.RAZORPAY_KEY_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, x_razorpay_signature):
        raise HTTPException(status_code=400, detail="Invalid Razorpay webhook signature.")

    payload = json.loads(raw_body.decode("utf-8"))
    event_name = payload.get("event", "")
    payment_entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
    order_id = payment_entity.get("order_id")
    payment_id = payment_entity.get("id")
    if not order_id:
        return {"status": "ignored"}

    tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == order_id))
    if tx is None:
        return {"status": "ignored"}

    if event_name in {"payment.captured", "order.paid"} and tx.status != "paid" and payment_id:
        business = db.get(Business, tx.business_id)
        if business is not None:
            now = datetime.now(timezone.utc)
            tx.status = "paid"
            tx.payment_id = payment_id
            tx.signature = x_razorpay_signature
            tx.failure_reason = None
            tx.verified_at = now
            current_expiry = _as_utc(business.subscription_expires_at)
            grace_ends_at = (
                current_expiry + timedelta(days=settings.SUBSCRIPTION_GRACE_DAYS)
                if current_expiry is not None
                else None
            )
            base_time = (
                current_expiry
                if current_expiry is not None
                and (current_expiry > now or (grace_ends_at and now <= grace_ends_at))
                else now
            )
            duration_days = 30 if tx.interval == "monthly" else 365
            business.subscription_plan = tx.plan
            business.subscription_interval = tx.interval
            business.subscription_status = "active"
            business.subscription_expires_at = base_time + timedelta(days=duration_days)
            db.commit()
            db.refresh(business)
            sync_core_entitlements(db, business)
    elif event_name == "payment.failed" and tx.status == "pending":
        tx.status = "failed"
        tx.payment_id = payment_id
        tx.failure_reason = payment_entity.get("error_description") or "Payment failed."
        db.commit()

    return {"status": "ok"}
