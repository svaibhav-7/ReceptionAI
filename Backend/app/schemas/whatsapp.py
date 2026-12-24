from pydantic import BaseModel, Field, field_validator


class WhatsAppIntegrationUpdate(BaseModel):
    phone_number_id: str = Field(min_length=1, max_length=64)
    access_token: str = Field(min_length=20, max_length=4096)

    @field_validator("phone_number_id", "access_token")
    @classmethod
    def strip_and_require_value(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This value must not be blank.")
        return value


class WhatsAppIntegrationResponse(BaseModel):
    configured: bool
    phone_number_id: str | None
    access_token_saved: bool
