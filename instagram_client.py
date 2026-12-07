"""Meta Graph API client for Instagram Messaging (conversations, messages, replies)."""

from typing import Any, Dict, Optional, Protocol

import httpx

from app.plugins.instagram_integration.config import InstagramConfig

GRAPH_BASE_URL = "https://graph.facebook.com"
TIMEOUT_SECONDS = 30.0


class InstagramApiError(Exception):
    """Raised when the Meta Graph API returns an error or cannot be reached."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class IInstagramClient(Protocol):
    def list_conversations(self, limit: int = 25, after: Optional[str] = None) -> Dict[str, Any]: ...
    def get_conversation_messages(
        self, conversation_id: str, limit: int = 25, after: Optional[str] = None
    ) -> Dict[str, Any]: ...
    def send_message(self, recipient_id: str, text: str) -> Dict[str, Any]: ...


class InstagramMessagingClient:
    """HTTP client for Instagram Messaging via Meta Graph API."""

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
        query["access_token"] = self._config.access_token
        url = self._url(path)

        try:
            if self._http_client is not None:
                response = self._http_client.request(method, url, params=query, json=json_body, timeout=self._timeout)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    response = client.request(method, url, params=query, json=json_body)
        except httpx.HTTPError as exc:
            raise InstagramApiError(f"Network error contacting Meta Graph API: {exc}", status_code=502) from exc

        try:
            payload = response.json()
        except ValueError:
            payload = {}

        if response.status_code >= 400 or "error" in payload:
            err = payload.get("error") if isinstance(payload, dict) else None
            msg = err.get("message") if isinstance(err, dict) else None
            raise InstagramApiError(
                msg or f"Meta Graph API error (HTTP {response.status_code})",
                status_code=response.status_code if 400 <= response.status_code < 500 else 502,
            )

        return payload if isinstance(payload, dict) else {}

    def list_conversations(self, limit: int = 25, after: Optional[str] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "platform": "instagram",
            "fields": "id,updated_time,participants,messages.limit(1){id,message,from,to,created_time}",
            "limit": max(1, min(limit, 50)),
        }
        if after:
            params["after"] = after
        return self._request("GET", f"{self._config.account_id}/conversations", params=params)

    def get_conversation_messages(
        self, conversation_id: str, limit: int = 25, after: Optional[str] = None
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "fields": "id,message,from,to,created_time,attachments",
            "limit": max(1, min(limit, 50)),
        }
        if after:
            params["after"] = after
        return self._request("GET", f"{conversation_id}/messages", params=params)

    def send_message(self, recipient_id: str, text: str) -> Dict[str, Any]:
        body = {
            "recipient": {"id": recipient_id},
            "message": {"text": text},
            "messaging_type": "RESPONSE",
        }
        return self._request("POST", f"{self._config.account_id}/messages", json_body=body)
