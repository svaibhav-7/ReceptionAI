import re
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_access_token, get_current_user, hash_password, verify_password
from app.database.connection import get_db
from app.database.models import Business, User
from app.schemas.auth import (
    AuthResponse,
    GoogleAuthRequest,
    RegisterRequest,
    UserSummary,
)


router = APIRouter(prefix="/auth", tags=["authentication"])


def _business_slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-") or "business"
    return f"{base[:145].rstrip('-')}-{secrets.token_hex(3)}"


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
                slug=_business_slug(request.business_name),
                email=request.business_email or request.email,
                phone=request.business_phone,
                has_website=True if request.website_url else None,
                website_url=str(request.website_url) if request.website_url else None,
                customer_page_enabled=None,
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


@router.post("/google", response_model=AuthResponse)
def authenticate_with_google(
    request: GoogleAuthRequest,
    db: Session = Depends(get_db),
) -> AuthResponse:
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in is not configured.",
        )

    try:
        claims = id_token.verify_oauth2_token(
            request.credential,
            google_requests.Request(),
            settings.GOOGLE_CLIENT_ID,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google credential is invalid or expired.",
        ) from error
    except GoogleAuthError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in verification is temporarily unavailable.",
        ) from error

    email = claims.get("email")
    google_sub = claims.get("sub")
    if (
        not isinstance(email, str)
        or claims.get("email_verified") is not True
        or not isinstance(google_sub, str)
        or not google_sub
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google must provide a verified email address.",
        )
    email = email.strip().casefold()

    user = db.scalar(select(User).where(User.google_sub == google_sub))
    user_by_email = db.scalar(select(User).where(User.email == email))

    if request.mode == "register":
        if user is not None or user_by_email is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This Google account already has a ReceptionAI account. Choose sign in instead.",
            )
        business_name = request.business_name
        if not business_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Business name is required to create a workspace.",
            )
        google_name = claims.get("name")
        full_name = request.full_name or (
            google_name.strip()
            if isinstance(google_name, str) and google_name.strip()
            else email.split("@", maxsplit=1)[0]
        )
        business_email = request.business_email or email
        try:
            business = Business(
                name=business_name,
                slug=_business_slug(business_name),
                email=business_email,
                phone=request.business_phone,
                has_website=True if request.website_url else None,
                website_url=str(request.website_url) if request.website_url else None,
                customer_page_enabled=None,
            )
            db.add(business)
            db.flush()
            user = User(
                business_id=business.id,
                email=email,
                password_hash=hash_password(secrets.token_urlsafe(32)),
                full_name=full_name,
                google_sub=google_sub,
            )
            db.add(user)
            db.commit()
        except IntegrityError as error:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account or business already uses this email.",
            ) from error
        return _auth_response(user)

    if user is None:
        user = user_by_email
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No account is linked to this Google account. Create a workspace first.",
        )
    if user.google_sub and user.google_sub != google_sub:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This account is linked to a different Google identity.",
        )
    if not user.google_sub:
        user.google_sub = google_sub
        try:
            db.commit()
        except IntegrityError as error:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This Google identity is already linked to another account.",
            ) from error
    if user.business.account_status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This business account is suspended. Contact the platform team.",
        )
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
    if user.business.account_status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This business account is suspended. Contact the platform team.",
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