from pydantic import BaseModel, ConfigDict

from app.schemas.admin import ServiceResponse


class PublicBusinessResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    phone: str | None
    address: str | None
    timezone: str
    opening_hours: dict[str, list[dict[str, str]]] | None
    appointment_policy: str | None


class PublicBusinessDetailsResponse(PublicBusinessResponse):
    services: list[ServiceResponse]
