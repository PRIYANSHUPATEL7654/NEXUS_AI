"""Keys that let an outside app, such as an MCP client, use NEXUS's tools for one owner.

A key is a long random string shown once. NEXUS keeps only its SHA-256 hash, which is safe for a random key of this
length. A key has one scope: "read" runs read tools, "propose" also lets the app propose changes, which the owner
approves in NEXUS. A key never approves anything, expires within 90 days, can be revoked, and works only on /mcp.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import McpKey, User
from .rate_limits import HOUR, RateLimit, enforce


Scope = Literal["read", "propose"]
TOKEN_PREFIX = "nxk_"
MAX_DAYS = 90
MAX_ACTIVE_KEYS = 10
MCP_CALLS = RateLimit("mcp", 120, HOUR, "This key has reached its hourly limit. Try again later")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def create_key(db: Session, user: User, name: str, scope: Scope, days: int) -> tuple[McpKey, str]:
    if not 1 <= days <= MAX_DAYS:
        raise ValueError(f"A key lasts between 1 and {MAX_DAYS} days")
    token = new_token()
    key = McpKey(
        user_id=user.id, name=name, prefix=token[:12], token_hash=hash_token(token), scope=scope,
        expires_at=datetime.now(timezone.utc) + timedelta(days=days),
    )
    db.add(key)
    db.commit()
    db.refresh(key)
    return key, token


def active_keys(db: Session, user_id: int) -> list[McpKey]:
    now = datetime.now(timezone.utc)
    return list(db.scalars(select(McpKey).where(
        McpKey.user_id == user_id, McpKey.revoked_at.is_(None), McpKey.expires_at > now,
    )))


def _refused() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="This key is not valid, has expired or was revoked",
        headers={"WWW-Authenticate": "Bearer"},
    )


class KeyHolder:
    """The owner and key behind a request to /mcp."""

    def __init__(self, user: User, key: McpKey) -> None:
        self.user, self.key = user, key


def mcp_caller(request: Request, db: Session = Depends(get_db)) -> KeyHolder:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    token = token.strip()
    # A sign-in token never works here, and an MCP key never works anywhere else.
    if scheme.lower() != "bearer" or not token.startswith(TOKEN_PREFIX) or len(token) > 200:
        raise _refused()
    key = db.scalar(select(McpKey).where(McpKey.token_hash == hash_token(token)))
    now = datetime.now(timezone.utc)
    if key is None or key.revoked_at is not None or key.expires_at <= now:
        raise _refused()
    user = db.get(User, key.user_id)
    if user is None or not user.is_active:
        raise _refused()
    enforce(db, MCP_CALLS, f"key:{key.id}")
    key.last_used_at = now
    db.commit()
    return KeyHolder(user, key)


def needs_propose(holder: KeyHolder = Depends(mcp_caller)) -> KeyHolder:
    if holder.key.scope != "propose":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This key may only read. Create a key that may propose changes.")
    return holder
