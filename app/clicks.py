import logging

import redis
from sqlalchemy import update

from app.database import SessionLocal
from app.models import ShortLink
from app.redis_client import cache_enabled, get_redis

logger = logging.getLogger(__name__)

DIRTY_SET_KEY = "clicks:dirty"
FLUSH_INTERVAL_SECONDS = 5


def clicks_key(short_code: str) -> str:
    """Generate a key for a short code
    
    Args:
        short_code: Short code
    
    Returns:
        str: Key for a short code
    """
    return f"clicks:{short_code}"


def record_click(short_code: str) -> bool:
    """
    Record one click. Returns True if handled (Redis or caller should not also SQL-increment).
    Returns False if Redis path unavailable — caller should SQL-increment (fail open / cache off).

    Args:
        short_code: Short code
    
    Returns:
        bool: True if handled, False otherwise
    
    """
    if not cache_enabled():
        return False

    client = get_redis()
    if client is None:
        return False

    try:
        client.incr(clicks_key(short_code))
        client.sadd(DIRTY_SET_KEY, short_code)
        return True
    except redis.RedisError as exc:
        logger.warning("Redis INCR failed (fail open to SQL): %s", exc)
        return False


def pending_clicks(short_codes: list[str]) -> dict[str, int]:
    """Live unflushed counts from Redis (missing keys → 0).
    
    Args:
        short_codes: List of short codes
    
    Returns:
        dict[str, int]: Dictionary of short codes and their pending counts
    """
    if not short_codes or not cache_enabled():
        return {}

    client = get_redis()
    if client is None:
        return {}

    pending: dict[str, int] = {}
    try:
        pipe = client.pipeline()
        for code in short_codes:
            pipe.get(clicks_key(code))
        values = pipe.execute()
        for code, raw in zip(short_codes, values, strict=True):
            if raw is None:
                continue
            try:
                pending[code] = int(raw)
            except (TypeError, ValueError):
                continue
    except redis.RedisError as exc:
        logger.warning("Redis pending clicks read failed: %s", exc)
        return {}
    return pending


def flush_dirty_clicks() -> int:
    """
    Drain dirty Redis counters into Postgres.
    Returns number of codes successfully flushed.
    
    Returns:
        int: Number of codes successfully flushed
    
    """
    if not cache_enabled():
        return 0

    client = get_redis()
    if client is None:
        return 0

    try:
        codes = list(client.smembers(DIRTY_SET_KEY))
    except redis.RedisError as exc:
        logger.warning("Redis SMEMBERS dirty failed: %s", exc)
        return 0

    flushed = 0
    for code in codes:
        try:
            raw = client.getdel(clicks_key(code))
        except redis.RedisError as exc:
            logger.warning("Redis GETDEL failed for %s: %s", code, exc)
            continue

        if raw is None:
            try:
                client.srem(DIRTY_SET_KEY, code)
            except redis.RedisError:
                pass
            continue

        try:
            delta = int(raw)
        except (TypeError, ValueError):
            delta = 0

        if delta <= 0:
            try:
                client.srem(DIRTY_SET_KEY, code)
            except redis.RedisError:
                pass
            continue

        try:
            with SessionLocal() as db:
                result = db.execute(
                    update(ShortLink)
                    .where(ShortLink.short_code == code)
                    .values(click_count=ShortLink.click_count + delta)
                )
                db.commit()
                if result.rowcount == 0:
                    logger.warning("Flush: no short_links row for %s; dropping delta %s", code, delta)
        except Exception as exc:
            logger.exception("Flush Postgres failed for %s; restoring Redis delta: %s", code, exc)
            try:
                client.incrby(clicks_key(code), delta)
            except redis.RedisError as restore_exc:
                logger.error("Failed to restore delta for %s: %s", code, restore_exc)
            continue

        try:
            client.srem(DIRTY_SET_KEY, code)
        except redis.RedisError as exc:
            logger.warning("Redis SREM dirty failed for %s: %s", code, exc)
        flushed += 1

    return flushed
