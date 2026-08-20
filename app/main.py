from contextlib import asynccontextmanager
import asyncio
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.clicks import FLUSH_INTERVAL_SECONDS, flush_dirty_clicks
from app.database import engine
from app.models import Base
from app.redis_client import cache_enabled
from app.routers import auth as auth_router
from app.routers import urls as urls_router

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def _click_flush_loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            flushed = await asyncio.to_thread(flush_dirty_clicks)
            if flushed:
                logger.info("Flushed click counters for %s short code(s)", flushed)
        except Exception:
            logger.exception("Click flush loop error")
        try:
            await asyncio.wait_for(stop.wait(), timeout=FLUSH_INTERVAL_SECONDS)
        except TimeoutError:
            continue


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    stop = asyncio.Event()
    flush_task: asyncio.Task | None = None
    if cache_enabled():
        flush_task = asyncio.create_task(_click_flush_loop(stop))
        logger.info("Click flush loop started (every %ss)", FLUSH_INTERVAL_SECONDS)
    try:
        yield
    finally:
        stop.set()
        if flush_task is not None:
            await flush_task
        # Final drain so pending Redis deltas land in Postgres on shutdown.
        try:
            flushed = await asyncio.to_thread(flush_dirty_clicks)
            if flushed:
                logger.info("Shutdown flush: %s short code(s)", flushed)
        except Exception:
            logger.exception("Shutdown click flush failed")


app = FastAPI(title="URL Shortener", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router.router)
app.include_router(urls_router.router)


@app.get("/health")
def health():
    return {"status": "ok"}
