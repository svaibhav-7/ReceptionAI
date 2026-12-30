from typing import Literal

from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator, model_validator


class RegisterRequest(BaseModel):
    email: EmailStr
    business_email: EmailStr | None = None
    website_url: HttpUrl | None = None
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=1, max_length=255)
    business_name: str = Field(min_length=1, max_length=255)
    business_phone: str | None = Field(default=None, max_length=32)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().casefold()

    @field_validator("business_email")
    @classmethod
    def normalize_business_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().casefold() if value is not None else None

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be no more than 72 UTF-8 bytes.")
        return value

    @field_validator("full_name", "business_name", "business_phone")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("This value must not be blank.")
        return value


class GoogleAuthRequest(BaseModel):
    credential: str = Field(min_length=20, max_length=8192)
    mode: Literal["login", "register"]
    full_name: str | None = Field(default=None, max_length=255)
    business_name: str | None = Field(default=None, max_length=255)
    business_email: EmailStr | None = None
    business_phone: str | None = Field(default=None, max_length=32)
    website_url: HttpUrl | None = None

    @field_validator("full_name", "business_name", "business_phone")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("This value must not be blank.")
        return value

    @field_validator("business_email")
    @classmethod
    def normalize_business_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().casefold() if value is not None else None

    @model_validator(mode="after")
    def require_business_name_for_signup(self):
        if self.mode == "register" and not self.business_name:
            raise ValueError("Business name is required to create a workspace.")
        return self


class UserSummary(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    business_id: int
    business_name: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSummary
