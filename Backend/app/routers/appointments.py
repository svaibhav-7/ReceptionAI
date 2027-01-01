from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Business
from app.schemas.appointments import (
    AppointmentAvailabilityResponse,
    AppointmentCreateRequest,
    AppointmentCreatedResponse,
    AppointmentRescheduleRequest,
    AppointmentResponse,
)
from app.services.booking_engine import (
    AppointmentNotFoundError,
    AppointmentStateError,
    BookingConfigurationError,
    BusinessNotFoundError,
    ServiceNotFoundError,
    SlotUnavailableError,
    book_appointment,
    cancel_appointment,
    get_available_slots,
    get_owned_appointment,
    list_owned_appointments,
    reschedule_appointment,
)
from app.services.subscription_service import (
    refresh_subscription_status,
    subscription_features_allowed,
)


router = APIRouter(prefix="/appointments", tags=["appointments"])
ManagementToken = Annotated[
    str,
    Header(alias="X-Booking-Token", min_length=32, max_length=128),
]


@router.get(
    "/availability",
    response_model=AppointmentAvailabilityResponse,
)
def check_availability(
    business_id: Annotated[int, Query(gt=0)],
    service_id: Annotated[int, Query(gt=0)],
    requested_date: Annotated[date, Query(alias="date")],
    db: Session = Depends(get_db),
) -> AppointmentAvailabilityResponse:
    business = db.get(Business, business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    refresh_subscription_status(db, business)
    if business.account_status != "active" or not subscription_features_allowed(business):
        raise HTTPException(status_code=404, detail="Business not found.")
    try:
        availability = get_available_slots(
            db,
            business,
            service_id,
            requested_date,
        )
    except ServiceNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except BookingConfigurationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    return AppointmentAvailabilityResponse(
        business_id=business.id,
        service_id=service_id,
        requested_date=requested_date,
        timezone=availability.timezone,
        configured=availability.configured,
        closed=availability.closed,
        available_slots=list(availability.slots),
    )


@router.get("", response_model=list[AppointmentResponse])
def list_appointments(
    management_token: ManagementToken,
    db: Session = Depends(get_db),
) -> list[AppointmentResponse]:
    return list_owned_appointments(db, management_token)


@router.post("", response_model=AppointmentCreatedResponse, status_code=201)
def create_appointment(
    request: AppointmentCreateRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AppointmentCreatedResponse:
    business = db.get(Business, request.business_id)
    if business is None:
        raise HTTPException(status_code=404, detail="Business not found.")
    refresh_subscription_status(db, business)
    if (
        business.account_status != "active"
        or not subscription_features_allowed(business)
    ):
        raise HTTPException(status_code=404, detail="Business not found.")
    try:
        appointment, management_token = book_appointment(
            db,
            business_id=request.business_id,
            service_id=request.service_id,
            customer_name=request.customer_name,
            customer_phone=request.customer_phone,
            customer_email=request.customer_email,
            start_time=request.start_time,
            staff_id=request.staff_id,
        )
    except (BusinessNotFoundError, ServiceNotFoundError) as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except (BookingConfigurationError, SlotUnavailableError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    response.headers["Cache-Control"] = "no-store"
    return AppointmentCreatedResponse(
        id=appointment.id,
        business_id=appointment.business_id,
        service_id=appointment.service_id,
        start_time=appointment.start_time,
        end_time=appointment.end_time,
        status=appointment.status,
        management_token=management_token,
    )


@router.get("/{appointment_id}", response_model=AppointmentResponse)
def get_appointment(
    appointment_id: Annotated[int, Path(ge=1)],
    management_token: ManagementToken,
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    try:
        return get_owned_appointment(db, appointment_id, management_token)
    except AppointmentNotFoundError as error:
        raise HTTPException(status_code=404, detail="Appointment not found.") from error


@router.patch("/{appointment_id}", response_model=AppointmentResponse)
def update_appointment(
    appointment_id: Annotated[int, Path(ge=1)],
    request: AppointmentRescheduleRequest,
    management_token: ManagementToken,
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    try:
        return reschedule_appointment(
            db,
            appointment_id=appointment_id,
            management_token=management_token,
            new_start_time=request.start_time,
        )
    except AppointmentNotFoundError as error:
        raise HTTPException(status_code=404, detail="Appointment not found.") from error
    except (AppointmentStateError, BookingConfigurationError, SlotUnavailableError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except (BusinessNotFoundError, ServiceNotFoundError) as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.delete("/{appointment_id}", status_code=204)
def delete_appointment(
    appointment_id: Annotated[int, Path(ge=1)],
    management_token: ManagementToken,
    db: Session = Depends(get_db),
) -> Response:
    try:
        cancel_appointment(
            db,
            appointment_id=appointment_id,
            management_token=management_token,
        )
    except AppointmentNotFoundError as error:
        raise HTTPException(status_code=404, detail="Appointment not found.") from error
    except AppointmentStateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return Response(status_code=204)