from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, field_validator


AssistantTone = Literal["professional", "friendly", "warm", "concise"]
SupportedLanguage = Literal[
    "English",
    "Hindi",
    "Telugu",
    "Tamil",
    "Kannada",
    "Malayalam",
    "Bengali",
    "Marathi",
    "Gujarati",
    "Punjabi",
    "Urdu",
    "Other",
]


class AppointmentListItem(BaseModel):
    id: int
    service_id: int
    customer_name: str
    customer_phone: str | None
    service_name: str
    start_time: datetime
    end_time: datetime
    status: str


class AdminAppointmentCreate(BaseModel):
    service_id: int = Field(ge=1)
    customer_name: str = Field(min_length=1, max_length=255)
    customer_phone: str = Field(min_length=4, max_length=32)
    customer_email: EmailStr | None = None
    start_time: datetime
    staff_id: int | None = Field(default=None, ge=1)


class AppointmentStatusUpdate(BaseModel):
    status: Literal["pending", "confirmed", "completed", "no_show", "cancelled"] | None = None
    start_time: datetime | None = None


class DashboardOverview(BaseModel):
    appointments_today: int
    upcoming_appointments: int
    customers_total: int
    open_conversations: int
    human_takeovers: int
    next_appointments: list[AppointmentListItem]


class CustomerListItem(BaseModel):
    id: int
    full_name: str
    email: str | None
    phone: str | None
    appointment_count: int
    last_appointment: datetime | None


class CustomerDetailResponse(CustomerListItem):
    appointments: list[AppointmentListItem]


class ConversationListItem(BaseModel):
    id: int
    customer_id: int
    customer_name: str
    customer_email: str | None = None
    customer_phone: str | None = None
    channel: str = "web"
    status: str
    is_archived: bool = False
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    retention_until: datetime | None = None
    summary: str | None = None
    summary_updated_at: datetime | None = None
    unread_count: int = 0
    created_at: datetime
    last_message_at: datetime | None = None
    latest_message: str | None = None


class ConversationMessageItem(BaseModel):
    id: int
    sender: str
    content: str
    created_at: datetime


class ConversationStatusUpdate(BaseModel):
    status: Literal["open", "human", "resolved", "closed"] | None = None
    is_archived: bool | None = None
    summary: str | None = Field(default=None, max_length=2000)
    assigned_staff_id: int | None = Field(default=None, gt=0)


class ConversationSummaryResponse(BaseModel):
    conversation_id: int
    summary: str
    summary_updated_at: datetime


class OwnerMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class BusinessSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    logo_url: str | None
    has_website: bool | None
    website_url: str | None
    customer_page_enabled: bool | None
    email: EmailStr | None
    phone: str | None
    address: str | None
    timezone: str
    opening_hours: dict[str, list[dict[str, str]]] | None
    appointment_policy: str | None
    assistant_name: str | None
    assistant_tone: AssistantTone
    supported_languages: list[SupportedLanguage] | None
    escalation_rules: str | None
    website_chat_enabled: bool
    whatsapp_enabled: bool


class BusinessSettingsUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    logo_url: HttpUrl | None = None
    has_website: bool | None = None
    website_url: HttpUrl | None = None
    customer_page_enabled: bool | None = None
    phone: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=500)
    timezone: str | None = Field(default=None, max_length=64)
    opening_hours: dict[str, list[dict[str, str]]] | None = None
    appointment_policy: str | None = None
    assistant_name: str | None = Field(default=None, max_length=80)
    assistant_tone: AssistantTone | None = None
    supported_languages: list[SupportedLanguage] | None = Field(
        default=None, min_length=1, max_length=12
    )
    escalation_rules: str | None = Field(default=None, max_length=2000)
    website_chat_enabled: bool | None = None
    whatsapp_enabled: bool | None = None

    @field_validator("assistant_name")
    @classmethod
    def normalize_assistant_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Assistant name must not be blank.")
        return value

    @field_validator("supported_languages")
    @classmethod
    def validate_supported_languages(
        cls, value: list[SupportedLanguage] | None
    ) -> list[SupportedLanguage] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("Supported languages must not contain duplicates.")
        return value


class ServiceCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    duration_minutes: int = Field(gt=0, le=1440)
    price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)


class ServiceUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    duration_minutes: int | None = Field(default=None, gt=0, le=1440)
    price: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    is_active: bool | None = None


class ServiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    duration_minutes: int
    price: Decimal
    is_active: bool


class FAQCreateRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1)


class FAQUpdateRequest(BaseModel):
    question: str | None = Field(default=None, min_length=1, max_length=1000)
    answer: str | None = Field(default=None, min_length=1)


class FAQResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    question: str
    answer: str


class BusinessClosureRequest(BaseModel):
    closed_date: date
    reason: str | None = Field(default=None, max_length=255)


class BusinessClosureResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    closed_date: date
    reason: str | None
