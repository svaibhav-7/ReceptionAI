from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database.connection import get_db
from app.database.models import Staff, StaffAvailability, User


router = APIRouter(prefix="/admin/staff", tags=["staff"])
CurrentUser = Annotated[User, Depends(get_current_user)]


class StaffCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=32)
    role: str | None = Field(default=None, max_length=64)


class StaffUpdate(StaffCreate):
    is_active: bool = True


class AvailabilityCreate(BaseModel):
    weekday: Literal[
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    ]
    open_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    close_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    is_available: bool = True


def _owned_staff(db: Session, user: User, staff_id: int) -> Staff:
    staff = db.scalar(
        select(Staff).where(
            Staff.id == staff_id,
            Staff.business_id == user.business_id,
        )
    )
    if staff is None:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    return staff


@router.get("")
def list_staff(
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    staff = db.scalars(
        select(Staff)
        .where(Staff.business_id == user.business_id)
        .order_by(Staff.name)
    ).all()
    return [
        {
            "id": item.id,
            "name": item.name,
            "email": item.email,
            "phone": item.phone,
            "role": item.role,
            "is_active": item.is_active,
        }
        for item in staff
    ]


@router.post("", status_code=201)
def create_staff(
    request: StaffCreate,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    staff = Staff(business_id=user.business_id, **request.model_dump())
    db.add(staff)
    db.commit()
    db.refresh(staff)
    return {
        "id": staff.id,
        "name": staff.name,
        "email": staff.email,
        "phone": staff.phone,
        "role": staff.role,
        "is_active": staff.is_active,
    }


@router.patch("/{staff_id}")
def update_staff(
    staff_id: int,
    request: StaffUpdate,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    staff = _owned_staff(db, user, staff_id)
    for key, value in request.model_dump().items():
        setattr(staff, key, value)
    db.commit()
    db.refresh(staff)
    return {
        "id": staff.id,
        "name": staff.name,
        "email": staff.email,
        "phone": staff.phone,
        "role": staff.role,
        "is_active": staff.is_active,
    }


@router.get("/{staff_id}/availability")
def get_availability(
    staff_id: int,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    staff = _owned_staff(db, user, staff_id)
    rows = db.scalars(
        select(StaffAvailability)
        .where(StaffAvailability.staff_id == staff.id)
        .order_by(StaffAvailability.weekday, StaffAvailability.open_time)
    ).all()
    return [
        {
            "id": row.id,
            "weekday": row.weekday,
            "open_time": row.open_time,
            "close_time": row.close_time,
            "is_available": row.is_available,
        }
        for row in rows
    ]


@router.post("/{staff_id}/availability", status_code=201)
def set_availability(
    staff_id: int,
    request: AvailabilityCreate,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    staff = _owned_staff(db, user, staff_id)
    if request.close_time <= request.open_time:
        raise HTTPException(status_code=422, detail="close_time must follow open_time.")
    row = StaffAvailability(staff_id=staff.id, **request.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "weekday": row.weekday,
        "open_time": row.open_time,
        "close_time": row.close_time,
        "is_available": row.is_available,
    }
