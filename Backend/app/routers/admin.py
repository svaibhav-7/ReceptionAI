from datetime import date, datetime, time, timedelta, timezone
import logging
import os
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user
from app.database.connection import get_db
from app.database.models import (
    Appointment,
    AppointmentEvent,
    AppointmentReminder,
    Business,
    BusinessClosure,
    BusinessFAQ,
    Conversation,
    Customer,
    CustomerContact,
    Message,
    Service,
    Staff,
    User,
)
from app.schemas.admin import (
    AdminAppointmentCreate,
    AppointmentListItem,
    AppointmentStatusUpdate,
    BusinessClosureRequest,
    BusinessClosureResponse,
    BusinessSettingsResponse,
    BusinessSettingsUpdate,
    ConversationListItem,
    ConversationMessageItem,
    ConversationStatusUpdate,
    ConversationSummaryResponse,
    CustomerDetailResponse,
    CustomerListItem,
    DashboardOverview,
    FAQCreateRequest,
    FAQResponse,
    FAQUpdateRequest,
    OwnerMessageRequest,
    ServiceCreateRequest,
    ServiceResponse,
    ServiceUpdateRequest,
)
from app.services.booking_engine import (
    BookingConfigurationError,
    ServiceNotFoundError,
    SlotUnavailableError,
    _local_date_for_start,
    _normalize_requested_slot,
    _set_reminders,
    book_appointment,
    get_available_slots,
)
from app.services.whatsapp_service import (
    process_whatsapp_delivery,
    queue_whatsapp_message,
)


router = APIRouter(prefix="/admin", tags=["admin"])
logger = logging.getLogger(__name__)
CurrentUser = Annotated[User, Depends(get_current_user)]


