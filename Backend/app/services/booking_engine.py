import hashlib
import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import (
    Appointment,
    AppointmentReminder,
    Business,
    BusinessClosure,
    Customer,
    Service,
    Staff,
    StaffAvailability,
)


SLOT_INTERVAL_MINUTES = 30
REMINDER_OFFSETS = {
    "24h": timedelta(hours=24),
    "2h": timedelta(hours=2),
}


class BusinessNotFoundError(Exception):
    pass


class ServiceNotFoundError(Exception):
    pass


class AppointmentNotFoundError(Exception):
    pass


class AppointmentStateError(Exception):
    pass


class BookingConfigurationError(Exception):
    pass


class SlotUnavailableError(Exception):
    pass


@dataclass(frozen=True)
class Availability:
    configured: bool
    closed: bool
    timezone: str
    slots: tuple[datetime, ...]


def hash_management_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _business_timezone(business: Business) -> ZoneInfo:
    try:
        return ZoneInfo(business.timezone)
    except ZoneInfoNotFoundError as error:
        raise BookingConfigurationError(
            "The business timezone is not configured correctly."
        ) from error


def _get_service(
    db: Session,
    business_id: int,
    service_id: int,
    *,
    lock: bool = False,
) -> Service:
    statement = select(Service).where(
        Service.id == service_id,
        Service.business_id == business_id,
        Service.is_active.is_(True),
    )
    if lock:
        statement = statement.with_for_update()
    service = db.scalar(statement)
    if service is None:
        raise ServiceNotFoundError("Active service not found for this business.")
    if service.duration_minutes <= 0:
        raise BookingConfigurationError("Service duration must be greater than zero.")
    return service


def get_available_slots(
    db: Session,
    business: Business,
    service_id: int,
    requested_date: date,
    *,
    service: Service | None = None,
    exclude_appointment_id: int | None = None,
    staff_id: int | None = None,
) -> Availability:
    service = service or _get_service(db, business.id, service_id)
    business_timezone = _business_timezone(business)

    if business.opening_hours is None:
        return Availability(False, False, business.timezone, ())

    is_holiday = db.scalar(
        select(BusinessClosure.id).where(
            BusinessClosure.business_id == business.id,
            BusinessClosure.closed_date == requested_date,
        )
    )
    if is_holiday is not None:
        return Availability(True, True, business.timezone, ())

    weekday = requested_date.strftime("%A").casefold()
    intervals = business.opening_hours.get(weekday, [])
    if staff_id is not None:
        staff_availability = db.scalars(
            select(StaffAvailability).where(
                StaffAvailability.staff_id == staff_id,
                StaffAvailability.weekday == weekday,
                StaffAvailability.is_available.is_(True),
            )
        ).all()
        intervals = [
            {"open": row.open_time, "close": row.close_time}
            for row in staff_availability
        ]
    if not isinstance(intervals, list):
        raise BookingConfigurationError("Business opening hours must be a list.")
    if not intervals:
        return Availability(True, True, business.timezone, ())

    day_start = datetime.combine(requested_date, time.min).replace(
        tzinfo=business_timezone
    )
    day_end = day_start + timedelta(days=1)
    appointments_statement = select(Appointment).where(
        Appointment.business_id == business.id,
        Appointment.service_id == service.id,
        Appointment.status == "confirmed",
        Appointment.start_time < day_end,
        Appointment.end_time > day_start,
    )
    if staff_id is not None:
        appointments_statement = appointments_statement.where(
            Appointment.staff_id == staff_id
        )
    if exclude_appointment_id is not None:
        appointments_statement = appointments_statement.where(
            Appointment.id != exclude_appointment_id
        )
    existing_appointments = db.scalars(appointments_statement).all()

    appointment_duration = timedelta(minutes=service.duration_minutes)
    slots: set[datetime] = set()
    for interval in intervals:
        if not isinstance(interval, dict):
            raise BookingConfigurationError(
                "Each opening-hours interval must be an object."
            )
        try:
            opens_at = time.fromisoformat(interval["open"])
            closes_at = time.fromisoformat(interval["close"])
        except (KeyError, TypeError, ValueError) as error:
            raise BookingConfigurationError(
                "Each opening-hours interval needs valid open and close times."
            ) from error

        interval_start = datetime.combine(requested_date, opens_at).replace(
            tzinfo=business_timezone
        )
        interval_end = datetime.combine(requested_date, closes_at).replace(
            tzinfo=business_timezone
        )
        if interval_end <= interval_start:
            raise BookingConfigurationError(
                "Opening-hours close time must be after its open time."
            )

        candidate = interval_start
        while candidate + appointment_duration <= interval_end:
            slot_end = candidate + appointment_duration
            overlaps_existing = False
            for appointment in existing_appointments:
                booked_start = appointment.start_time
                booked_end = appointment.end_time
                if booked_start.tzinfo is None:
                    booked_start = booked_start.replace(tzinfo=business_timezone)
                if booked_end.tzinfo is None:
                    booked_end = booked_end.replace(tzinfo=business_timezone)
                if candidate < booked_end and booked_start < slot_end:
                    overlaps_existing = True
                    break
            if not overlaps_existing:
                slots.add(candidate)
            candidate += timedelta(minutes=SLOT_INTERVAL_MINUTES)

    return Availability(
        True,
        False,
        business.timezone,
        tuple(sorted(slots)),
    )


