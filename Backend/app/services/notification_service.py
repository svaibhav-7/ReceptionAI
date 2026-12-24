import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.database.models import AppointmentReminder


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

            logger.info(
                "Appointment reminder due",
                extra={
                    "appointment_id": appointment.id,
                    "reminder_type": reminder.reminder_type,
                },
            )
            reminder.status = "logged"
            processed_ids.append(reminder.id)

    return processed_ids


def run_reminder_scan() -> list[int]:
    with SessionLocal() as db:
        return process_due_reminders(db)