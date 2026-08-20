from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import Integer, String, DateTime
from datetime import datetime


class Base(DeclarativeBase):
    """Base model
    
    Args:
        DeclarativeBase: Base class for all models
    """
    pass


class Url(Base):
    """Url model
    
    Args:
        Base (DeclarativeBase): Base class for all models
    """
    __tablename__ = "urls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    short_url: Mapped[str] = mapped_column(String, unique=True)
    long_url: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        """String representation of the Url model
        
        Returns:
            str: String representation of the Url model
        """
        return f"<Url(id={self.id}, short_url={self.short_url}, long_url={self.long_url}, created_at={self.created_at}, updated_at={self.updated_at})>"