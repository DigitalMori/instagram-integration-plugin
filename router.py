"""HTTP adapter of the Instagram Integration plugin, mounted under /api/v1/plugins/instagram_integration."""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.permissions import require_permission
from app.db.session import get_db
from app.plugins.instagram_integration.instagram_client import InstagramApiError
from app.plugins.instagram_integration.service import (
    InstagramChatService,
    InstagramNotConfiguredError,
)

API_PREFIX = "/api/v1/plugins/instagram_integration"
MANAGE_PERMISSION = "instagram_integration:manage"

router = APIRouter(prefix=API_PREFIX, tags=["Instagram Integration"])
_service = InstagramChatService()


@router.get("/status", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def get_status(db: Session = Depends(get_db)) -> Dict[str, Any]:
    return _service.status(db)


@router.get("/conversations", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def list_conversations(
    limit: int = Query(25, ge=1, le=50),
    after: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    try:
        return _service.list_conversations(db, limit=limit, after=after)
    except InstagramNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get(
    "/conversations/{conversation_id}/messages",
    dependencies=[Depends(require_permission(MANAGE_PERMISSION))],
)
def get_conversation_messages(
    conversation_id: str,
    limit: int = Query(25, ge=1, le=50),
    after: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    try:
        return _service.get_messages(db, conversation_id, limit=limit, after=after)
    except InstagramNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post(
    "/conversations/{conversation_id}/reply",
    dependencies=[Depends(require_permission(MANAGE_PERMISSION))],
)
def reply_to_conversation(
    conversation_id: str,
    payload: Dict[str, Any] = Body(...),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    recipient_id = str(payload.get("recipient_id") or "").strip()
    text = str(payload.get("text") or "").strip()
    try:
        result = _service.send_reply(db, recipient_id=recipient_id, text=text)
        return {"ok": True, "conversation_id": conversation_id, "result": result}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except InstagramNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
