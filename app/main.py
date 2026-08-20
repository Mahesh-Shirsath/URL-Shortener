from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import engine
from app.models import Base
from app.routers import auth as auth_router
from app.routers import urls as urls_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Lifespan event handler
    
    Args:
        _app: FastAPI app
    """
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="URL Shortener", lifespan=lifespan)
app.include_router(auth_router.router)
app.include_router(urls_router.router)


@app.get("/health")
def health():
    """Health check endpoint
    
    Returns:
        dict: Health check response
    """
    return {"status": "ok"}
