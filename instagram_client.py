"""Meta Graph API client for Instagram (Messaging, Comments, Insights, Tags/Mentions)."""

import re
from typing import Any, Dict, List, Optional, Protocol

import httpx

from app.plugins.instagram_integration.config import InstagramConfig

GRAPH_BASE_URL = "https://graph.facebook.com"
TIMEOUT_SECONDS = 30.0
# Graph object IDs are a single path segment: no "/", ".", "?", "#" or "%".
_GRAPH_ID = re.compile(r"[A-Za-z0-9_=-]{1,512}")


class InstagramApiError(Exception):
    """Raised when the Meta Graph API returns an error or cannot be reached."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _graph_id(value: str) -> str:
    """Reject IDs that could redirect a request to another Graph API endpoint."""
    if not _GRAPH_ID.fullmatch(value or ""):
        raise InstagramApiError("Invalid Instagram object ID.", status_code=422)
    return value


class IInstagramClient(Protocol):
    def list_conversations(self, limit: int = 25, after: Optional[str] = None) -> Dict[str, Any]: ...
    def get_conversation_messages(
        self, conversation_id: str, limit: int = 25, after: Optional[str] = None
    ) -> Dict[str, Any]: ...
    def send_message(self, recipient_id: str, text: str) -> Dict[str, Any]: ...
    def list_media(self, limit: int = 20) -> Dict[str, Any]: ...
    def list_comments(self, media_id: str, limit: int = 50) -> Dict[str, Any]: ...
    def reply_to_comment(self, comment_id: str, message: str) -> Dict[str, Any]: ...
    def hide_comment(self, comment_id: str, hide: bool = True) -> Dict[str, Any]: ...
    def delete_comment(self, comment_id: str) -> Dict[str, Any]: ...
    def get_account_insights(self, metrics: List[str], period: str = "day") -> Dict[str, Any]: ...
    def get_media_insights(self, media_id: str, metrics: List[str]) -> Dict[str, Any]: ...
    def list_tags(self, limit: int = 25) -> Dict[str, Any]: ...


class InstagramMessagingClient:
    """HTTP client for Instagram Graph API."""

    def __init__(
        self,
        config: InstagramConfig,
        *,
        base_url: str = GRAPH_BASE_URL,
        timeout: float = TIMEOUT_SECONDS,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self._config = config
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._http_client = http_client

    def _url(self, path: str) -> str:
        return f"{self._base_url}/{self._config.graph_version}/{path.lstrip('/')}"

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        query = dict(params or {})
        # SECURITY: header, never the query string: URLs end up in HTTP client and proxy logs.
        headers = {"Authorization": f"Bearer {self._config.access_token}"}
        url = self._url(path)

        try:
            if self._http_client is not None:
                response = self._http_client.request(method, url, params=query, json=json_body, headers=headers, timeout=self._timeout)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    response = client.request(method, url, params=query, json=json_body, headers=headers)
        except httpx.HTTPError as exc:
            raise InstagramApiError("Network error contacting Meta Graph API.", status_code=502) from exc

        try:
            payload = response.json()
        except ValueError:
            payload = {}

        if response.status_code >= 400 or (isinstance(payload, dict) and "error" in payload):
            err = payload.get("error") if isinstance(payload, dict) else None
            msg = err.get("message") if isinstance(err, dict) else None
            raise InstagramApiError(
                msg or f"Meta Graph API error (HTTP {response.status_code})",
                # Meta's 400/401/403 are not the caller's: passed on, the backoffice would read them
                # as "plugin not configured" or as a problem with the user's own session.
                status_code=429 if response.status_code == 429 else 502,
            )

        return payload if isinstance(payload, dict) else {}

    # ---- Messaging ----
    def list_conversations(self, limit: int = 25, after: Optional[str] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "platform": "instagram",
            "fields": "id,updated_time,participants,messages.limit(1){id,message,from,to,created_time}",
            "limit": max(1, min(limit, 50)),
        }
        if after:
            params["after"] = after
        target_id = self._config.page_id or self._config.account_id
        return self._request("GET", f"{target_id}/conversations", params=params)

    def get_conversation_messages(
        self, conversation_id: str, limit: int = 25, after: Optional[str] = None
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "fields": "id,message,from,to,created_time,attachments",
            "limit": max(1, min(limit, 50)),
        }
        if after:
            params["after"] = after
        return self._request("GET", f"{_graph_id(conversation_id)}/messages", params=params)

    def send_message(self, recipient_id: str, text: str) -> Dict[str, Any]:
        body = {
            "recipient": {"id": recipient_id},
            "message": {"text": text},
            "messaging_type": "RESPONSE",
        }
        return self._request("POST", f"{self._config.account_id}/messages", json_body=body)

    # ---- Comments & Media ----
    def list_media(self, limit: int = 20) -> Dict[str, Any]:
        params = {
            "fields": "id,caption,media_type,media_url,permalink,timestamp,comments_count,like_count",
            "limit": max(1, min(limit, 50)),
        }
        return self._request("GET", f"{self._config.account_id}/media", params=params)

    def list_comments(self, media_id: str, limit: int = 50) -> Dict[str, Any]:
        params = {
            "fields": "id,text,username,timestamp,hidden,like_count,from",
            "limit": max(1, min(limit, 100)),
        }
        return self._request("GET", f"{_graph_id(media_id)}/comments", params=params)

    def reply_to_comment(self, comment_id: str, message: str) -> Dict[str, Any]:
        return self._request("POST", f"{_graph_id(comment_id)}/replies", params={"message": message})

    def hide_comment(self, comment_id: str, hide: bool = True) -> Dict[str, Any]:
        return self._request("POST", _graph_id(comment_id), params={"hide": str(hide).lower()})

    def delete_comment(self, comment_id: str) -> Dict[str, Any]:
        return self._request("DELETE", _graph_id(comment_id))

    # ---- Insights ----
    def get_account_insights(self, metrics: List[str], period: str = "day") -> Dict[str, Any]:
        params = {
            "metric": ",".join(metrics),
            "period": period,
            "metric_type": "total_value",
        }
        return self._request("GET", f"{self._config.account_id}/insights", params=params)

    def get_media_insights(self, media_id: str, metrics: List[str]) -> Dict[str, Any]:
        params = {"metric": ",".join(metrics)}
        return self._request("GET", f"{_graph_id(media_id)}/insights", params=params)

    # ---- Mentions & Tags ----
    def list_tags(self, limit: int = 10) -> Dict[str, Any]:
        params = {
            "fields": "id,caption,media_type,permalink,timestamp,username",
            "limit": max(1, min(limit, 10)),
        }
        return self._request("GET", f"{self._config.account_id}/tags", params=params)
