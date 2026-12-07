"""Application service for Instagram (Chats, Comments, Insights, Tags/Mentions, Webhooks)."""

import logging
import threading
from collections import OrderedDict
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session

from app.plugins.instagram_integration.config import InstagramConfig
from app.plugins.instagram_integration.core_adapter import CoreInstagramGateway
from app.plugins.instagram_integration.instagram_client import (
    IInstagramClient,
    InstagramApiError,
    InstagramMessagingClient,
)
from app.plugins.instagram_integration.webhook import (
    parse_webhook_events,
    verify_signature,
    verify_webhook_challenge,
)

DEFAULT_ACCOUNT_METRICS = ["impressions", "reach", "profile_views"]
DEFAULT_MEDIA_METRICS = ["impressions", "reach", "saved", "shares"]
MAX_REMEMBERED_EVENTS = 10_000
MAX_MESSAGE_LENGTH = 1000
MAX_COMMENT_LENGTH = 2200

logger = logging.getLogger(__name__)


class RecentEvents:
    """Bounded, thread-safe memory of handled webhook event IDs (per process, lost on restart)."""

    def __init__(self, capacity: int = MAX_REMEMBERED_EVENTS) -> None:
        self._capacity = capacity
        self._ids: "OrderedDict[str, None]" = OrderedDict()
        self._lock = threading.Lock()

    def claim(self, event_id: str) -> bool:
        """True the first time an ID is seen."""
        with self._lock:
            if event_id in self._ids:
                return False
            self._ids[event_id] = None
            if len(self._ids) > self._capacity:
                self._ids.popitem(last=False)
            return True


class InstagramNotConfiguredError(Exception):
    """Raised when Instagram credentials are missing from plugin settings."""


