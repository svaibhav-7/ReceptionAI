from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, get_current_user, hash_password, verify_password
from app.database.connection import get_db
from app.database.models import Business, User
from app.schemas.auth import AuthResponse, RegisterRequest, UserSummary


router = APIRouter(prefix="/auth", tags=["authentication"])


def _auth_response(user: User) -> AuthResponse:
    return AuthResponse(
        access_token=create_access_token(user.id),
        user=UserSummary(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            business_id=user.business_id,
            business_name=user.business.name,
        ),
    )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_owner(
    request: RegisterRequest,
    db: Session = Depends(get_db),
) -> AuthResponse:
    try:
        with db.begin():
            business = Business(
                name=request.business_name,
                email=request.email,
                phone=request.business_phone,
            )
            db.add(business)
            db.flush()
            user = User(
                business_id=business.id,
                email=request.email,
                password_hash=hash_password(request.password),
                full_name=request.full_name,
            )
            db.add(user)
            db.flush()
    except IntegrityError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from error

    return _auth_response(user)


@router.post("/login", response_model=AuthResponse)
def login_owner(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Session = Depends(get_db),
) -> AuthResponse:
    user = db.scalar(
        select(User).where(User.email == form_data.username.strip().casefold())
    )
    if user is None or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _auth_response(user)


@router.get("/me", response_model=UserSummary)
def current_owner(
    user: Annotated[User, Depends(get_current_user)],
) -> UserSummary:
    return UserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        business_id=user.business_id,
        business_name=user.business.name,
    )