def _normalize_requested_slot(
    start_time: datetime,
    availability: Availability,
) -> datetime:
    if start_time.tzinfo is None or start_time.utcoffset() is None:
        raise SlotUnavailableError("Appointment time must include a timezone.")
    start_time_utc = start_time.astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    if start_time_utc <= now:
        raise SlotUnavailableError("Appointments must be scheduled in the future.")
    if not availability.configured:
        raise BookingConfigurationError("Business opening hours are not configured.")
    if availability.closed:
        raise SlotUnavailableError("The business is closed on that date.")
    if not any(
        slot.astimezone(timezone.utc) == start_time_utc
        for slot in availability.slots
    ):
        raise SlotUnavailableError("The requested appointment slot is unavailable.")
    return start_time_utc


def _local_date_for_start(
    business: Business,
    start_time: datetime,
) -> date:
    if start_time.tzinfo is None or start_time.utcoffset() is None:
        raise SlotUnavailableError("Appointment time must include a timezone.")
    return start_time.astimezone(_business_timezone(business)).date()


def _set_reminders(db: Session, appointment: Appointment) -> None:
    reminders = db.scalars(
        select(AppointmentReminder).where(
            AppointmentReminder.appointment_id == appointment.id
        )
    ).all()
    reminders_by_type = {reminder.reminder_type: reminder for reminder in reminders}
    now = datetime.now(timezone.utc)
    for reminder_type, offset in REMINDER_OFFSETS.items():
        due_at = appointment.start_time - offset
        status = "pending" if due_at > now else "skipped"
        reminder = reminders_by_type.get(reminder_type)
        if reminder is None:
            db.add(
                AppointmentReminder(
                    appointment_id=appointment.id,
                    reminder_type=reminder_type,
                    due_at=due_at,
                    status=status,
                )
            )
        else:
            reminder.due_at = due_at
            reminder.status = status


def _cancel_pending_reminders(db: Session, appointment_id: int) -> None:
    reminders = db.scalars(
        select(AppointmentReminder).where(
            AppointmentReminder.appointment_id == appointment_id,
            AppointmentReminder.status == "pending",
        )
    ).all()
    for reminder in reminders:
        reminder.status = "cancelled"


def _find_owned_appointment(
    db: Session,
    appointment_id: int,
    management_token: str,
    *,
    lock: bool = False,
) -> Appointment:
    statement = select(Appointment).where(
        Appointment.id == appointment_id,
        Appointment.manage_token_hash == hash_management_token(management_token),
    )
    if lock:
        statement = statement.with_for_update()
    appointment = db.scalar(statement)
    if appointment is None:
        raise AppointmentNotFoundError("Appointment not found.")
    return appointment


