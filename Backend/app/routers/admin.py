from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import get_current_user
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
    Service,
    User,
)
from app.schemas.admin import (
    AppointmentListItem,
    AppointmentStatusUpdate,
    BusinessClosureRequest,
    BusinessClosureResponse,
    BusinessSettingsResponse,
    BusinessSettingsUpdate,
    ConversationListItem,
    ConversationMessageItem,
    ConversationStatusUpdate,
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
from app.services.whatsapp_service import (
    process_whatsapp_delivery,
    queue_whatsapp_message,
)


router = APIRouter(prefix="/admin", tags=["admin"])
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
        if appointment_status not in {"confirmed", "cancelled"}:
            raise HTTPException(status_code=422, detail="Unsupported appointment status.")
        statement = statement.where(Appointment.status == appointment_status)

    rows = db.execute(
        statement.order_by(Appointment.start_time.desc()).limit(limit).offset(offset)
    ).all()
    return [
        _appointment_item(appointment, customer, service)
        for appointment, customer, service in rows
    ]


@router.patch("/appointments/{appointment_id}", response_model=AppointmentListItem)
def cancel_admin_appointment(
    appointment_id: Annotated[int, Path(ge=1)],
    request: AppointmentStatusUpdate,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> AppointmentListItem:
    row = db.execute(
        _appointments_query(user.business_id)
        .where(Appointment.id == appointment_id)
        .with_for_update()
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    appointment, customer, service = row
    if appointment.status != "confirmed":
        raise HTTPException(status_code=409, detail="Appointment is not confirmed.")
    appointment.status = request.status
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


@router.get("/conversations", response_model=list[ConversationListItem])
def get_conversations(
    user: CurrentUser,
    db: Session = Depends(get_db),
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
    rows = db.execute(
        select(Conversation, Customer, Message)
        .join(Customer, Customer.id == Conversation.customer_id)
        .outerjoin(
            latest_messages,
            latest_messages.c.conversation_id == Conversation.id,
        )
        .outerjoin(Message, Message.id == latest_messages.c.message_id)
        .where(Conversation.business_id == user.business_id)
        .order_by(Conversation.created_at.desc())
        .limit(limit)
    ).all()
    return [
        ConversationListItem(
            id=conversation.id,
            customer_name=customer.full_name,
            status=conversation.status,
            created_at=conversation.created_at,
            latest_message=message.content if message else None,
        )
        for conversation, customer, message in rows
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
) -> list[ConversationMessageItem]:
    _owned_conversation(db, user.business_id, conversation_id)
    messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.id)
    ).all()
    return [
        ConversationMessageItem(
            id=message.id,
            sender=message.sender,
            content=message.content,
            created_at=message.created_at,
        )
        for message in messages
    ]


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
    conversation.status = request.status
    db.commit()
    customer = db.get(Customer, conversation.customer_id)
    latest_message = db.scalar(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.id.desc())
        .limit(1)
    )
    return ConversationListItem(
        id=conversation.id,
        customer_name=customer.full_name,
        status=conversation.status,
        created_at=conversation.created_at,
        latest_message=latest_message.content if latest_message else None,
    )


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
    delivery = None
    if conversation.channel == "whatsapp" and conversation.external_contact_id:
        db.flush()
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
    if "timezone" in updates:
        if updates["timezone"] is None:
            raise HTTPException(status_code=422, detail="Timezone cannot be empty.")
        try:
            ZoneInfo(updates["timezone"])
        except ZoneInfoNotFoundError as error:
            raise HTTPException(status_code=422, detail="Unknown timezone.") from error
    if "opening_hours" in updates:
        _validate_opening_hours(updates["opening_hours"])
    business = _business_for_owner(db, user)
    for field, value in updates.items():
        if isinstance(value, str):
            value = value.strip()
            if not value and field == "name":
                raise HTTPException(status_code=422, detail="Business name cannot be blank.")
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
