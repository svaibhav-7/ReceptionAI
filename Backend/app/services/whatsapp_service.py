import logging
import re
from datetime import datetime, timedelta, timezone

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.database.models import (
    Business,
    Conversation,
    Message,
    WhatsAppOutboundMessage,
)
from app.services.subscription_service import subscription_features_allowed


logger = logging.getLogger(__name__)
MAX_DELIVERY_ATTEMPTS = 5
MAX_TEXT_LENGTH = 4096


class WhatsAppDeliveryError(RuntimeError):
    pass


class WhatsAppConfigurationError(WhatsAppDeliveryError):
    pass


class RetryableWhatsAppError(WhatsAppDeliveryError):
    pass


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _credential_cipher() -> Fernet:
    key = settings.WHATSAPP_CREDENTIALS_ENCRYPTION_KEY
    if not key:
        raise WhatsAppConfigurationError(
            "WhatsApp credential encryption is not configured."
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as error:
        raise WhatsAppConfigurationError(
            "WhatsApp credential encryption key is invalid."
        ) from error


def encrypt_access_token(access_token: str) -> str:
    return _credential_cipher().encrypt(access_token.encode("utf-8")).decode("ascii")


def decrypt_access_token(encrypted_access_token: str) -> str:
    try:
        return _credential_cipher().decrypt(
            encrypted_access_token.encode("ascii")
        ).decode("utf-8")
    except (InvalidToken, UnicodeEncodeError, UnicodeDecodeError) as error:
        raise WhatsAppConfigurationError(
            "Stored WhatsApp access token cannot be decrypted."
        ) from error


def queue_whatsapp_message(
    db: Session,
    message: Message,
    recipient: str,
    *,
    message_type: str = "text",
    template_name: str | None = None,
    template_language: str = "en",
    template_parameters: list[str] | None = None,
) -> WhatsAppOutboundMessage:
    delivery = WhatsAppOutboundMessage(
        message=message,
        recipient=recipient,
        status="pending",
        attempts=0,
        next_attempt_at=None,
        message_type=message_type,
        template_name=template_name,
        template_language=template_language,
        template_parameters=template_parameters,
    )
    db.add(delivery)
    db.flush()
    return delivery


def send_whatsapp_message(
    phone_number_id: str,
    access_token: str,
    recipient: str,
    message: str,
    *,
    message_type: str = "text",
    template_name: str | None = None,
    template_language: str = "en",
    template_parameters: list[str] | None = None,
) -> str:
    if len(message) > MAX_TEXT_LENGTH:
        raise WhatsAppDeliveryError(
            f"WhatsApp text messages cannot exceed {MAX_TEXT_LENGTH} characters."
        )
    version = settings.WHATSAPP_GRAPH_API_VERSION
    if not re.fullmatch(r"v[0-9]+\.[0-9]+", version):
        raise WhatsAppConfigurationError(
            "WhatsApp Graph API version must use the form vNN.N."
        )

    url = f"https://graph.facebook.com/{version}/{phone_number_id}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": recipient,
    }
    if message_type == "template":
        if not template_name:
            raise WhatsAppDeliveryError(
                "WhatsApp template name is required."
            )
        payload["type"] = "template"
        payload["template"] = {
            "name": template_name,
            "language": {"code": template_language},
        }
        if template_parameters:
            payload["template"]["components"] = [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": parameter[:1024]}
                        for parameter in template_parameters
                    ],
                }
            ]
    else:
        payload["type"] = "text"
        payload["text"] = {"body": message}

    try:
        with httpx.Client(timeout=httpx.Timeout(15.0)) as client:
            response = client.post(
                url,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except httpx.TimeoutException as error:
        raise RetryableWhatsAppError(
            "WhatsApp Cloud API request timed out."
        ) from error
    except httpx.RequestError as error:
        raise RetryableWhatsAppError(
            "WhatsApp Cloud API could not be reached."
        ) from error

    if response.status_code == 429 or response.status_code >= 500:
        raise RetryableWhatsAppError(
            f"WhatsApp Cloud API returned HTTP {response.status_code}."
        )
    if response.is_error:
        raise WhatsAppDeliveryError(
            f"WhatsApp Cloud API returned HTTP {response.status_code}."
        )

    try:
        payload = response.json()
        provider_message_id = payload["messages"][0]["id"]
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise WhatsAppDeliveryError(
            "WhatsApp Cloud API returned an invalid message response."
        ) from error
    if not isinstance(provider_message_id, str) or not provider_message_id:
        raise WhatsAppDeliveryError(
            "WhatsApp Cloud API did not return a message ID."
        )
    return provider_message_id


def process_whatsapp_delivery(
    db: Session,
    delivery_id: int,
    *,
    now: datetime | None = None,
) -> None:
    current_time = _as_utc(now or datetime.now(timezone.utc))
    with db.begin():
        delivery = db.scalar(
            select(WhatsAppOutboundMessage)
            .where(WhatsAppOutboundMessage.id == delivery_id)
            .with_for_update()
        )
        if delivery is None or delivery.status in {
            "sending",
            "sent",
            "delivered",
            "read",
            "failed",
        }:
            return
        if delivery.next_attempt_at is not None and (
            _as_utc(delivery.next_attempt_at) > current_time
        ):
            return
        if delivery.attempts >= MAX_DELIVERY_ATTEMPTS:
            delivery.status = "failed"
            delivery.last_error = "Maximum WhatsApp delivery attempts reached."
            delivery.next_attempt_at = None
            return
        delivery.status = "sending"
        delivery.attempts += 1
        delivery.next_attempt_at = None
        attempt_number = delivery.attempts

    delivery_data = db.execute(
        select(WhatsAppOutboundMessage, Message, Conversation, Business)
        .join(Message, Message.id == WhatsAppOutboundMessage.message_id)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .join(Business, Business.id == Conversation.business_id)
        .where(WhatsAppOutboundMessage.id == delivery_id)
    ).one_or_none()
    if delivery_data is None:
        logger.error(
            "WhatsApp outbox record is missing its related message",
            extra={"delivery_id": delivery_id},
        )
        return
    delivery, message, conversation, business = delivery_data
    if (
        business.account_status != "active"
        or not business.whatsapp_enabled
        or not subscription_features_allowed(business, now=current_time)
    ):
        db.rollback()
        with db.begin():
            current_delivery = db.get(WhatsAppOutboundMessage, delivery_id)
            if current_delivery is not None and current_delivery.status == "sending":
                current_delivery.status = "cancelled"
                current_delivery.last_error = (
                    "Business account, subscription, or WhatsApp channel is unavailable."
                )
        return
    recipient = delivery.recipient
    content = message.content
    phone_number_id = business.whatsapp_phone_number_id
    encrypted_access_token = business.whatsapp_access_token_encrypted
    db.rollback()

    try:
        if not phone_number_id:
            raise WhatsAppConfigurationError(
                "Business WhatsApp phone number ID is not configured."
            )
        if not encrypted_access_token:
            raise WhatsAppConfigurationError(
                "Business WhatsApp access token is not configured."
            )
        access_token = decrypt_access_token(
            encrypted_access_token
        )
        provider_message_id = send_whatsapp_message(
            phone_number_id,
            access_token,
            recipient,
            content,
            message_type=delivery.message_type,
            template_name=delivery.template_name,
            template_language=delivery.template_language or "en",
            template_parameters=delivery.template_parameters,
        )
    except RetryableWhatsAppError as error:
        retry_at = current_time + timedelta(
            seconds=min(3600, 30 * (2 ** (attempt_number - 1)))
        )
        with db.begin():
            current_delivery = db.get(WhatsAppOutboundMessage, delivery_id)
            if current_delivery is not None:
                current_delivery.status = (
                    "pending"
                    if attempt_number < MAX_DELIVERY_ATTEMPTS
                    else "failed"
                )
                current_delivery.next_attempt_at = (
                    retry_at
                    if attempt_number < MAX_DELIVERY_ATTEMPTS
                    else None
                )
                current_delivery.last_error = str(error)
        logger.warning(
            "WhatsApp message delivery will be retried",
            extra={"delivery_id": delivery_id, "attempt": attempt_number},
        )
        return
    except WhatsAppDeliveryError as error:
        with db.begin():
            current_delivery = db.get(WhatsAppOutboundMessage, delivery_id)
            if current_delivery is not None:
                current_delivery.status = "failed"
                current_delivery.next_attempt_at = None
                current_delivery.last_error = str(error)
        logger.error(
            "WhatsApp message delivery failed",
            extra={"delivery_id": delivery_id, "attempt": attempt_number},
        )
        return

    with db.begin():
        current_delivery = db.get(WhatsAppOutboundMessage, delivery_id)
        if current_delivery is not None:
            current_delivery.status = "sent"
            current_delivery.provider_message_id = provider_message_id
            current_delivery.last_error = None
            current_delivery.next_attempt_at = None


def process_due_whatsapp_deliveries() -> list[int]:
    from app.database.connection import SessionLocal

    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        delivery_ids = db.scalars(
            select(WhatsAppOutboundMessage.id)
            .where(
                WhatsAppOutboundMessage.status == "pending",
                WhatsAppOutboundMessage.attempts < MAX_DELIVERY_ATTEMPTS,
                (
                    WhatsAppOutboundMessage.next_attempt_at.is_(None)
                    | (WhatsAppOutboundMessage.next_attempt_at <= now)
                ),
            )
            .order_by(
                WhatsAppOutboundMessage.next_attempt_at,
                WhatsAppOutboundMessage.id,
            )
            .limit(100)
        ).all()
        delivery_ids = list(delivery_ids)
        db.commit()

        processed_ids = []
        for delivery_id in delivery_ids:
            process_whatsapp_delivery(db, delivery_id, now=now)
            processed_ids.append(delivery_id)
        return processed_ids


def update_whatsapp_delivery_status(
    db: Session,
    provider_message_id: str,
    provider_status: str,
    error: str | None = None,
) -> bool:
    delivery = db.scalar(
        select(WhatsAppOutboundMessage).where(
            WhatsAppOutboundMessage.provider_message_id == provider_message_id
        )
    )
    if delivery is None:
        return False
    allowed_statuses = {"sent", "delivered", "read", "failed"}
    if provider_status not in allowed_statuses:
        return False
    priority = {"sent": 0, "failed": 1, "delivered": 2, "read": 3}
    if (
        delivery.status in priority
        and priority[delivery.status] > priority[provider_status]
    ):
        return True
    delivery.status = provider_status
    delivery.last_error = error
    delivery.next_attempt_at = None
    db.commit()
    return True