def list_owned_appointments(db: Session, management_token: str) -> list[Appointment]:
    return db.scalars(
        select(Appointment).where(
            Appointment.manage_token_hash == hash_management_token(management_token)
        )
    ).all()


def get_owned_appointment(
    db: Session,
    appointment_id: int,
    management_token: str,
) -> Appointment:
    return _find_owned_appointment(db, appointment_id, management_token)


def book_appointment(
    db: Session,
    *,
    business_id: int,
    service_id: int,
    customer_name: str,
    customer_phone: str,
    customer_email: str | None,
    start_time: datetime,
    staff_id: int | None = None,
) -> tuple[Appointment, str]:
    management_token = secrets.token_urlsafe(32)
    token_hash = hash_management_token(management_token)

    try:
        with db.begin():
            business = db.scalar(
                select(Business).where(Business.id == business_id)
            )
            if business is None:
                raise BusinessNotFoundError("Business not found.")
            service = _get_service(db, business_id, service_id, lock=True)
            if staff_id is not None:
                staff = db.scalar(
                    select(Staff).where(
                        Staff.id == staff_id,
                        Staff.business_id == business_id,
                        Staff.is_active.is_(True),
                    )
                )
                if staff is None:
                    raise BookingConfigurationError(
                        "Active staff member not found for this business."
                    )
            local_date = _local_date_for_start(business, start_time)
            availability = get_available_slots(
                db,
                business,
                service_id,
                local_date,
                service=service,
                staff_id=staff_id,
            )
            normalized_start = _normalize_requested_slot(
                start_time,
                availability,
            )
            normalized_end = normalized_start + timedelta(
                minutes=service.duration_minutes
            )

            customer = Customer(
                business_id=business_id,
                full_name=customer_name,
                phone=customer_phone,
                email=customer_email,
            )
            db.add(customer)
            db.flush()
            appointment = Appointment(
                business_id=business_id,
                customer_id=customer.id,
                service_id=service.id,
                start_time=normalized_start,
                end_time=normalized_end,
                status="confirmed",
                staff_id=staff_id,
                manage_token_hash=token_hash,
            )
            db.add(appointment)
            db.flush()
            _set_reminders(db, appointment)
    except IntegrityError as error:
        raise SlotUnavailableError(
            "The requested slot was just booked. Choose another available time."
        ) from error

    db.refresh(appointment)
    return appointment, management_token


def reschedule_appointment(
    db: Session,
    *,
    appointment_id: int,
    management_token: str,
    new_start_time: datetime,
) -> Appointment:
    try:
        with db.begin():
            appointment = _find_owned_appointment(
                db,
                appointment_id,
                management_token,
                lock=True,
            )
            if appointment.status != "confirmed":
                raise AppointmentStateError(
                    "Only confirmed appointments can be rescheduled."
                )
            business = db.scalar(
                select(Business).where(Business.id == appointment.business_id)
            )
            if business is None:
                raise BusinessNotFoundError("Business not found.")
            service = _get_service(
                db,
                appointment.business_id,
                appointment.service_id,
                lock=True,
            )
            local_date = _local_date_for_start(business, new_start_time)
            availability = get_available_slots(
                db,
                business,
                service.id,
                local_date,
                service=service,
                exclude_appointment_id=appointment.id,
            )
            normalized_start = _normalize_requested_slot(
                new_start_time,
                availability,
            )
            appointment.start_time = normalized_start
            appointment.end_time = normalized_start + timedelta(
                minutes=service.duration_minutes
            )
            _set_reminders(db, appointment)
            db.flush()
    except IntegrityError as error:
        raise SlotUnavailableError(
            "The requested slot was just booked. Choose another available time."
        ) from error

    db.refresh(appointment)
    return appointment


def cancel_appointment(
    db: Session,
    *,
    appointment_id: int,
    management_token: str,
) -> None:
    with db.begin():
        appointment = _find_owned_appointment(
            db,
            appointment_id,
            management_token,
            lock=True,
        )
        if appointment.status != "confirmed":
            raise AppointmentStateError("Only confirmed appointments can be cancelled.")
        appointment.status = "cancelled"
        _cancel_pending_reminders(db, appointment.id)
