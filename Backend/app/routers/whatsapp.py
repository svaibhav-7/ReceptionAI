import hashlib
import hmac
import json
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from google.genai.errors import APIError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.connection import get_db
from app.database.models import (
    Business,
    Conversation,
    Customer,
    Message,
    WhatsAppOutboundMessage,
)
from app.services.ai_engine import generate_receptionist_reply
from app.services.whatsapp_service import (
    process_whatsapp_delivery,
    queue_whatsapp_message,
    update_whatsapp_delivery_status,
)
from app.services.subscription_service import (
    refresh_subscription_status,
    subscription_features_allowed,
)


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/whatsapp", tags=["WhatsApp"])
MAX_WEBHOOK_BODY_SIZE = 1_000_000


def _signature_is_valid(raw_body: bytes, signature: str | None) -> bool:
    if not settings.META_APP_SECRET or not signature:
        return False
    expected = "sha256=" + hmac.new(
        settings.META_APP_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


@router.get("/webhook", response_class=PlainTextResponse)
def verify_webhook(request: Request) -> PlainTextResponse:
    if not settings.WHATSAPP_VERIFY_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="WhatsApp webhook verification is not configured.",
        )
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")
    if (
        mode == "subscribe"
        and token is not None
        and hmac.compare_digest(token, settings.WHATSAPP_VERIFY_TOKEN)
        and challenge is not None
    ):
        return PlainTextResponse(challenge)
    return PlainTextResponse("Forbidden", status_code=status.HTTP_403_FORBIDDEN)


def _contact_name(value: dict[str, Any], wa_id: str) -> str | None:
    contacts = value.get("contacts")
    if not isinstance(contacts, list):
        return None
    for contact in contacts:
        if not isinstance(contact, dict) or contact.get("wa_id") != wa_id:
            continue
        profile = contact.get("profile")
        if isinstance(profile, dict) and isinstance(profile.get("name"), str):
            name = profile["name"].strip()
            return name[:255] if name else None
    return None


def _message_text(message: dict[str, Any]) -> str:
    message_type = message.get("type")
    if message_type == "text":
        text = message.get("text")
        body = text.get("body") if isinstance(text, dict) else None
        if isinstance(body, str) and body.strip():
            return body.strip()
    if message_type == "button":
        button = message.get("button")
        title = button.get("text") if isinstance(button, dict) else None
        if isinstance(title, str) and title.strip():
            return title.strip()
    if message_type == "interactive":
        interactive = message.get("interactive")
        if isinstance(interactive, dict):
            reply = interactive.get("button_reply") or interactive.get("list_reply")
            title = reply.get("title") if isinstance(reply, dict) else None
            if isinstance(title, str) and title.strip():
                return title.strip()
    return (
        f"The customer sent a {message_type or 'non-text'} WhatsApp message. "
        "The message content is not available as text."
    )


def _queue_reply(
    db: Session,
    conversation: Conversation,
    reply: str,
    recipient: str,
) -> WhatsAppOutboundMessage:
    assistant_message = Message(
        conversation_id=conversation.id,
        sender="assistant",
        content=reply,
    )
    db.add(assistant_message)
    db.flush()
    return queue_whatsapp_message(db, assistant_message, recipient)


