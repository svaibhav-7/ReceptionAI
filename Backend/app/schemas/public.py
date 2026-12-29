from pydantic import BaseModel, ConfigDict

from app.schemas.admin import ServiceResponse


class PublicBusinessResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    logo_url: str | None
    assistant_name: str | None
    website_chat_enabled: bool
    has_website: bool | None
    website_url: str | None
    phone: str | None
    address: str | None
    timezone: str
    opening_hours: dict[str, list[dict[str, str]]] | None


class PublicBusinessDetailsResponse(PublicBusinessResponse):
    services: list[ServiceResponse]
