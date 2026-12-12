"""Message-level option, deletion and retry endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.realtime.hub import manager
from app.routes.deps import require_admin
from app.models import Message
from app.schemas.common import Data
from app.schemas.message import MessageChooseRequest, MessageOut
from app.services import bridge_service, message_service

router = APIRouter(prefix="/api/messages", tags=["messages"], dependencies=[Depends(require_admin)])


def _out(message: Message) -> dict:
    """Serialize a message through its response DTO."""
    return MessageOut.model_validate(message).model_dump(mode="json")


@router.post("/{message_id}/choose", response_model=Data[MessageOut])
async def choose_message_option(
    message_id: int, payload: MessageChooseRequest, db: Session = Depends(get_db)
) -> dict:
    """Select one option and route a single directed reply to its agent."""
    updated, reply, result = message_service.choose_option(db, message_id, payload)
    await manager.broadcast(updated.channel_id, "message.updated", _out(updated))
    await bridge_service.broadcast_message_result(db, reply, result)
    return {"data": _out(updated)}


@router.delete("/{message_id}", response_model=Data[dict])
async def delete_message(message_id: int, db: Session = Depends(get_db)) -> dict:
    """Delete one message and notify everyone viewing the channel."""
    deleted_id, channel_id = message_service.delete_message(db, message_id)
    await manager.broadcast(channel_id, "message.deleted", {"id": deleted_id, "channel_id": channel_id})
    return {"data": {"id": deleted_id, "channel_id": channel_id}}
