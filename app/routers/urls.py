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
from app.schemas import ShortLinkCreate, ShortLinkPublic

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
    
    Returns:
        RedirectResponse: Redirect response
    """
    link = db.scalar(select(ShortLink).where(ShortLink.short_code == short_code))
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short link not found")

    db.execute(
        update(ShortLink)
        .where(ShortLink.id == link.id)
        .values(click_count=ShortLink.click_count + 1)
    )
    db.commit()

    return RedirectResponse(url=link.target_url, status_code=status.HTTP_302_FOUND)
