from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AppointmentCreateRequest(BaseModel):
    business_id: int = Field(gt=0)
    service_id: int = Field(gt=0)
    customer_name: str = Field(min_length=1, max_length=255)
    customer_phone: str = Field(min_length=1, max_length=32)
    customer_email: str | None = Field(default=None, max_length=320)
    start_time: datetime
    staff_id: int | None = Field(default=None, gt=0)

    @field_validator("customer_name", "customer_phone")
    @classmethod
    def values_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This value must not be blank.")
        return value

    @field_validator("start_time")
    @classmethod
    def start_time_must_include_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("start_time must include a timezone offset.")
        return value


class AppointmentRescheduleRequest(BaseModel):
    start_time: datetime

    @field_validator("start_time")
    @classmethod
    def start_time_must_include_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("start_time must include a timezone offset.")
        return value


class AppointmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    service_id: int
    start_time: datetime
    end_time: datetime
    status: str


class AppointmentCreatedResponse(AppointmentResponse):
    management_token: str


class AppointmentAvailabilityResponse(BaseModel):
    business_id: int
    service_id: int
    requested_date: date
    timezone: str
    configured: bool
    closed: bool
    available_slots: list[datetime]
