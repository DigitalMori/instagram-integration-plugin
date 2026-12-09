"""Plugin configuration read from store ``extra_settings`` (SRP: parsing only, no I/O)."""

from dataclasses import dataclass
from typing import Any, Mapping

from app.core.security import decrypt_field

ACCOUNT_ID_KEY = "instagram_account_id"
PAGE_ID_KEY = "instagram_page_id"
ACCESS_TOKEN_KEY = "instagram_access_token"  # "access_token" in key: stored encrypted and masked by core
GRAPH_VERSION_KEY = "instagram_graph_version"
WEBHOOK_VERIFY_TOKEN_KEY = "instagram_webhook_verify_secret"  # "secret" in key: stored encrypted and masked by core
APP_SECRET_KEY = "instagram_app_secret"
AUTO_REPLY_ENABLED_KEY = "instagram_auto_reply_enabled"
AUTO_REPLY_MESSAGE_KEY = "instagram_auto_reply_message"

DEFAULT_GRAPH_VERSION = "v24.0"


def _clean_version(value: Any) -> str:
    text = str(value or "").strip()
    if len(text) > 1 and text[0] == "v" and text[1:].replace(".", "", 1).isdigit():
        return text
    return DEFAULT_GRAPH_VERSION


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def clean_account_id(value: Any) -> str:
    text = str(value or "").strip()
    return text if text.isdigit() and 5 <= len(text) <= 30 else ""


@dataclass(frozen=True)
class InstagramConfig:
    account_id: str = ""
    page_id: str = ""
    access_token: str = ""
    graph_version: str = DEFAULT_GRAPH_VERSION
    webhook_verify_token: str = ""
    app_secret: str = ""
    auto_reply_enabled: bool = False
    auto_reply_message: str = ""

    @property
    def api_ready(self) -> bool:
        """True when both Instagram account ID and access token are configured."""
        return bool(self.account_id and self.access_token)

    @classmethod
    def from_settings(cls, extra: Mapping[str, Any]) -> "InstagramConfig":
        extra = extra or {}
        return cls(
            account_id=clean_account_id(extra.get(ACCOUNT_ID_KEY)),
            page_id=clean_account_id(extra.get(PAGE_ID_KEY)),
            access_token=(decrypt_field(extra.get(ACCESS_TOKEN_KEY) or "") or "").strip(),
            graph_version=_clean_version(extra.get(GRAPH_VERSION_KEY)),
            webhook_verify_token=(decrypt_field(extra.get(WEBHOOK_VERIFY_TOKEN_KEY) or "") or "").strip(),
            app_secret=(decrypt_field(extra.get(APP_SECRET_KEY) or "") or "").strip(),
            auto_reply_enabled=_as_bool(extra.get(AUTO_REPLY_ENABLED_KEY), default=False),
            auto_reply_message=str(extra.get(AUTO_REPLY_MESSAGE_KEY) or "").strip(),
        )
