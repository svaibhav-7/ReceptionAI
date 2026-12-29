import logging
import signal
from apscheduler.schedulers.background import BackgroundScheduler

from app.services.notification_service import run_reminder_scan
from app.services.subscription_service import run_subscription_expiration_scan
from app.services.whatsapp_service import process_due_whatsapp_deliveries


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)


def main() -> None:
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        run_reminder_scan,
        trigger="interval",
        minutes=1,
        id="appointment-reminder-scan",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        process_due_whatsapp_deliveries,
        trigger="interval",
        seconds=30,
        id="whatsapp-outbound-retry",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        run_subscription_expiration_scan,
        trigger="interval",
        minutes=5,
        id="subscription-expiration-scan",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    scheduler.start()
    logging.getLogger(__name__).info("ReceptionAI worker started")

    stop = False

    def request_stop(_signum, _frame) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    while not stop:
        signal.pause() if hasattr(signal, "pause") else __import__("time").sleep(1)
    scheduler.shutdown(wait=True)
    logging.getLogger(__name__).info("ReceptionAI worker stopped")


if __name__ == "__main__":
    main()
