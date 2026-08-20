from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import engine
from app.models import Base, Url


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Lifespan event handler
    
    Args:
        _app: FastAPI app
    """
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="URL Shortener", lifespan=lifespan)
app.include_router()