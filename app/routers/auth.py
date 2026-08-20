from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError

from app.auth import (
    authenticate_user,
    create_access_token,
    get_current_user,
    get_user_by_email,
    hash_password,
)
from app.database import SessionDep
from app.models import User
from app.schemas import Token, UserCreate, UserPublic

router = APIRouter(tags=["auth"])


@router.post("/auth/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def register(body: UserCreate, db: SessionDep) -> User:
    """Register a new user
    
    Args:
        body: User create schema
        db: Database session

    Raises:
        HTTPException: If the email is already registered
    
    Returns:
        User: Registered user
    """
    if get_user_by_email(db, body.email) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )
    user = User(email=body.email, hashed_password=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        ) from None
    db.refresh(user)
    return user


@router.post("/token", response_model=Token)
def login(
    db: SessionDep,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
) -> Token:
    """Login a user
    
    Args:
        db: Database session
        form_data: Form data

    Raises:
        HTTPException: If the email or password is incorrect
    
    Returns:
        Token: Access token
    """
    user = authenticate_user(db, form_data.username, form_data.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = create_access_token(subject=str(user.id))
    return Token(access_token=token)


@router.get("/users/me", response_model=UserPublic)
def read_me(current_user: Annotated[User, Depends(get_current_user)]) -> User:
    """Read the current user
    
    Args:
        current_user: Current user
    
    Returns:
        User: Current user
    """
    return current_user