def _process_incoming_message(
    db: Session,
    phone_number_id: str,
    message: dict[str, Any],
    contact_name: str | None,
) -> None:
    external_message_id = message.get("id")
    sender = message.get("from")
    if (
        not isinstance(external_message_id, str)
        or not external_message_id
        or len(external_message_id) > 255
        or not isinstance(sender, str)
        or not sender.isdigit()
        or len(sender) > 32
    ):
        logger.warning("Ignoring malformed WhatsApp message")
        return

    business = db.scalar(
        select(Business).where(
            Business.whatsapp_phone_number_id == phone_number_id
        )
    )
    if business is None:
        logger.warning(
            "Ignoring WhatsApp message for an unconfigured phone number",
            extra={"phone_number_id": phone_number_id},
        )
        return
    refresh_subscription_status(db, business)
    if (
        business.account_status != "active"
        or not subscription_features_allowed(business)
        or not business.whatsapp_enabled
    ):
        logger.info(
            "Ignoring WhatsApp message for an unavailable business channel",
            extra={"business_id": business.id},
        )
        return

    incoming = db.scalar(
        select(Message).where(
            Message.external_message_id == external_message_id
        )
    )
    conversation: Conversation | None = None
    if incoming is not None:
        conversation = db.get(Conversation, incoming.conversation_id)
        if conversation is None:
            logger.error(
                "WhatsApp inbound message has no conversation",
                extra={"external_message_id": external_message_id},
            )
            return
        assistant_message = db.scalar(
            select(Message)
            .where(
                Message.conversation_id == conversation.id,
                Message.sender == "assistant",
                Message.id > incoming.id,
            )
            .order_by(Message.id)
            .limit(1)
        )
        if assistant_message is not None:
            delivery = db.scalar(
                select(WhatsAppOutboundMessage).where(
                    WhatsAppOutboundMessage.message_id == assistant_message.id
                )
            )
            if delivery is not None:
                delivery_id = delivery.id
                db.rollback()
                process_whatsapp_delivery(db, delivery_id)
            return
        if conversation.status == "human":
            return
    else:
        contact_id = sender
        customer_phone = f"+{sender}"
        customer = db.scalar(
            select(Customer).where(
                Customer.business_id == business.id,
                Customer.phone == customer_phone,
            )
        )
        if customer is None:
            customer = Customer(
                business_id=business.id,
                full_name=contact_name or customer_phone,
                phone=customer_phone,
            )
            db.add(customer)
            db.flush()
        elif contact_name and customer.full_name == customer_phone:
            customer.full_name = contact_name

        conversation = db.scalar(
            select(Conversation)
            .where(
                Conversation.business_id == business.id,
                Conversation.channel == "whatsapp",
                Conversation.external_contact_id == contact_id,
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
                external_contact_id=contact_id,
            )
            db.add(conversation)
            db.flush()
        incoming = Message(
            conversation_id=conversation.id,
            sender="customer",
            content=_message_text(message),
            external_message_id=external_message_id,
        )
        db.add(incoming)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            logger.info(
                "Ignoring duplicate WhatsApp webhook delivery",
                extra={"external_message_id": external_message_id},
            )
            return

    if conversation is None:
        return
    if conversation.status == "human":
        return

    history_messages = db.scalars(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.id != incoming.id,
        )
        .order_by(Message.id.desc())
        .limit(12)
    ).all()
    history = [
        (item.sender, item.content)
        for item in reversed(history_messages)
    ]
    try:
        reply = generate_receptionist_reply(
            db,
            business,
            incoming.content,
            history=history,
        )
    except (APIError, RuntimeError) as error:
        logger.warning(
            "WhatsApp AI reply failed; handing conversation to the business",
            extra={
                "conversation_id": conversation.id,
                "external_message_id": external_message_id,
                "error_type": type(error).__name__,
            },
        )
        conversation.status = "human"
        reply = (
            "Your message has been saved for the business team. "
            "I cannot answer right now; please contact the business directly "
            "if you need immediate help."
        )
    delivery = _queue_reply(db, conversation, reply, f"+{sender}")
    delivery_id = delivery.id
    db.commit()
    process_whatsapp_delivery(db, delivery_id)


def _process_status(db: Session, status_update: dict[str, Any]) -> None:
    provider_message_id = status_update.get("id")
    provider_status = status_update.get("status")
    if (
        not isinstance(provider_message_id, str)
        or not isinstance(provider_status, str)
    ):
        return
    error_message = None
    errors = status_update.get("errors")
    if isinstance(errors, list) and errors and isinstance(errors[0], dict):
        title = errors[0].get("title")
        if isinstance(title, str):
            error_message = title[:1000]
    update_whatsapp_delivery_status(
        db,
        provider_message_id,
        provider_status,
        error_message,
    )


@router.post("/webhook")
async def receive_webhook(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    signature: Annotated[
        str | None,
        Header(alias="X-Hub-Signature-256"),
    ] = None,
) -> dict[str, str]:
    if not settings.META_APP_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="WhatsApp webhook signature verification is not configured.",
        )
    raw_body = await request.body()
    if len(raw_body) > MAX_WEBHOOK_BODY_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Webhook payload is too large.",
        )
    if not _signature_is_valid(raw_body, signature):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook signature.",
        )
    try:
        payload = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook body must be valid JSON.",
        ) from error

    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        return {"status": "ignored"}

    entries = payload.get("entry")
    if not isinstance(entries, list):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="WhatsApp webhook entry must be a list.",
        )

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        changes = entry.get("changes")
        if not isinstance(changes, list):
            continue
        for change in changes:
            if not isinstance(change, dict) or change.get("field") != "messages":
                continue
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            metadata = value.get("metadata")
            phone_number_id = (
                metadata.get("phone_number_id")
                if isinstance(metadata, dict)
                else None
            )
            if not isinstance(phone_number_id, str):
                logger.warning("Ignoring WhatsApp webhook without phone number ID")
                continue
            messages = value.get("messages")
            if isinstance(messages, list):
                for message in messages:
                    if not isinstance(message, dict):
                        continue
                    sender = message.get("from")
                    contact_name = (
                        _contact_name(value, sender)
                        if isinstance(sender, str)
                        else None
                    )
                    await run_in_threadpool(
                        _process_incoming_message,
                        db,
                        phone_number_id,
                        message,
                        contact_name,
                    )
            statuses = value.get("statuses")
            if isinstance(statuses, list):
                for status_update in statuses:
                    if isinstance(status_update, dict):
                        await run_in_threadpool(
                            _process_status,
                            db,
                            status_update,
                        )
    return {"status": "received"}