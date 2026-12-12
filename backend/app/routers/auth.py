from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, UserProfile
from ..schemas import Token, UserRegister, UserResponse
from ..security import (
    create_access_token,
    get_current_active_user,
    hash_password,
    verify_login,
)
from ..services.rate_limits import (
    LOGIN_ACCOUNT,
    LOGIN_ADDRESS,
    client_address,
    enforce,
    forgive,
    limit_registrations,
)


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_registrations)]
)
def register_user(
    user_data: UserRegister,
    db: Session = Depends(get_db)
):
    normalized_email = str(user_data.email).lower()

    existing_user = db.scalar(
        select(User).where(
            User.email == normalized_email
        )
    )

    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists"
        )

    new_user = User(
        name=user_data.name,
        email=normalized_email,
        age=user_data.age,
        hashed_password=hash_password(
            user_data.password
        ),
        is_active=True,
        profile=UserProfile(timezone=user_data.timezone)
    )

    db.add(new_user)

    try:
        db.commit()
        db.refresh(new_user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists"
        )

    return new_user


@router.post(
    "/login",
    response_model=Token
)
def login_user(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    normalized_email = form_data.username.lower()
    address = client_address(request)
    enforce(db, LOGIN_ADDRESS, address)
    enforce(db, LOGIN_ACCOUNT, normalized_email)

    user = db.scalar(
        select(User).where(
            User.email == normalized_email
        )
    )

    if not verify_login(form_data.password, user):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"}
        )

    forgive(db, LOGIN_ADDRESS, address)
    forgive(db, LOGIN_ACCOUNT, normalized_email)

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account"
        )

    access_token = create_access_token(
        subject=str(user.id)
    )

    return Token(
        access_token=access_token,
        token_type="bearer"
    )


@router.get(
    "/me",
    response_model=UserResponse
)
def read_current_user(
    current_user: User = Depends(
        get_current_active_user
    )
):
    return current_user
