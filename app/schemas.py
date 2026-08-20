from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, HttpUrl


class UserCreate(BaseModel):
    """User create schema
    
    Args:
        BaseModel: Base model

    """
    email: EmailStr
    password: str = Field(min_length=8)


class UserPublic(BaseModel):
    """User public schema
    
    Args:
        BaseModel: Base model

    """
    id: int
    email: EmailStr

    model_config = {"from_attributes": True}


class Token(BaseModel):
    """Token schema
    
    Args:
        BaseModel: Base model

    """
    access_token: str
    token_type: str = "bearer"


class ShortLinkCreate(BaseModel):
    """Short link create schema
    
    Args:
        BaseModel: Base model

    """
    url: HttpUrl


class ShortLinkPublic(BaseModel):
    """Short link public schema
    
    Args:
        BaseModel: Base model

    """
    id: int
    short_code: str
    target_url: str
    click_count: int
    created_at: datetime

    model_config = {"from_attributes": True}
