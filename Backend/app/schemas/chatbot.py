from pydantic import BaseModel, Field, field_validator, model_validator


class ChatbotMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = Field(default=None, gt=0)
    conversation_token: str | None = Field(default=None, min_length=32, max_length=128)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message must not be blank.")
        return value

    @model_validator(mode="after")
    def conversation_credentials_must_be_paired(self) -> "ChatbotMessageRequest":
        if (self.conversation_id is None) != (self.conversation_token is None):
            raise ValueError("conversation_id and conversation_token must be provided together.")
        return self


class ChatbotMessageResponse(BaseModel):
    business_id: int
    conversation_id: int
    conversation_token: str | None = None
    conversation_status: str
    reply: str


class PublicConversationMessage(BaseModel):
    id: int
    sender: str
    content: str


class HumanHandoffRequest(BaseModel):
    reason: str = Field(default="Customer requested human support.", max_length=1000)


class HumanHandoffResponse(BaseModel):
    conversation_id: int
    status: str
    support_phone: str | None
