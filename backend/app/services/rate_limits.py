"""Fixed-window limits stored in PostgreSQL, so they hold across restarts."""

import hashlib
import hmac
import ipaddress
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import RateLimitCounter, User
from ..security import JWT_SECRET_KEY, get_current_active_user


MINUTE, HOUR = 60, 3600


@dataclass(frozen=True)
class RateLimit:
    scope: str
    limit: int
    window_seconds: int
    message: str


LOGIN_ACCOUNT = RateLimit("login-account", 10, 15 * MINUTE, "Too many sign-in attempts. Try again later")
LOGIN_ADDRESS = RateLimit("login-address", 30, 15 * MINUTE, "Too many sign-in attempts. Try again later")
REGISTRATION = RateLimit("register", 5, HOUR, "Too many new accounts from this network. Try again later")
UPLOADS = RateLimit("upload", 20, HOUR, "You have reached the hourly upload limit. Try again later")
AI_REQUESTS = RateLimit("ai", 30, HOUR, "You have reached the hourly AI limit. Try again later")


def client_address(request: Request) -> str:
    """Return the address to limit by.

    X-Forwarded-For can be written by the visitor, so it is never used. A host
    whose proxy always overwrites one header can name it in CLIENT_IP_HEADER.
    """
    header = os.getenv("CLIENT_IP_HEADER", "").strip()
    supplied = request.headers.get(header, "").strip() if header else ""
    try:
        address = ipaddress.ip_address(supplied or (request.client.host if request.client else ""))
    except ValueError:
        return "unknown"
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        # One home or device normally controls a whole /64 network.
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


def _window(rule: RateLimit, identity: str) -> tuple[str, int]:
    bucket = int(time.time()) // rule.window_seconds
    digest = hmac.new(JWT_SECRET_KEY.encode(), identity.encode(), hashlib.sha256).hexdigest()
    return f"{rule.scope}:{digest}:{bucket}", (bucket + 1) * rule.window_seconds


def enforce(db: Session, rule: RateLimit, identity: str) -> None:
    """Count one attempt and refuse it when the window is already full.

    Counting happens before the work, so simultaneous requests cannot slip past.
    """
    key, ends_at = _window(rule, identity)
    statement = insert(RateLimitCounter).values(
        key=key, count=1, expires_at=datetime.fromtimestamp(ends_at, timezone.utc),
    )
    count = db.scalar(statement.on_conflict_do_update(
        index_elements=[RateLimitCounter.key], set_={"count": RateLimitCounter.count + 1},
    ).returning(RateLimitCounter.count))
    db.commit()

    if count == 1:
        expired = select(RateLimitCounter.key).where(
            RateLimitCounter.expires_at < datetime.now(timezone.utc)
        ).limit(200).with_for_update(skip_locked=True)
        db.execute(delete(RateLimitCounter).where(RateLimitCounter.key.in_(expired)))
        db.commit()

    if count > rule.limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=rule.message,
            headers={"Retry-After": str(max(1, ends_at - int(time.time())))},
        )


def forgive(db: Session, rule: RateLimit, identity: str) -> None:
    """Take back one counted attempt, so successful sign-ins do not use up the limit."""
    key, _ = _window(rule, identity)
    db.execute(update(RateLimitCounter).where(
        RateLimitCounter.key == key, RateLimitCounter.count > 0,
    ).values(count=RateLimitCounter.count - 1))
    db.commit()


def limit_registrations(request: Request, db: Session = Depends(get_db)) -> None:
    enforce(db, REGISTRATION, client_address(request))


def limit_uploads(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> None:
    enforce(db, UPLOADS, str(current_user.id))
