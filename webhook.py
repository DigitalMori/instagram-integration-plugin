"""Instagram Webhook verification, signature check, event parsing, and auto-reply."""

import hashlib
import hmac
from typing import Any, Dict, List


def verify_webhook_challenge(mode: str, token: str, challenge: str, expected_token: str) -> str:
    """Validate Meta's hub.mode / hub.verify_token challenge and return hub.challenge."""
    if not expected_token:
        raise PermissionError("Webhook verify token is not configured.")
    if mode != "subscribe" or not hmac.compare_digest((token or "").encode("utf-8"), expected_token.encode("utf-8")):
        raise PermissionError("Invalid webhook verification token.")
    return challenge


def verify_signature(payload_bytes: bytes, signature_header: str, app_secret: str) -> bool:
    """Verify X-Hub-Signature-256. Fails closed: without an app secret nothing can be authenticated."""
    if not app_secret:
        return False
    if not signature_header or not signature_header.startswith("sha256=") or not signature_header.isascii():
        return False
    expected = "sha256=" + hmac.new(
        app_secret.encode("utf-8"),
        payload_bytes,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(signature_header, expected)


def parse_webhook_events(payload: Dict[str, Any], account_id: str = "") -> List[Dict[str, Any]]:
    """Extract normalized DM, comment, and mention events from a Meta webhook payload."""
    events: List[Dict[str, Any]] = []
    if not isinstance(payload, dict):
        return events
    for entry in payload.get("entry") or []:
        # Direct messages (messaging[])
        for msg_event in entry.get("messaging") or []:
            sender_id = str((msg_event.get("sender") or {}).get("id") or "")
            message = msg_event.get("message") or {}
            if not sender_id or sender_id == account_id or message.get("is_echo"):
                continue
            events.append(
                {
                    "type": "message",
                    "sender_id": sender_id,
                    "text": message.get("text") or "",
                    "message_id": message.get("mid") or "",
                }
            )

        # Comments and mentions (changes[])
        for change in entry.get("changes") or []:
            field = change.get("field")
            value = change.get("value") or {}
            if field == "comments":
                sender = value.get("from") or {}
                sender_id = str(sender.get("id") or "")
                if sender_id and sender_id == account_id:
                    continue
                events.append(
                    {
                        "type": "comment",
                        "comment_id": str(value.get("id") or ""),
                        "media_id": str((value.get("media") or {}).get("id") or ""),
                        "sender_id": sender_id,
                        "username": sender.get("username") or "",
                        "text": value.get("text") or "",
                    }
                )
            elif field == "mentions":
                events.append(
                    {
                        "type": "mention",
                        "media_id": str(value.get("media_id") or ""),
                        "comment_id": str(value.get("comment_id") or ""),
                    }
                )
    return events
