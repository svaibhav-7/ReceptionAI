import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Business, Conversation, Customer, Message
from app.schemas.chatbot import (
    ChatbotMessageRequest,
    ChatbotMessageResponse,
    HumanHandoffRequest,
    HumanHandoffResponse,
    PublicConversationMessage,
)
from app.services.ai_engine import generate_receptionist_reply
from app.services.booking_engine import hash_management_token
from app.services.subscription_service import (
    refresh_subscription_status,
    subscription_features_allowed,
)


router = APIRouter(prefix="/chatbot", tags=["chatbot"])


def _ensure_public_channel_enabled(
    db: Session,
    conversation: Conversation,
) -> Business:
    business = db.get(Business, conversation.business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    refresh_subscription_status(db, business)
    if (
        business.account_status != "active"
        or not subscription_features_allowed(business)
    ):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    channel_enabled = (
        business.whatsapp_enabled
        if conversation.channel == "whatsapp"
        else business.website_chat_enabled
    )
    if not channel_enabled:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return business


@router.post(
    "/{business_id}/message",
    response_model=ChatbotMessageResponse,
)
def send_message(
    business_id: Annotated[int, Path(ge=1)],
    request: ChatbotMessageRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> ChatbotMessageResponse:
    business = db.get(Business, business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    refresh_subscription_status(db, business)
    if (
        business.account_status != "active"
        or not subscription_features_allowed(business)
        or not business.website_chat_enabled
    ):
        raise HTTPException(status_code=404, detail="Business not found.")

    conversation_token: str | None = None
    if request.conversation_id is None:
        raw_token = secrets.token_urlsafe(32)
        customer = Customer(
            business_id=business.id,
            full_name="Website visitor",
        )
        db.add(customer)
        db.flush()
        conversation = Conversation(
            business_id=business.id,
            customer_id=customer.id,
            status="open",
            public_token_hash=hash_management_token(raw_token),
        )
        db.add(conversation)
        db.flush()
        conversation_token = raw_token
    else:
        conversation = db.scalar(
            select(Conversation).where(
                Conversation.id == request.conversation_id,
                Conversation.business_id == business.id,
                Conversation.public_token_hash
                == hash_management_token(request.conversation_token or ""),
            )
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")

    if conversation.status == "closed":
        raise HTTPException(status_code=409, detail="This conversation is closed.")

    history_messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.id.desc())
        .limit(12)
    ).all()
    history = [
        (message.sender, message.content)
        for message in reversed(history_messages)
    ]
    db.add(
        Message(
            conversation_id=conversation.id,
            sender="customer",
            content=request.message,
        )
    )
    db.flush()

    if conversation.status == "human":
        reply = "Your message has been added to the conversation for the business team."
    else:
        reply = generate_receptionist_reply(
            db,
            business,
            request.message,
            history=history,
        )

    db.add(
        Message(
            conversation_id=conversation.id,
            sender="assistant",
            content=reply,
        )
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return ChatbotMessageResponse(
        business_id=business.id,
        conversation_id=conversation.id,
        conversation_token=conversation_token,
        conversation_status=conversation.status,
        reply=reply,
    )


@router.post(
    "/conversations/{conversation_id}/handoff",
    response_model=HumanHandoffResponse,
)
def request_human_handoff(
    conversation_id: Annotated[int, Path(ge=1)],
    request: HumanHandoffRequest,
    conversation_token: Annotated[
        str,
        Header(alias="X-Conversation-Token", min_length=32, max_length=128),
    ],
    db: Session = Depends(get_db),
) -> HumanHandoffResponse:
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.public_token_hash
            == hash_management_token(conversation_token),
        )
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    business = _ensure_public_channel_enabled(db, conversation)
    if conversation.status == "closed":
        raise HTTPException(status_code=409, detail="This conversation is closed.")

    conversation.status = "human"
    reason = request.reason.strip() or "Customer requested human support."
    db.add(
        Message(
            conversation_id=conversation.id,
            sender="customer",
            content=f"Human support requested: {reason}",
        )
    )
    db.commit()
    return HumanHandoffResponse(
        conversation_id=conversation.id,
        status=conversation.status,
        support_phone=business.phone,
    )


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[PublicConversationMessage],
)
def get_public_conversation_messages(
    conversation_id: Annotated[int, Path(ge=1)],
    conversation_token: Annotated[
        str,
        Header(alias="X-Conversation-Token", min_length=32, max_length=128),
    ],
    after_id: Annotated[int, Query(ge=0)] = 0,
    db: Session = Depends(get_db),
) -> list[PublicConversationMessage]:
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.public_token_hash
            == hash_management_token(conversation_token),
        )
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    _ensure_public_channel_enabled(db, conversation)
    messages = db.scalars(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.sender == "owner",
            Message.id > after_id,
        )
        .order_by(Message.id)
    ).all()
    return [
        PublicConversationMessage(
            id=message.id,
            sender=message.sender,
            content=message.content,
        )
        for message in messages
    ]
