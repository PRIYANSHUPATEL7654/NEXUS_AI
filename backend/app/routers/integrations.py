"""Connections to outside apps, managed by the signed-in owner: MCP keys, their activity, and the calendar file."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..integration_schemas import McpCall, McpKeyCreate, McpKeyCreated, McpKeyRead
from ..models import IntelligenceRun, McpKey, User
from ..security import get_current_active_user
from ..services import calendar_file, mcp_keys


router = APIRouter(prefix="/integrations", tags=["Integrations"])


@router.get("/mcp-keys", response_model=list[McpKeyRead])
def list_keys(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """The owner's keys, newest first, including revoked and expired ones. The keys themselves are never shown again."""
    return list(db.scalars(select(McpKey).where(McpKey.user_id == current_user.id).order_by(McpKey.id.desc())))


@router.post("/mcp-keys", response_model=McpKeyCreated, status_code=status.HTTP_201_CREATED)
def create_key(payload: McpKeyCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    if len(mcp_keys.active_keys(db, current_user.id)) >= mcp_keys.MAX_ACTIVE_KEYS:
        raise HTTPException(status_code=409, detail=f"You can have {mcp_keys.MAX_ACTIVE_KEYS} working keys. Revoke one first.")
    key, token = mcp_keys.create_key(db, current_user, payload.name, payload.scope, payload.days)
    return McpKeyCreated(**McpKeyRead.model_validate(key).model_dump(), token=token)


@router.post("/mcp-keys/{key_id}/revoke", response_model=McpKeyRead)
def revoke_key(key_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Stop a key at once. It stays listed, so the activity log still says which key did what."""
    key = db.scalar(select(McpKey).where(McpKey.id == key_id, McpKey.user_id == current_user.id))
    if key is None:
        raise HTTPException(status_code=404, detail="Key not found")
    if key.revoked_at is None:
        key.revoked_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(key)
    return key


@router.get("/mcp-activity", response_model=list[McpCall])
def mcp_activity(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    """What outside apps did with the owner's keys, newest first: every tool run and proposal, and refusals."""
    runs = db.scalars(select(IntelligenceRun).where(
        IntelligenceRun.user_id == current_user.id, IntelligenceRun.operation.in_(("mcp", "mcp_propose")),
    ).order_by(IntelligenceRun.id.desc()).limit(limit))
    return [McpCall(
        id=run.id, operation=run.operation, tool_name=run.tool_name, status=run.status,
        key_id=run.request_payload.get("key_id"), created_at=run.created_at,
    ) for run in runs]


@router.get("/calendar.ics")
def calendar(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Due dates, goals and planned study as a calendar file. Only titles and dates, no amounts or notes."""
    return Response(
        content=calendar_file.build(db, current_user), media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="nexus.ics"', "Cache-Control": "no-store"},
    )
