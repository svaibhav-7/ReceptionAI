import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.database.models import (
    AppointmentReminder,
    Conversation,
    Message,
)
from app.core.config import settings
from app.services.whatsapp_service import (
    process_whatsapp_delivery,
    queue_whatsapp_message,
)
from app.services.subscription_service import subscription_features_allowed


logger = logging.getLogger(__name__)


def process_due_reminders(
    db: Session,
    *,
    now: datetime | None = None,
) -> list[int]:
    scan_time = now or datetime.now(timezone.utc)
    if scan_time.tzinfo is None or scan_time.utcoffset() is None:
        raise ValueError("Reminder scan time must include a timezone.")

    processed_ids = []
    delivery_ids = []
    with db.begin():
        reminders = db.scalars(
            select(AppointmentReminder)
            .where(
                AppointmentReminder.status == "pending",
                AppointmentReminder.due_at <= scan_time,
            )
            .order_by(AppointmentReminder.due_at, AppointmentReminder.id)
            .with_for_update(skip_locked=True)
        ).all()

        for reminder in reminders:
            appointment = reminder.appointment
            if appointment.status != "confirmed":
                reminder.status = "cancelled"
                continue
            appointment_start = appointment.start_time
            if appointment_start.tzinfo is None:
                appointment_start = appointment_start.replace(tzinfo=timezone.utc)
            if appointment_start <= scan_time.astimezone(timezone.utc):
                reminder.status = "skipped"
                continue

            customer = appointment.customer
            business = appointment.business
            if (
                business.account_status != "active"
                or not business.whatsapp_enabled
                or not subscription_features_allowed(business, now=scan_time)
            ):
                reminder.status = "skipped"
                continue
            template_name = (
                settings.WHATSAPP_REMINDER_TEMPLATE_24H
                if reminder.reminder_type == "24h"
                else settings.WHATSAPP_REMINDER_TEMPLATE_2H
            )
            if not (
                template_name
                and business.whatsapp_phone_number_id
                and business.whatsapp_access_token_encrypted
                and customer.phone
            ):
                reminder.status = "skipped"
                logger.warning(
                    "Appointment reminder skipped because delivery configuration is incomplete",
                    extra={
                        "appointment_id": appointment.id,
                        "reminder_type": reminder.reminder_type,
                    },
                )
                continue

            conversation = db.scalar(
                select(Conversation)
                .where(
                    Conversation.business_id == business.id,
                    Conversation.customer_id == customer.id,
                    Conversation.channel == "whatsapp",
                    Conversation.status != "closed",
                )
                .order_by(Conversation.id.desc())
                .limit(1)
            )
            if conversation is None:
                conversation = Conversation(
                    business_id=business.id,
                    customer_id=customer.id,
                    status="open",
                    channel="whatsapp",
                    external_contact_id=customer.phone.lstrip("+"),
                )
                db.add(conversation)
                db.flush()

            try:
                business_zone = ZoneInfo(business.timezone)
            except ZoneInfoNotFoundError:
                reminder.status = "skipped"
                continue
            local_start = appointment_start.astimezone(business_zone)
            template_parameters = [
                customer.full_name,
                appointment.service.name,
                local_start.strftime("%d %b %Y, %I:%M %p"),
                business.name,
            ]
            message = Message(
                conversation_id=conversation.id,
                sender="assistant",
                content=f"Appointment reminder: {appointment.service.name} at {local_start.strftime('%d %b %Y, %I:%M %p')}",
            )
            db.add(message)
            db.flush()
            recipient = customer.phone
            delivery = queue_whatsapp_message(
                db,
                message,
                recipient,
                message_type="template",
                template_name=template_name,
                template_language=settings.WHATSAPP_REMINDER_TEMPLATE_LANGUAGE,
                template_parameters=template_parameters,
            )
            reminder.status = "queued"
            processed_ids.append(reminder.id)
            delivery_id = delivery.id

            db.flush()
            delivery_ids.append(delivery_id)

    for delivery_id in delivery_ids:
        process_whatsapp_delivery(db, delivery_id)
    return processed_ids


def run_reminder_scan() -> list[int]:
    with SessionLocal() as db:
        return process_due_reminders(db)