def _business_for_owner(db: Session, user: User) -> Business:
    business = db.get(Business, user.business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    return business


def _business_day_bounds(business: Business, day: date) -> tuple[datetime, datetime]:
    try:
        zone = ZoneInfo(business.timezone)
    except ZoneInfoNotFoundError as error:
        raise HTTPException(
            status_code=409,
            detail="The business timezone is not configured correctly.",
        ) from error
    start = datetime.combine(day, time.min).replace(tzinfo=zone)
    end = datetime.combine(day + timedelta(days=1), time.min).replace(tzinfo=zone)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def _appointment_item(
    appointment: Appointment,
    customer: Customer,
    service: Service,
) -> AppointmentListItem:
    return AppointmentListItem(
        id=appointment.id,
        service_id=service.id,
        customer_name=customer.full_name,
        customer_phone=customer.phone,
        service_name=service.name,
        start_time=appointment.start_time,
        end_time=appointment.end_time,
        status=appointment.status,
    )


def _appointments_query(business_id: int):
    return (
        select(Appointment, Customer, Service)
        .join(Customer, Customer.id == Appointment.customer_id)
        .join(Service, Service.id == Appointment.service_id)
        .where(Appointment.business_id == business_id)
    )


@router.get("/overview", response_model=DashboardOverview)
def get_overview(
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> DashboardOverview:
    business = _business_for_owner(db, user)
    now = datetime.now(timezone.utc)
    try:
        business_timezone = ZoneInfo(business.timezone)
    except ZoneInfoNotFoundError as error:
        raise HTTPException(
            status_code=409,
            detail="The business timezone is not configured correctly.",
        ) from error
    start_of_day, start_of_next_day = _business_day_bounds(
        business,
        now.astimezone(business_timezone).date(),
    )
    appointments_today = db.scalar(
        select(func.count(Appointment.id)).where(
            Appointment.business_id == business.id,
            Appointment.status == "confirmed",
            Appointment.start_time >= start_of_day,
            Appointment.start_time < start_of_next_day,
        )
    ) or 0
    upcoming_count = db.scalar(
        select(func.count(Appointment.id)).where(
            Appointment.business_id == business.id,
            Appointment.status == "confirmed",
            Appointment.start_time >= now,
        )
    ) or 0
    customer_count = db.scalar(
        select(func.count(Customer.id)).where(Customer.business_id == business.id)
    ) or 0
    open_conversations = db.scalar(
        select(func.count(Conversation.id)).where(
            Conversation.business_id == business.id,
            Conversation.status == "open",
        )
    ) or 0
    human_takeovers = db.scalar(
        select(func.count(Conversation.id)).where(
            Conversation.business_id == business.id,
            Conversation.status == "human",
        )
    ) or 0
    next_appointments = db.execute(
        _appointments_query(business.id)
        .where(
            Appointment.status == "confirmed",
            Appointment.start_time >= now,
        )
        .order_by(Appointment.start_time)
        .limit(5)
    ).all()
    return DashboardOverview(
        appointments_today=appointments_today,
        upcoming_appointments=upcoming_count,
        customers_total=customer_count,
        open_conversations=open_conversations,
        human_takeovers=human_takeovers,
        next_appointments=[
            _appointment_item(appointment, customer, service)
            for appointment, customer, service in next_appointments
        ],
    )


@router.get("/appointments", response_model=list[AppointmentListItem])
def get_admin_appointments(
    user: CurrentUser,
    db: Session = Depends(get_db),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    appointment_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[AppointmentListItem]:
    business = _business_for_owner(db, user)
    statement = _appointments_query(business.id)
    if start_date is not None:
        start, _ = _business_day_bounds(business, start_date)
        statement = statement.where(Appointment.start_time >= start)
    if end_date is not None:
        _, end = _business_day_bounds(business, end_date)
        statement = statement.where(Appointment.start_time < end)
    if start_date is not None and end_date is not None and end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date must not precede start_date.")
    if appointment_status is not None:
        if appointment_status not in {"pending", "confirmed", "completed", "no_show", "cancelled", "rescheduled"}:
            raise HTTPException(status_code=422, detail="Unsupported appointment status.")
        statement = statement.where(Appointment.status == appointment_status)

    rows = db.execute(
        statement.order_by(Appointment.start_time.desc()).limit(limit).offset(offset)
    ).all()
    return [
        _appointment_item(appointment, customer, service)
        for appointment, customer, service in rows
    ]


@router.get("/appointments/availability")
def get_admin_appointment_availability(
    user: CurrentUser,
    service_id: int = Query(ge=1),
    requested_date: date = Query(),
    exclude_appointment_id: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> dict:
    business = _business_for_owner(db, user)
    service = db.scalar(
        select(Service).where(
            Service.id == service_id,
            Service.business_id == business.id,
        )
    )
    if service is None:
        raise HTTPException(status_code=404, detail="Service not found.")
    try:
        availability = get_available_slots(
            db,
            business,
            service_id,
            requested_date,
            service=service,
            exclude_appointment_id=exclude_appointment_id,
        )
    except BookingConfigurationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {
        "configured": availability.configured,
        "closed": availability.closed,
        "timezone": availability.timezone,
        "slots": [slot.isoformat() for slot in availability.slots],
    }


@router.post(
    "/appointments",
    response_model=AppointmentListItem,
    status_code=status.HTTP_201_CREATED,
)
def create_admin_appointment(
    request: AdminAppointmentCreate,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> AppointmentListItem:
    business_id = user.business_id
    db.commit()
    try:
        appointment, _ = book_appointment(
            db,
            business_id=business_id,
            service_id=request.service_id,
            customer_name=request.customer_name.strip(),
            customer_phone=request.customer_phone.strip(),
            customer_email=str(request.customer_email) if request.customer_email else None,
            start_time=request.start_time,
            staff_id=request.staff_id,
        )
    except ServiceNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except BookingConfigurationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except SlotUnavailableError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    row = db.execute(
        _appointments_query(user.business_id).where(Appointment.id == appointment.id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    appt, customer, service = row
    return _appointment_item(appt, customer, service)


@router.patch("/appointments/{appointment_id}", response_model=AppointmentListItem)
def cancel_admin_appointment(
    appointment_id: Annotated[int, Path(ge=1)],
    request: AppointmentStatusUpdate,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> AppointmentListItem:
    if request.status is None and request.start_time is None:
        raise HTTPException(status_code=422, detail="Provide a new status or start_time.")

    row = db.execute(
        _appointments_query(user.business_id)
        .where(Appointment.id == appointment_id)
        .with_for_update()
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    appointment, customer, service = row

    if request.start_time is not None:
        if appointment.status in {"cancelled", "completed", "no_show"}:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot reschedule a {appointment.status} appointment.",
            )
        business = _business_for_owner(db, user)
        try:
            local_date = _local_date_for_start(business, request.start_time)
            availability = get_available_slots(
                db,
                business,
                service.id,
                local_date,
                service=service,
                staff_id=appointment.staff_id,
                exclude_appointment_id=appointment.id,
            )
            normalized_start = _normalize_requested_slot(request.start_time, availability)
        except BookingConfigurationError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except SlotUnavailableError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

        appointment.start_time = normalized_start
        appointment.end_time = normalized_start + timedelta(minutes=service.duration_minutes)
        _set_reminders(db, appointment)
        db.add(AppointmentEvent(
            appointment_id=appointment.id,
            from_status=appointment.status,
            to_status="rescheduled",
            actor="business_owner",
        ))

    if request.status is not None and request.status != appointment.status:
        allowed = {
            ("pending", "confirmed"),
            ("pending", "cancelled"),
            ("confirmed", "completed"),
            ("confirmed", "no_show"),
            ("confirmed", "cancelled"),
            ("confirmed", "pending"),
        }
        if (appointment.status, request.status) not in allowed:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot change appointment from {appointment.status} to {request.status}.",
            )
        previous_status = appointment.status
        appointment.status = request.status
        db.add(AppointmentEvent(
            appointment_id=appointment.id,
            from_status=previous_status,
            to_status=request.status,
            actor="business_owner",
        ))
        if request.status in {"cancelled", "completed", "no_show"}:
            reminders = db.scalars(
                select(AppointmentReminder).where(
                    AppointmentReminder.appointment_id == appointment.id,
                    AppointmentReminder.status == "pending",
                )
            ).all()
            for reminder in reminders:
                reminder.status = "cancelled"

    db.commit()
    db.refresh(appointment)
    return _appointment_item(appointment, customer, service)


@router.get("/customers", response_model=list[CustomerListItem])
def get_customers(
    user: CurrentUser,
    db: Session = Depends(get_db),
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[CustomerListItem]:
    business_id = user.business_id
    appointment_stats = (
        select(
            Appointment.customer_id.label("customer_id"),
            func.count(Appointment.id).label("appointment_count"),
            func.max(Appointment.start_time).label("last_appointment"),
        )
        .where(Appointment.business_id == business_id)
        .group_by(Appointment.customer_id)
        .subquery()
    )
    statement = (
        select(
            Customer,
            func.coalesce(appointment_stats.c.appointment_count, 0),
            appointment_stats.c.last_appointment,
        )
        .outerjoin(appointment_stats, appointment_stats.c.customer_id == Customer.id)
        .where(Customer.business_id == business_id)
    )
    if search:
        pattern = f"%{search.strip()}%"
        statement = statement.where(
            Customer.full_name.ilike(pattern)
            | Customer.email.ilike(pattern)
            | Customer.phone.ilike(pattern)
        )
    rows = db.execute(
        statement.order_by(Customer.full_name).limit(limit).offset(offset)
    ).all()
    return [
        CustomerListItem(
            id=customer.id,
            full_name=customer.full_name,
            email=customer.email,
            phone=customer.phone,
            appointment_count=count,
            last_appointment=last_appointment,
        )
        for customer, count, last_appointment in rows
    ]


@router.get("/customers/duplicates")
def get_duplicate_customers(
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> list[dict]:
    customers = db.scalars(
        select(Customer)
        .where(Customer.business_id == user.business_id)
        .order_by(Customer.full_name)
    ).all()
    groups: dict[str, list[Customer]] = {}
    for customer in customers:
        identities = [
            ("email", (customer.email or "").strip().casefold()),
            ("phone", "".join(c for c in (customer.phone or "") if c.isdigit())),
        ]
        for channel, value in identities:
            if value:
                key = f"{channel}:{value}"
                groups.setdefault(key, []).append(customer)
    return [
        {
            "identity": identity,
            "customer_ids": sorted({customer.id for customer in group}),
        }
        for identity, group in groups.items()
        if len({customer.id for customer in group}) > 1
    ]


@router.get("/customers/{customer_id}", response_model=CustomerDetailResponse)
def get_customer(
    customer_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> CustomerDetailResponse:
    customer = db.scalar(
        select(Customer).where(
            Customer.id == customer_id,
            Customer.business_id == user.business_id,
        )
    )
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found.")
    rows = db.execute(
        _appointments_query(user.business_id)
        .where(Appointment.customer_id == customer.id)
        .order_by(Appointment.start_time.desc())
    ).all()
    return CustomerDetailResponse(
        id=customer.id,
        full_name=customer.full_name,
        email=customer.email,
        phone=customer.phone,
        appointment_count=len(rows),
        last_appointment=rows[0][0].start_time if rows else None,
        appointments=[
            _appointment_item(appointment, row_customer, service)
            for appointment, row_customer, service in rows
        ],
    )


@router.post("/customers/{keep_customer_id}/merge/{remove_customer_id}")
def merge_customers(
    keep_customer_id: Annotated[int, Path(ge=1)],
    remove_customer_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    if keep_customer_id == remove_customer_id:
        raise HTTPException(status_code=422, detail="Choose two different customers.")
    keep = db.scalar(
        select(Customer).where(
            Customer.id == keep_customer_id,
            Customer.business_id == user.business_id,
        )
    )
    remove = db.scalar(
        select(Customer).where(
            Customer.id == remove_customer_id,
            Customer.business_id == user.business_id,
        )
    )
    if keep is None or remove is None:
        raise HTTPException(status_code=404, detail="Customer not found.")

    db.execute(
        Appointment.__table__.update()
        .where(Appointment.customer_id == remove.id)
        .values(customer_id=keep.id)
    )
    db.execute(
        Conversation.__table__.update()
        .where(Conversation.customer_id == remove.id)
        .values(customer_id=keep.id)
    )
    db.execute(
        CustomerContact.__table__.update()
        .where(CustomerContact.customer_id == remove.id)
        .values(customer_id=keep.id)
    )
    db.delete(remove)
    db.commit()
    return {"kept_customer_id": keep.id, "merged_customer_id": remove_customer_id}


def _unread_count_for_conversation(db: Session, conversation: Conversation) -> int:
    last_read_id = conversation.last_read_message_id or 0
    return (
        db.scalar(
            select(func.count(Message.id)).where(
                Message.conversation_id == conversation.id,
                Message.sender == "customer",
                Message.id > last_read_id,
            )
        )
        or 0
    )


def _conversation_to_list_item(
    conversation: Conversation,
    customer: Customer,
    latest_message: Message | None,
    unread_count: int,
) -> ConversationListItem:
    return ConversationListItem(
        id=conversation.id,
        customer_id=customer.id,
        customer_name=customer.full_name,
        customer_email=customer.email,
        customer_phone=customer.phone,
        channel=conversation.channel,
        status=conversation.status,
        is_archived=conversation.is_archived,
        archived_at=conversation.archived_at,
        deleted_at=conversation.deleted_at,
        retention_until=conversation.retention_until,
        summary=conversation.summary,
        summary_updated_at=conversation.summary_updated_at,
        unread_count=unread_count,
        created_at=conversation.created_at,
        last_message_at=latest_message.created_at if latest_message else conversation.created_at,
        latest_message=latest_message.content if latest_message else None,
    )


def _nvidia_conversation_summary(prompt: str, business_id: int) -> str | None:
    if not settings.NVIDIA_API_KEY:
        return None
    try:
        import httpx

        response = httpx.post(
            f"{settings.NVIDIA_BASE_URL.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.NVIDIA_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.NVIDIA_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2,
                "max_tokens": 256,
            },
            timeout=20.0,
        )
        response.raise_for_status()
        summary = (
            response.json()["choices"][0]["message"].get("content") or ""
        ).strip()
        return summary[:2000] or None
    except Exception:
        logger.exception(
            "NVIDIA conversation summary failed for business_id=%s",
            business_id,
        )
        return None


def _build_conversation_summary(
    customer: Customer,
    conversation: Conversation,
    messages: list[Message],
) -> str:
    if not messages:
        return f"No messages yet with {customer.full_name} via {conversation.channel}."

    transcript_lines = [
        f"{'Customer' if msg.sender == 'customer' else ('Owner' if msg.sender == 'owner' else 'AI')}: {msg.content.strip()}"
        for msg in messages[-20:]
        if msg.content.strip()
    ]
    summary_prompt = (
        "Summarize this customer support conversation in 2-3 concise sentences "
        "for a business owner CRM inbox. Include the customer's main request, "
        "any booking/appointment details, and whether follow-up is needed.\n\n"
        + "\n".join(transcript_lines)
    )
    if transcript_lines and settings.AI_MODE == "nvidia":
        summary = _nvidia_conversation_summary(summary_prompt, conversation.business_id)
        if summary:
            return summary

    if (
        settings.AI_MODE == "gemini"
        and settings.GEMINI_API_KEY
        and transcript_lines
    ):
        try:
            from google import genai

            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            result = client.models.generate_content(
                model=settings.GEMINI_MODEL,
                contents=summary_prompt,
            )
            text = (result.text or "").strip()
            if text:
                return text[:2000]
        except Exception:
            logger.exception(
                "Gemini conversation summary failed for business_id=%s",
                conversation.business_id,
            )
            if settings.AI_MODE == "gemini":
                summary = _nvidia_conversation_summary(
                    summary_prompt,
                    conversation.business_id,
                )
                if summary:
                    return summary

    customer_msgs = [m.content.strip() for m in messages if m.sender == "customer" and m.content.strip()]
    last_msg = messages[-1].content.strip()
    first_request = customer_msgs[0] if customer_msgs else last_msg
    if len(first_request) > 160:
        first_request = first_request[:157] + "..."
    if len(last_msg) > 140:
        last_msg = last_msg[:137] + "..."
    status_label = {
        "open": "handled by AI",
        "human": "awaiting human follow-up",
        "resolved": "marked resolved",
        "closed": "closed",
    }.get(conversation.status, conversation.status)
    return (
        f"{customer.full_name} ({conversation.channel}) — {len(messages)} message(s), "
        f"currently {status_label}. Initial inquiry: \"{first_request}\" Latest: \"{last_msg}\""
    )[:2000]


@router.get("/conversations", response_model=list[ConversationListItem])
def get_conversations(
    user: CurrentUser,
    db: Session = Depends(get_db),
    channel: Literal["all", "web", "whatsapp", "email"] = Query(default="all"),
    status_filter: Literal["all", "open", "human", "resolved", "closed", "unread"] = Query(
        default="all", alias="status"
    ),
    archived: bool = Query(default=False),
    include_deleted: bool = Query(default=False),
    search: str = Query(default="", max_length=120),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[ConversationListItem]:
    latest_messages = (
        select(
            Message.conversation_id.label("conversation_id"),
            func.max(Message.id).label("message_id"),
        )
        .group_by(Message.conversation_id)
        .subquery()
    )
    unread_counts = (
        select(
            Message.conversation_id.label("conversation_id"),
            func.sum(
                case(
                    (
                        (Message.sender == "customer")
                        & (Message.id > func.coalesce(Conversation.last_read_message_id, 0)),
                        1,
                    ),
                    else_=0,
                )
            ).label("unread_count"),
        )
        .join(Conversation, Conversation.id == Message.conversation_id)
        .group_by(Message.conversation_id)
        .subquery()
    )
    query = (
        select(
            Conversation,
            Customer,
            Message,
            func.coalesce(unread_counts.c.unread_count, 0).label("unread_count"),
        )
        .join(Customer, Customer.id == Conversation.customer_id)
        .outerjoin(
            latest_messages,
            latest_messages.c.conversation_id == Conversation.id,
        )
        .outerjoin(Message, Message.id == latest_messages.c.message_id)
        .outerjoin(unread_counts, unread_counts.c.conversation_id == Conversation.id)
        .where(Conversation.business_id == user.business_id)
    )
    if include_deleted:
        query = query.where(Conversation.deleted_at.is_not(None))
    else:
        query = query.where(
            Conversation.deleted_at.is_(None),
            Conversation.is_archived.is_(archived),
        )
    if channel != "all":
        query = query.where(Conversation.channel == channel)
    if status_filter == "unread":
        query = query.where(func.coalesce(unread_counts.c.unread_count, 0) > 0)
    elif status_filter != "all":
        query = query.where(Conversation.status == status_filter)
    term = search.strip()
    if term:
        pattern = f"%{term}%"
        query = query.where(
            or_(
                Customer.full_name.ilike(pattern),
                Customer.phone.ilike(pattern),
                Customer.email.ilike(pattern),
                Conversation.external_contact_id.ilike(pattern),
            )
        )

    rows = db.execute(
        query.order_by(
            func.coalesce(Message.created_at, Conversation.created_at).desc(),
            Conversation.id.desc(),
        ).limit(limit)
    ).all()
    return [
        _conversation_to_list_item(
            conversation,
            customer,
            message,
            int(unread_count or 0),
        )
        for conversation, customer, message, unread_count in rows
    ]


def _owned_conversation(
    db: Session,
    business_id: int,
    conversation_id: int,
) -> Conversation:
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.business_id == business_id,
        )
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conversation


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[ConversationMessageItem],
)
def get_conversation_messages(
    conversation_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: Session = Depends(get_db),
    mark_read: bool = Query(default=True),
) -> list[ConversationMessageItem]:
    conversation = _owned_conversation(db, user.business_id, conversation_id)
    messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.id)
    ).all()
    if mark_read and messages:
        max_id = messages[-1].id
        if conversation.last_read_message_id is None or max_id > conversation.last_read_message_id:
            conversation.last_read_message_id = max_id
            db.commit()
    return [
        ConversationMessageItem(
            id=message.id,
            sender=message.sender,
            content=message.content,
            created_at=message.created_at,
        )
        for message in messages
    ]


@router.post(
    "/conversations/{conversation_id}/read",
    response_model=ConversationListItem,
)
def mark_conversation_read(
    conversation_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> ConversationListItem:
    conversation = _owned_conversation(db, user.business_id, conversation_id)
    latest_message = db.scalar(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.id.desc())
        .limit(1)
    )
    if latest_message is not None:
        conversation.last_read_message_id = latest_message.id
        db.commit()
    customer = db.get(Customer, conversation.customer_id)
    return _conversation_to_list_item(conversation, customer, latest_message, 0)


@router.patch(
    "/conversations/{conversation_id}",
    response_model=ConversationListItem,
)
def update_conversation_status(
    conversation_id: Annotated[int, Path(ge=1)],
    request: ConversationStatusUpdate,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> ConversationListItem:
    conversation = _owned_conversation(db, user.business_id, conversation_id)
    updates = request.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="No conversation updates provided.")
    if "status" in updates and updates["status"] is not None:
        conversation.status = updates["status"]
    if "is_archived" in updates and updates["is_archived"] is not None:
        conversation.is_archived = updates["is_archived"]
        conversation.archived_at = (
            datetime.now(timezone.utc) if updates["is_archived"] else None
        )
    if "summary" in updates:
        cleaned = updates["summary"].strip() if updates["summary"] else None
        conversation.summary = cleaned
        conversation.summary_updated_at = datetime.now(timezone.utc) if cleaned else None
    if "assigned_staff_id" in updates:
        staff_id = updates["assigned_staff_id"]
        if staff_id is not None:
            staff = db.scalar(
                select(Staff).where(
                    Staff.id == staff_id,
                    Staff.business_id == user.business_id,
                    Staff.is_active.is_(True),
                )
            )
            if staff is None:
                raise HTTPException(status_code=404, detail="Staff member not found.")
        conversation.assigned_staff_id = staff_id
    db.commit()
    customer = db.get(Customer, conversation.customer_id)
    latest_message = db.scalar(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.id.desc())
        .limit(1)
    )
    unread_count = _unread_count_for_conversation(db, conversation)
    return _conversation_to_list_item(conversation, customer, latest_message, unread_count)


@router.post(
    "/conversations/{conversation_id}/summary",
    response_model=ConversationSummaryResponse,
)
def generate_conversation_summary(
    conversation_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    conversation = _owned_conversation(db, user.business_id, conversation_id)
    customer = db.get(Customer, conversation.customer_id)
    messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.id)
    ).all()
    summary_text = _build_conversation_summary(customer, conversation, messages)
    now = datetime.now(timezone.utc)
    conversation.summary = summary_text
    conversation.summary_updated_at = now
    db.commit()
    return ConversationSummaryResponse(
        conversation_id=conversation.id,
        summary=summary_text,
        summary_updated_at=now,
    )


@router.delete(
    "/conversations/{conversation_id}",
    response_model=ConversationListItem | None,
)
def delete_conversation(
    conversation_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: Session = Depends(get_db),
    permanent: bool = Query(default=False),
    retention_days: int = Query(default=30, ge=1, le=365),
) -> ConversationListItem | None:
    conversation = _owned_conversation(db, user.business_id, conversation_id)
    if permanent:
        if conversation.deleted_at is None:
            raise HTTPException(
                status_code=409,
                detail="Move the conversation to trash before permanently deleting it.",
            )
        db.execute(delete(Message).where(Message.conversation_id == conversation.id))
        db.delete(conversation)
        db.commit()
        return None

    now = datetime.now(timezone.utc)
    conversation.deleted_at = now
    conversation.retention_until = now + timedelta(days=retention_days)
    db.commit()
    customer = db.get(Customer, conversation.customer_id)
    latest_message = db.scalar(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.id.desc())
        .limit(1)
    )
    unread_count = _unread_count_for_conversation(db, conversation)
    return _conversation_to_list_item(conversation, customer, latest_message, unread_count)


@router.post(
    "/conversations/{conversation_id}/restore",
    response_model=ConversationListItem,
)
def restore_conversation(
    conversation_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> ConversationListItem:
    conversation = _owned_conversation(db, user.business_id, conversation_id)
    conversation.deleted_at = None
    conversation.retention_until = None
    db.commit()
    customer = db.get(Customer, conversation.customer_id)
    latest_message = db.scalar(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.id.desc())
        .limit(1)
    )
    unread_count = _unread_count_for_conversation(db, conversation)
    return _conversation_to_list_item(conversation, customer, latest_message, unread_count)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ConversationMessageItem,
    status_code=status.HTTP_201_CREATED,
)
def send_owner_message(
    conversation_id: Annotated[int, Path(ge=1)],
    request: OwnerMessageRequest,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> ConversationMessageItem:
    conversation = _owned_conversation(db, user.business_id, conversation_id)
    if conversation.deleted_at is not None:
        raise HTTPException(status_code=409, detail="Restore this conversation before replying.")
    if conversation.status == "closed":
        raise HTTPException(status_code=409, detail="Conversation is closed.")
    content = request.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="Message must not be blank.")
    message = Message(
        conversation_id=conversation.id,
        sender="owner",
        content=content,
    )
    conversation.status = "human"
    db.add(message)
    db.flush()
    conversation.last_read_message_id = message.id
    delivery = None
    if conversation.channel == "whatsapp" and conversation.external_contact_id:
        delivery = queue_whatsapp_message(
            db,
            message,
            f"+{conversation.external_contact_id}",
        )
    delivery_id = delivery.id if delivery is not None else None
    db.commit()
    if delivery_id is not None:
        process_whatsapp_delivery(db, delivery_id)
    db.refresh(message)
    return ConversationMessageItem(
        id=message.id,
        sender=message.sender,
        content=message.content,
        created_at=message.created_at,
    )


@router.get("/settings", response_model=BusinessSettingsResponse)
def get_business_settings(
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> BusinessSettingsResponse:
    return _business_for_owner(db, user)


def _validate_opening_hours(hours: dict[str, list[dict[str, str]]] | None) -> None:
    if hours is None:
        return
    valid_days = {
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    }
    if set(hours) - valid_days:
        raise HTTPException(status_code=422, detail="Opening hours use weekday names.")
    for intervals in hours.values():
        previous_close: time | None = None
        for interval in intervals:
            try:
                opens_at = time.fromisoformat(interval["open"])
                closes_at = time.fromisoformat(interval["close"])
            except (KeyError, TypeError, ValueError) as error:
                raise HTTPException(
                    status_code=422,
                    detail="Each interval requires valid open and close times.",
                ) from error
            if closes_at <= opens_at or (
                previous_close is not None and opens_at < previous_close
            ):
                raise HTTPException(
                    status_code=422,
                    detail="Opening-hour intervals must be ordered and non-overlapping.",
                )
            previous_close = closes_at


@router.patch("/settings", response_model=BusinessSettingsResponse)
def update_business_settings(
    request: BusinessSettingsUpdate,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> BusinessSettingsResponse:
    updates = request.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="No settings were provided.")
    if updates.get("name") is None:
        if "name" in updates:
            raise HTTPException(status_code=422, detail="Business name cannot be empty.")
    for field in (
        "assistant_tone",
        "supported_languages",
        "website_chat_enabled",
        "whatsapp_enabled",
    ):
        if field in updates and updates[field] is None:
            raise HTTPException(
                status_code=422,
                detail=f"{field.replace('_', ' ').capitalize()} cannot be blank.",
            )
    if "timezone" in updates:
        if updates["timezone"] is None:
            raise HTTPException(status_code=422, detail="Timezone cannot be empty.")
        try:
            ZoneInfo(updates["timezone"])
        except ZoneInfoNotFoundError as error:
            raise HTTPException(status_code=422, detail="Unknown timezone.") from error
    if "opening_hours" in updates:
        _validate_opening_hours(updates["opening_hours"])
    if "has_website" in updates:
        if updates["has_website"] is True and not updates.get("website_url"):
            raise HTTPException(
                status_code=422,
                detail="A website URL is required when the business has a website.",
            )
        if updates["has_website"] is False and not isinstance(
            updates.get("customer_page_enabled"),
            bool,
        ):
            raise HTTPException(
                status_code=422,
                detail="Choose whether to publish the hosted customer page.",
            )
    if "website_url" in updates and updates["website_url"] is not None:
        updates["website_url"] = str(updates["website_url"])
    business = _business_for_owner(db, user)
    for field, value in updates.items():
        if isinstance(value, str):
            value = value.strip()
            if not value and field == "name":
                raise HTTPException(status_code=422, detail="Business name cannot be blank.")
        if field == "logo_url" and value is not None:
            value = str(value)
        setattr(business, field, value)
    db.commit()
    db.refresh(business)
    return business


@router.get("/services", response_model=list[ServiceResponse])
def get_services(
    user: CurrentUser,
    db: Session = Depends(get_db),
    include_inactive: bool = Query(default=True),
) -> list[Service]:
    statement = select(Service).where(Service.business_id == user.business_id)
    if not include_inactive:
        statement = statement.where(Service.is_active.is_(True))
    return db.scalars(statement.order_by(Service.name)).all()


@router.post(
    "/services",
    response_model=ServiceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_service(
    request: ServiceCreateRequest,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> Service:
    service = Service(
        business_id=user.business_id,
        name=request.name.strip(),
        description=request.description,
        duration_minutes=request.duration_minutes,
        price=request.price,
    )
    if not service.name:
        raise HTTPException(status_code=422, detail="Service name cannot be blank.")
    db.add(service)
    db.commit()
    db.refresh(service)
    return service


@router.patch("/services/{service_id}", response_model=ServiceResponse)
def update_service(
    service_id: Annotated[int, Path(ge=1)],
    request: ServiceUpdateRequest,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> Service:
    service = db.scalar(
        select(Service).where(
            Service.id == service_id,
            Service.business_id == user.business_id,
        )
    )
    if service is None:
        raise HTTPException(status_code=404, detail="Service not found.")
    updates = request.model_dump(exclude_unset=True)
    if "name" in updates:
        updates["name"] = updates["name"].strip() if updates["name"] else ""
        if not updates["name"]:
            raise HTTPException(status_code=422, detail="Service name cannot be blank.")
    for field, value in updates.items():
        setattr(service, field, value)
    db.commit()
    db.refresh(service)
    return service


@router.delete("/services/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_service(
    service_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> None:
    service = db.scalar(
        select(Service).where(
            Service.id == service_id,
            Service.business_id == user.business_id,
        )
    )
    if service is None:
        raise HTTPException(status_code=404, detail="Service not found.")
    service.is_active = False
    db.commit()


@router.get("/faqs", response_model=list[FAQResponse])
def get_faqs(
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> list[BusinessFAQ]:
    return db.scalars(
        select(BusinessFAQ)
        .where(BusinessFAQ.business_id == user.business_id)
        .order_by(BusinessFAQ.id)
    ).all()


@router.post("/faqs", response_model=FAQResponse, status_code=status.HTTP_201_CREATED)
def create_faq(
    request: FAQCreateRequest,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> BusinessFAQ:
    faq = BusinessFAQ(
        business_id=user.business_id,
        question=request.question.strip(),
        answer=request.answer.strip(),
    )
    db.add(faq)
    db.commit()
    db.refresh(faq)
    return faq


@router.patch("/faqs/{faq_id}", response_model=FAQResponse)
def update_faq(
    faq_id: Annotated[int, Path(ge=1)],
    request: FAQUpdateRequest,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> BusinessFAQ:
    faq = db.scalar(
        select(BusinessFAQ).where(
            BusinessFAQ.id == faq_id,
            BusinessFAQ.business_id == user.business_id,
        )
    )
    if faq is None:
        raise HTTPException(status_code=404, detail="FAQ not found.")
    for field, value in request.model_dump(exclude_unset=True).items():
        value = value.strip() if isinstance(value, str) else value
        if value == "":
            raise HTTPException(status_code=422, detail="FAQ fields cannot be blank.")
        setattr(faq, field, value)
    db.commit()
    db.refresh(faq)
    return faq


@router.delete("/faqs/{faq_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_faq(
    faq_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> None:
    faq = db.scalar(
        select(BusinessFAQ).where(
            BusinessFAQ.id == faq_id,
            BusinessFAQ.business_id == user.business_id,
        )
    )
    if faq is None:
        raise HTTPException(status_code=404, detail="FAQ not found.")
    db.delete(faq)
    db.commit()


@router.get("/closures", response_model=list[BusinessClosureResponse])
def get_business_closures(
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> list[BusinessClosure]:
    return db.scalars(
        select(BusinessClosure)
        .where(BusinessClosure.business_id == user.business_id)
        .order_by(BusinessClosure.closed_date)
    ).all()


@router.post(
    "/closures",
    response_model=BusinessClosureResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_business_closure(
    request: BusinessClosureRequest,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> BusinessClosure:
    closure = BusinessClosure(
        business_id=user.business_id,
        closed_date=request.closed_date,
        reason=request.reason,
    )
    db.add(closure)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A closure already exists for that date.",
        ) from error
    db.refresh(closure)
    return closure


@router.delete("/closures/{closure_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_business_closure(
    closure_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> None:
    closure = db.scalar(
        select(BusinessClosure).where(
            BusinessClosure.id == closure_id,
            BusinessClosure.business_id == user.business_id,
        )
    )
    if closure is None:
        raise HTTPException(status_code=404, detail="Closure not found.")
    db.delete(closure)
    db.commit()
