from datetime import datetime, timedelta, timezone
import os

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
import jwt
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionDep
from app.models import User

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY is not set")

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

password_hash = PasswordHash.recommended()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


def hash_password(password: str) -> str:
    """Hash a password
    
    Args:
        password: Password to hash
    
    Returns:
        str: Hashed password
    """
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    """Verify a password
    
    Args:
        password: Password to verify
        hashed: Hashed password
    
    Returns:
        bool: True if the password is verified, False otherwise
    """
    return password_hash.verify(password, hashed)


def create_access_token(subject: str, expires_delta: timedelta | None = None) -> str:
    """Create an access token
    
    Args:
        subject: Subject of the token
        expires_delta: Expiration time
    
    Returns:
        str: Access token
    """
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload = {"sub": subject, "exp": expire}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def get_user_by_email(db: Session, email: str) -> User | None:
    """Get a user by email
    
    Args:
        db: Database session
        email: Email of the user
    
    Returns:
        User | None: User if found, None otherwise
    """
    return db.scalar(select(User).where(User.email == email))


def get_user_by_id(db: Session, user_id: int) -> User | None:
    """Get a user by ID
    
    Args:
        db: Database session
        user_id: ID of the user
    
    Returns:
        User | None: User if found, None otherwise
    """
    return db.scalar(select(User).where(User.id == user_id))


def authenticate_user(db: Session, email: str, password: str) -> User | None:
    """Authenticate a user
    
    Args:
        db: Database session
        email: Email of the user
        password: Password of the user
    
    Returns:
        User | None: User if authenticated, None otherwise
    """
    user = get_user_by_email(db, email)
    if user is None or not verify_password(password, user.hashed_password):
        return None
    return user


def get_current_user(
    db: SessionDep,
    token: str = Depends(oauth2_scheme),
) -> User:
    """Get the current user
    
    Args:
        db: Database session
        token: Token of the user

    Raises:
        HTTPException: If the token is invalid
    
    Returns:
        User: Current user
    """ 
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        sub = payload.get("sub")
        if sub is None:
            raise credentials_exception
        user_id = int(sub)
    except (InvalidTokenError, ValueError, TypeError):
        raise credentials_exception from None

    user = get_user_by_id(db, user_id)
    if user is None:
        raise credentials_exception
    return user
