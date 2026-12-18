"""Conversations with the assistant and the memory it keeps. Everything here belongs to one owner and only they see it."""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..ai import assistant, gateway, tools
from ..assistant_schemas import (
    ActionDecision, ActionRead, ConversationCreate, ConversationRead, ConversationSummary, ConversationUpdate, MemoryCreate, MemoryRead,
    MessageCreate, ToolDescriptor, ToolRun,
)
from ..database import get_db
from ..models import AssistantAction, Conversation, ConversationMessage, MemoryEntry, User
from ..security import get_current_active_user
from .ai import AIJobResponse


router = APIRouter(prefix="/assistant", tags=["Assistant"])
MAX_MEMORY = assistant.MAX_MEMORY
NEW_TITLE = "New conversation"


def owned_conversation(conversation_id: int, user_id: int, db: Session) -> Conversation:
    conversation = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id))
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


def owned_memory(entry_id: int, user_id: int, db: Session) -> MemoryEntry:
    entry = db.scalar(select(MemoryEntry).where(MemoryEntry.id == entry_id, MemoryEntry.user_id == user_id))
    if entry is None:
        raise HTTPException(status_code=404, detail="Memory entry not found")
    return entry


def _snippet(text: str, words: str, size: int = 120) -> str:
    start = max(0, text.lower().find(words.lower()) - size // 3)
    return ("…" if start else "") + text[start:start + size].strip() + ("…" if start + size < len(text) else "")


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    q: str = Query(default="", max_length=100), limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    """The owner's conversations, newest first. With q, only those whose title or messages contain those words."""
    words = " ".join(q.split())
    query = select(Conversation).where(Conversation.user_id == current_user.id)
    if words:
        pattern = "%" + words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        in_messages = select(ConversationMessage.conversation_id).where(
            ConversationMessage.user_id == current_user.id, ConversationMessage.content.ilike(pattern, escape="\\"),
        )
        query = query.where(or_(Conversation.title.ilike(pattern, escape="\\"), Conversation.id.in_(in_messages)))
    found = list(db.scalars(query.order_by(Conversation.updated_at.desc(), Conversation.id.desc()).limit(limit)))
    results = [ConversationSummary.model_validate(item) for item in found]
    if words:
        for item, conversation in zip(results, found):
            text = next((m.content for m in conversation.messages if words.lower() in m.content.lower()), None)
            item.match = _snippet(text, words) if text else None
    return results


@router.post("/conversations", response_model=ConversationRead, status_code=status.HTTP_201_CREATED)
def create_conversation(payload: ConversationCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    title = " ".join((payload.title or "").split()) or NEW_TITLE
    conversation = Conversation(user_id=current_user.id, title=title)
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


@router.get("/conversations/{conversation_id}", response_model=ConversationRead)
def read_conversation(conversation_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    return owned_conversation(conversation_id, current_user.id, db)


@router.patch("/conversations/{conversation_id}", response_model=ConversationRead)
def rename_conversation(
    conversation_id: int, payload: ConversationUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    conversation = owned_conversation(conversation_id, current_user.id, db)
    conversation.title = payload.title
    db.commit()
    db.refresh(conversation)
    return conversation


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Delete a conversation and its messages. Memory entries made in it stay, without the link."""
    db.delete(owned_conversation(conversation_id, current_user.id, db))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/conversations/{conversation_id}/messages", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def send_message(
    conversation_id: int, payload: MessageCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    """Save the owner's message and queue the reply. The reply is added to the conversation when it is ready."""
    conversation = owned_conversation(conversation_id, current_user.id, db)
    message = ConversationMessage(conversation_id=conversation.id, user_id=current_user.id, role="user", content=payload.message)
    db.add(message)
    if conversation.title == NEW_TITLE and not conversation.messages:
        conversation.title = payload.message if len(payload.message) <= 60 else payload.message[:57].rsplit(" ", 1)[0] + "…"
    conversation.updated_at = datetime.now(timezone.utc)
    db.flush()
    try:
        return gateway.submit(
            db, current_user, "assistant_message",
            {"conversation_id": conversation.id, "message_id": message.id, "message": payload.message},
            f"assistant:{current_user.id}:{message.id}",
        )
    except HTTPException:
        # AI is off, not allowed or over its limit: the message was not answered, so it is not kept either.
        db.rollback()
        db.execute(ConversationMessage.__table__.delete().where(ConversationMessage.id == message.id))
        db.commit()
        raise


@router.get("/memory", response_model=list[MemoryRead])
def list_memory(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    return list(db.scalars(select(MemoryEntry).where(MemoryEntry.user_id == current_user.id).order_by(MemoryEntry.id)))


@router.post("/memory", response_model=MemoryRead, status_code=status.HTTP_201_CREATED)
def add_memory(payload: MemoryCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    if assistant.is_sensitive(payload.text):
        raise HTTPException(status_code=422, detail=assistant.PRIVATE)
    count = db.scalar(select(func.count(MemoryEntry.id)).where(MemoryEntry.user_id == current_user.id))
    if count >= MAX_MEMORY:
        raise HTTPException(status_code=409, detail=assistant.FULL)
    entry = MemoryEntry(user_id=current_user.id, text=payload.text, status="active", source="user")
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.patch("/memory/{entry_id}", response_model=MemoryRead)
def update_memory(entry_id: int, payload: MemoryCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    entry = owned_memory(entry_id, current_user.id, db)
    if assistant.is_sensitive(payload.text):
        raise HTTPException(status_code=422, detail=assistant.PRIVATE)
    entry.text, entry.status, entry.updated_at = payload.text, "active", datetime.now(timezone.utc)
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/memory/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(entry_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    db.delete(owned_memory(entry_id, current_user.id, db))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/tools", response_model=list[ToolDescriptor])
def list_tools(current_user: User = Depends(get_current_active_user)):
    """Everything the assistant may do, with its input schema and whether it reads, writes or deletes."""
    del current_user
    return tools.describe()


@router.post("/tools/{tool_name}/run")
def run_tool(tool_name: str, payload: ToolRun, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Run one read tool on the owner's records. Tools that change records only run through an approved proposal."""
    try:
        return {"tool": tool_name, "result": jsonable_encoder(tools.run_read(db, current_user, tool_name, payload.parameters))}
    except tools.ToolError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def owned_action(action_id: int, user_id: int, db: Session) -> AssistantAction:
    action = db.scalar(select(AssistantAction).where(AssistantAction.id == action_id, AssistantAction.user_id == user_id).with_for_update())
    if action is None:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return action


@router.get("/actions", response_model=list[ActionRead])
def list_actions(
    conversation_id: int | None = None, source: Literal["mcp"] | None = None, limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    """Proposals and what became of them, newest first: the record of every change the assistant made.

    With source=mcp, only those that outside apps proposed through an MCP key.
    """
    query = select(AssistantAction).where(AssistantAction.user_id == current_user.id)
    if conversation_id is not None:
        query = query.where(AssistantAction.conversation_id == conversation_id)
    if source == "mcp":
        query = query.where(AssistantAction.mcp_key_id.is_not(None))
    return list(db.scalars(query.order_by(AssistantAction.id.desc()).limit(limit)))


@router.post("/actions/{action_id}/approve", response_model=ActionRead)
def approve_action(action_id: int, payload: ActionDecision, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    try:
        return tools.approve(db, current_user, owned_action(action_id, current_user.id, db), payload.confirm)
    except tools.ToolError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/actions/{action_id}/reject", response_model=ActionRead)
def reject_action(action_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    try:
        return tools.reject(db, current_user, owned_action(action_id, current_user.id, db))
    except tools.ToolError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