class InstagramChatService:
    """Coordinates reading config and calling the Instagram Graph API client."""

    def __init__(
        self,
        gateway: Optional[CoreInstagramGateway] = None,
        client_factory: Optional[Callable[[InstagramConfig], IInstagramClient]] = None,
    ) -> None:
        self._gateway = gateway or CoreInstagramGateway()
        self._client_factory = client_factory or (lambda cfg: InstagramMessagingClient(cfg))
        self._handled = RecentEvents()

    def status(self, session: Session) -> Dict[str, Any]:
        cfg = self._gateway.config(session)
        return {
            "configured": cfg.api_ready,
            "account_id": cfg.account_id,
            "graph_version": cfg.graph_version,
            "auto_reply_enabled": cfg.auto_reply_enabled,
        }

    def _client(self, session: Session) -> tuple[InstagramConfig, IInstagramClient]:
        cfg = self._gateway.config(session)
        if not cfg.api_ready:
            raise InstagramNotConfiguredError(
                "Instagram Integration is not configured. Set Account ID and Access Token in plugin settings."
            )
        return cfg, self._client_factory(cfg)

    # ---- Messaging ----
    def list_conversations(
        self, session: Session, *, limit: int = 25, after: Optional[str] = None
    ) -> Dict[str, Any]:
        cfg, client = self._client(session)
        raw = client.list_conversations(limit=limit, after=after)
        conversations: List[Dict[str, Any]] = []
        for item in raw.get("data", []):
            participants = (item.get("participants") or {}).get("data") or []
            other = next(
                (p for p in participants if str(p.get("id", "")) != cfg.account_id),
                participants[0] if participants else {},
            )
            msgs = (item.get("messages") or {}).get("data") or []
            last_msg = msgs[0] if msgs else {}
            conversations.append(
                {
                    "id": item.get("id", ""),
                    "updated_time": item.get("updated_time", ""),
                    "participant": {
                        "id": other.get("id", ""),
                        "username": other.get("username") or other.get("name") or other.get("id", ""),
                    },
                    "last_message": {
                        "id": last_msg.get("id", ""),
                        "text": last_msg.get("message", ""),
                        "created_time": last_msg.get("created_time", ""),
                    },
                }
            )
        paging = (raw.get("paging") or {}).get("cursors") or {}
        return {"conversations": conversations, "next_cursor": paging.get("after")}

    def get_messages(
        self, session: Session, conversation_id: str, *, limit: int = 25, after: Optional[str] = None
    ) -> Dict[str, Any]:
        cfg, client = self._client(session)
        raw = client.get_conversation_messages(conversation_id, limit=limit, after=after)
        messages: List[Dict[str, Any]] = []
        for msg in raw.get("data", []):
            sender = msg.get("from") or {}
            is_outbound = str(sender.get("id", "")) == cfg.account_id
            messages.append(
                {
                    "id": msg.get("id", ""),
                    "text": msg.get("message", ""),
                    "created_time": msg.get("created_time", ""),
                    "sender_id": sender.get("id", ""),
                    "sender_name": sender.get("username") or sender.get("name") or sender.get("id", ""),
                    "direction": "outbound" if is_outbound else "inbound",
                    "attachments": (msg.get("attachments") or {}).get("data") or [],
                }
            )
        messages.reverse()
        paging = (raw.get("paging") or {}).get("cursors") or {}
        return {"messages": messages, "next_cursor": paging.get("after")}

    def send_reply(self, session: Session, *, recipient_id: str, text: str) -> Dict[str, Any]:
        clean_text = (text or "").strip()
        if not clean_text:
            raise ValueError("Reply text cannot be empty.")
        if not (recipient_id or "").strip():
            raise ValueError("Recipient ID is required.")
        if len(clean_text) > MAX_MESSAGE_LENGTH:
            raise ValueError("Reply text is too long.")
        _, client = self._client(session)
        return client.send_message(recipient_id.strip(), clean_text)

    # ---- Comments & Media ----
    def list_media(self, session: Session, *, limit: int = 20) -> Dict[str, Any]:
        _, client = self._client(session)
        raw = client.list_media(limit=limit)
        return {"media": raw.get("data", [])}

    def list_comments(self, session: Session, media_id: str, *, limit: int = 50) -> Dict[str, Any]:
        _, client = self._client(session)
        raw = client.list_comments(media_id, limit=limit)
        return {"comments": raw.get("data", [])}

    def reply_to_comment(self, session: Session, *, comment_id: str, message: str) -> Dict[str, Any]:
        clean = (message or "").strip()
        if not clean:
            raise ValueError("Comment reply cannot be empty.")
        if len(clean) > MAX_COMMENT_LENGTH:
            raise ValueError("Comment reply is too long.")
        _, client = self._client(session)
        return client.reply_to_comment(comment_id, clean)

    def hide_comment(self, session: Session, *, comment_id: str, hide: bool = True) -> Dict[str, Any]:
        _, client = self._client(session)
        return client.hide_comment(comment_id, hide=hide)

    def delete_comment(self, session: Session, *, comment_id: str) -> Dict[str, Any]:
        _, client = self._client(session)
        return client.delete_comment(comment_id)

    # ---- Insights ----
    def get_account_insights(
        self, session: Session, *, metrics: Optional[List[str]] = None, period: str = "day"
    ) -> Dict[str, Any]:
        _, client = self._client(session)
        raw = client.get_account_insights(metrics or DEFAULT_ACCOUNT_METRICS, period=period)
        return {"insights": raw.get("data", [])}

    def get_media_insights(
        self, session: Session, media_id: str, *, metrics: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        _, client = self._client(session)
        raw = client.get_media_insights(media_id, metrics or DEFAULT_MEDIA_METRICS)
        return {"insights": raw.get("data", [])}

    # ---- Mentions & Tags ----
    def list_tags(self, session: Session, *, limit: int = 25) -> Dict[str, Any]:
        _, client = self._client(session)
        raw = client.list_tags(limit=limit)
        return {"tags": raw.get("data", [])}

    # ---- Webhooks & Auto-reply ----
    def verify_webhook(self, session: Session, *, mode: str, token: str, challenge: str) -> str:
        cfg = self._gateway.config(session)
        return verify_webhook_challenge(mode, token, challenge, cfg.webhook_verify_token)

    def handle_webhook(
        self, session: Session, *, raw_body: bytes, signature: str, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        cfg = self._gateway.config(session)
        if not verify_signature(raw_body, signature, cfg.app_secret):
            raise PermissionError("Invalid X-Hub-Signature-256 header.")

        events = parse_webhook_events(payload, account_id=cfg.account_id)
        auto_replies = 0
        if cfg.api_ready and cfg.auto_reply_enabled and cfg.auto_reply_message:
            client = self._client_factory(cfg)
            for ev in events:
                if ev["type"] == "message" and ev.get("sender_id"):
                    send, target, event_id = client.send_message, ev["sender_id"], ev.get("message_id")
                elif ev["type"] == "comment" and ev.get("comment_id"):
                    send, target, event_id = client.reply_to_comment, ev["comment_id"], ev["comment_id"]
                else:
                    continue
                # Meta redelivers events: claim before sending, so a reply goes out at most once.
                if event_id and not self._handled.claim(f"{ev['type']}:{event_id}"):
                    continue
                try:
                    send(target, cfg.auto_reply_message)
                    auto_replies += 1
                except InstagramApiError as exc:
                    # A non-2xx answer would make Meta redeliver the whole batch.
                    logger.warning("Instagram auto-reply failed: %s", exc)

        return {"received": len(events), "auto_replies": auto_replies, "events": events}
