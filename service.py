"""Application service for Instagram conversations and replies (DIP: depends on gateway & client factory)."""

from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session

from app.plugins.instagram_integration.config import InstagramConfig
from app.plugins.instagram_integration.core_adapter import CoreInstagramGateway
from app.plugins.instagram_integration.instagram_client import (
    IInstagramClient,
    InstagramMessagingClient,
)


class InstagramNotConfiguredError(Exception):
    """Raised when Instagram credentials are missing from plugin settings."""


class InstagramChatService:
    """Coordinates reading config and calling the Instagram Messaging client."""

    def __init__(
        self,
        gateway: Optional[CoreInstagramGateway] = None,
        client_factory: Optional[Callable[[InstagramConfig], IInstagramClient]] = None,
    ) -> None:
        self._gateway = gateway or CoreInstagramGateway()
        self._client_factory = client_factory or (lambda cfg: InstagramMessagingClient(cfg))

    def status(self, session: Session) -> Dict[str, Any]:
        cfg = self._gateway.config(session)
        return {
            "configured": cfg.api_ready,
            "account_id": cfg.account_id,
            "graph_version": cfg.graph_version,
        }

    def _client(self, session: Session) -> tuple[InstagramConfig, IInstagramClient]:
        cfg = self._gateway.config(session)
        if not cfg.api_ready:
            raise InstagramNotConfiguredError(
                "Instagram Integration is not configured. Set Account ID and Access Token in plugin settings."
            )
        return cfg, self._client_factory(cfg)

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
        messages.reverse()  # chronological order for chat UI
        paging = (raw.get("paging") or {}).get("cursors") or {}
        return {"messages": messages, "next_cursor": paging.get("after")}

    def send_reply(self, session: Session, *, recipient_id: str, text: str) -> Dict[str, Any]:
        clean_text = (text or "").strip()
        if not clean_text:
            raise ValueError("Reply text cannot be empty.")
        if not (recipient_id or "").strip():
            raise ValueError("Recipient ID is required.")
        _, client = self._client(session)
        return client.send_message(recipient_id.strip(), clean_text)
