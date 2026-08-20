import logging
import os

import redis
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

URL_CACHE_TTL_SECONDS = 300

_redis: redis.Redis | None = None
_redis_failed = False


def cache_enabled() -> bool:
    """Check if cache is enabled
    
    Returns:
        bool: True if cache is enabled, False otherwise
    """
    return os.getenv("CACHE_ENABLED", "true").lower() in {"1", "true", "yes"}


def get_redis() -> redis.Redis | None:
    """Return a shared Redis client, or None if disabled / unreachable (fail open).
    
    Returns:
        redis.Redis | None: Redis client if enabled, None otherwise
    """
    global _redis, _redis_failed

    if not cache_enabled():
        return None

    if _redis is not None:
        return _redis

    if _redis_failed:
        # One reconnect attempt after a prior failure.
        _redis_failed = False

    url = os.getenv("REDIS_URL")
    if not url:
        logger.warning("REDIS_URL is not set; cache disabled")
        _redis_failed = True
        return None

    try:
        client = redis.Redis.from_url(url, decode_responses=True)
        client.ping()
        _redis = client
        return _redis
    except redis.RedisError as exc:
        logger.warning("Redis unavailable (fail open): %s", exc)
        _redis = None
        _redis_failed = True
        return None


def url_cache_key(short_code: str) -> str:
    """Generate a cache key for a short code
    
    Args:
        short_code: Short code
    
    Returns:
        str: Cache key
    """
    return f"cache:url:{short_code}"


def cache_get_url(short_code: str) -> str | None:
    """Get a cached URL for a short code
    
    Args:
        short_code: Short code
    
    Returns:
        str | None: Cached URL if found, None otherwise
    """
    client = get_redis()
    if client is None:
        return None
    try:
        value = client.get(url_cache_key(short_code))
        return value if isinstance(value, str) else None
    except redis.RedisError as exc:
        logger.warning("Redis GET failed (fail open): %s", exc)
        return None


def cache_set_url(short_code: str, target_url: str):
    """Set a cached URL for a short code
    
    Args:
        short_code: Short code
        target_url: Target URL
    """
    client = get_redis()
    if client is None:
        return
    try:
        client.set(url_cache_key(short_code), target_url, ex=URL_CACHE_TTL_SECONDS)
    except redis.RedisError as exc:
        logger.warning("Redis SET failed (fail open): %s", exc)


def cache_delete_url(short_code: str):
    """Invalidate cached target URL (for future update/delete paths).
    
    Args:
        short_code: Short code
    """
    client = get_redis()
    if client is None:
        return
    try:
        client.delete(url_cache_key(short_code))
    except redis.RedisError as exc:
        logger.warning("Redis DEL failed (fail open): %s", exc)
