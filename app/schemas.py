from pydantic import BaseModel, EmailStr, Field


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
