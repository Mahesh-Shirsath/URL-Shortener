import logging
import secrets
import string
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.auth import get_current_user
from app.database import SessionDep
from app.models import ShortLink, User
from app.redis_client import cache_get_url, cache_set_url
from app.schemas import ShortLinkCreate, ShortLinkPublic

logger = logging.getLogger(__name__)

router = APIRouter(tags=["urls"])

ALPHABET = string.ascii_letters + string.digits
CODE_LENGTH = 7
MAX_RETRIES = 5

CurrentUser = Annotated[User, Depends(get_current_user)]


def _generate_short_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


@router.post("/urls", response_model=ShortLinkPublic, status_code=status.HTTP_201_CREATED)
def create_short_link(
    body: ShortLinkCreate,
    db: SessionDep,
    current_user: CurrentUser,
) -> ShortLink:
    """Create a short link
    
    Args:
        body: Short link create schema
        db: Database session
        current_user: Current user
    
    Returns:
        ShortLink: Created short link
    """
    target = str(body.url)
    last_error: Exception | None = None

    for _ in range(MAX_RETRIES):
        link = ShortLink(
            short_code=_generate_short_code(),
            target_url=target,
            owner_id=current_user.id,
        )
        db.add(link)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            last_error = exc
            continue
        db.refresh(link)
        return link

    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Could not allocate a unique short code",
    ) from last_error


@router.get("/urls", response_model=list[ShortLinkPublic])
def list_my_short_links(
    db: SessionDep,
    current_user: CurrentUser,
) -> list[ShortLink]:
    """List my short links
    
    Args:
        db: Database session
        current_user: Current user
    
    Returns:
        list[ShortLink]: List of short links
    """
    stmt = (
        select(ShortLink)
        .where(ShortLink.owner_id == current_user.id)
        .order_by(ShortLink.created_at.desc())
    )
    return list(db.scalars(stmt).all())


@router.get("/r/{short_code}")
def resolve_short_link(short_code: str, db: SessionDep) -> RedirectResponse:
    """Resolve a short link
    
    Args:
        short_code: Short code
        db: Database session
    
    Raises:
        HTTPException: If the short link is not found
    
    Returns:
        RedirectResponse: Redirect response
    """
    target = cache_get_url(short_code)
    if target is not None:
        logger.info("cache HIT short_code=%s", short_code)
        cache_status = "HIT"
    else:
        logger.info("cache MISS short_code=%s", short_code)
        cache_status = "MISS"
        link = db.scalar(select(ShortLink).where(ShortLink.short_code == short_code))
        if link is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Short link not found",
            )
        target = link.target_url
        cache_set_url(short_code, target)

    # Phase 3–5: durable click increment in Postgres (Redis INCR arrives in phase 6).
    result = db.execute(
        update(ShortLink)
        .where(ShortLink.short_code == short_code)
        .values(click_count=ShortLink.click_count + 1)
    )
    if result.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Short link not found",
        )
    db.commit()

    response = RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
    response.headers["X-Cache"] = cache_status
    return response
