from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AppointmentListItem(BaseModel):
    id: int
    customer_name: str
    customer_phone: str | None
    service_name: str
    start_time: datetime
    end_time: datetime
    status: str


class AppointmentStatusUpdate(BaseModel):
    status: Literal["cancelled"]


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
    customer_name: str
    status: str
    created_at: datetime
    latest_message: str | None


class ConversationMessageItem(BaseModel):
    id: int
    sender: str
    content: str
    created_at: datetime


class ConversationStatusUpdate(BaseModel):
    status: Literal["open", "human", "closed"]


class OwnerMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class BusinessSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: EmailStr | None
    phone: str | None
    address: str | None
    timezone: str
    opening_hours: dict[str, list[dict[str, str]]] | None
    appointment_policy: str | None


class BusinessSettingsUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=500)
    timezone: str | None = Field(default=None, max_length=64)
    opening_hours: dict[str, list[dict[str, str]]] | None = None
    appointment_policy: str | None = None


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
