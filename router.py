"""HTTP adapter of the Instagram Integration plugin, mounted under /api/v1/plugins/instagram_integration."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.permissions import require_permission
from app.db.session import get_db
from app.plugins.instagram_integration.instagram_client import InstagramApiError
from app.plugins.instagram_integration.service import (
    InstagramChatService,
    InstagramNotConfiguredError,
)

API_PREFIX = "/instagram_integration"
MANAGE_PERMISSION = "instagram_integration:manage"
MAX_WEBHOOK_BODY_BYTES = 1024 * 1024  # Meta batches are small; the body is read before the signature is checked

router = APIRouter(prefix=API_PREFIX, tags=["Instagram Integration"])
_service = InstagramChatService()


@router.get("/status", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def get_status(db: Session = Depends(get_db)) -> Dict[str, Any]:
    return _service.status(db)


# ---- Messaging ----
@router.get("/conversations", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def list_conversations(
    limit: int = Query(25, ge=1, le=50),
    after: Optional[str] = Query(None, max_length=1024),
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
    after: Optional[str] = Query(None, max_length=1024),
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


# ---- Comments & Media ----
@router.get("/media", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def list_media(limit: int = Query(20, ge=1, le=50), db: Session = Depends(get_db)) -> Dict[str, Any]:
    try:
        return _service.list_media(db, limit=limit)
    except InstagramNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/media/{media_id}/comments", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def list_comments(media_id: str, limit: int = Query(50, ge=1, le=100), db: Session = Depends(get_db)) -> Dict[str, Any]:
    try:
        return _service.list_comments(db, media_id, limit=limit)
    except InstagramNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/comments/{comment_id}/reply", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def reply_to_comment(
    comment_id: str, payload: Dict[str, Any] = Body(...), db: Session = Depends(get_db)
) -> Dict[str, Any]:
    message = str(payload.get("message") or "").strip()
    try:
        result = _service.reply_to_comment(db, comment_id=comment_id, message=message)
        return {"ok": True, "result": result}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except InstagramNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/comments/{comment_id}/hide", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def hide_comment(
    comment_id: str, payload: Dict[str, Any] = Body(default={}), db: Session = Depends(get_db)
) -> Dict[str, Any]:
    hide = payload.get("hide", True)
    if not isinstance(hide, bool):  # bool("false") is True
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="'hide' must be a boolean.")
    try:
        return {"ok": True, "result": _service.hide_comment(db, comment_id=comment_id, hide=hide)}
    except InstagramNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.delete("/comments/{comment_id}", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def delete_comment(comment_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    try:
        return {"ok": True, "result": _service.delete_comment(db, comment_id=comment_id)}
    except InstagramNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# ---- Insights ----
@router.get("/insights", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def get_account_insights(
    period: str = Query("day", pattern="^[a-z0-9_]{1,20}$"),
    metrics: Optional[List[str]] = Query(None, max_length=20),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    try:
        return _service.get_account_insights(db, metrics=metrics, period=period)
    except InstagramNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/media/{media_id}/insights", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def get_media_insights(
    media_id: str,
    metrics: Optional[List[str]] = Query(None, max_length=20),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    try:
        return _service.get_media_insights(db, media_id, metrics=metrics)
    except InstagramNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# ---- Mentions & Tags ----
@router.get("/tags", dependencies=[Depends(require_permission(MANAGE_PERMISSION))])
def list_tags(limit: int = Query(25, ge=1, le=50), db: Session = Depends(get_db)) -> Dict[str, Any]:
    try:
        return _service.list_tags(db, limit=limit)
    except InstagramNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InstagramApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# ---- Webhooks (public endpoints verified by Meta token / HMAC signature) ----
@router.get("/webhook")
def verify_webhook(
    hub_mode: str = Query("", alias="hub.mode"),
    hub_verify_token: str = Query("", alias="hub.verify_token"),
    hub_challenge: str = Query("", alias="hub.challenge"),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    try:
        challenge = _service.verify_webhook(db, mode=hub_mode, token=hub_verify_token, challenge=hub_challenge)
        return PlainTextResponse(content=challenge)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Webhook verification failed.") from exc


@router.post("/webhook")
async def receive_webhook(
    request: Request,
    x_hub_signature_256: str = Header("", alias="X-Hub-Signature-256"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_WEBHOOK_BODY_BYTES:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Webhook payload exceeds maximum allowed size.")
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > MAX_WEBHOOK_BODY_BYTES:
            raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Webhook payload exceeds maximum allowed size.")
    raw_body = bytes(chunks)
    try:
        # The service does blocking I/O (database, Graph API): keep it off the event loop.
        return await run_in_threadpool(
            _service.handle_webhook, db, raw_body=raw_body, signature=x_hub_signature_256
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Webhook verification failed.") from exc
