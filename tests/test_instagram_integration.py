from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest

from app.plugins.instagram_integration.config import (
    ACCESS_TOKEN_KEY,
    ACCOUNT_ID_KEY,
    GRAPH_VERSION_KEY,
    InstagramConfig,
)
from app.plugins.instagram_integration.instagram_client import (
    InstagramApiError,
    InstagramMessagingClient,
)
from app.plugins.instagram_integration.plugin import InstagramIntegrationPlugin
from app.plugins.instagram_integration.service import (
    InstagramChatService,
    InstagramNotConfiguredError,
)


def test_config_from_settings_valid():
    cfg = InstagramConfig.from_settings(
        {
            ACCOUNT_ID_KEY: "17841400008460056",
            ACCESS_TOKEN_KEY: "IGQVJ_test_token",
            GRAPH_VERSION_KEY: "v23.0",
        }
    )
    assert cfg.account_id == "17841400008460056"
    assert cfg.access_token == "IGQVJ_test_token"
    assert cfg.graph_version == "v23.0"
    assert cfg.api_ready is True


def test_config_from_settings_invalid_account_id():
    cfg = InstagramConfig.from_settings({ACCOUNT_ID_KEY: "abc", ACCESS_TOKEN_KEY: "tok"})
    assert cfg.account_id == ""
    assert cfg.api_ready is False


def test_client_list_conversations_and_send_message():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and "/conversations" in request.url.path:
            return httpx.Response(200, json={"data": [{"id": "conv_1"}]})
        if request.method == "POST" and "/messages" in request.url.path:
            return httpx.Response(200, json={"recipient_id": "user_2", "message_id": "mid_1"})
        return httpx.Response(404, json={"error": {"message": "Not found"}})

    transport = httpx.MockTransport(handler)
    cfg = InstagramConfig(account_id="17841400008460056", access_token="tok", graph_version="v24.0")
    with httpx.Client(transport=transport) as http_client:
        client = InstagramMessagingClient(cfg, http_client=http_client)
        convs = client.list_conversations()
        assert convs["data"][0]["id"] == "conv_1"
        sent = client.send_message("user_2", "Ciao!")
        assert sent["message_id"] == "mid_1"


def test_client_raises_on_graph_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "Invalid OAuth access token"}})

    transport = httpx.MockTransport(handler)
    cfg = InstagramConfig(account_id="17841400008460056", access_token="bad", graph_version="v24.0")
    with httpx.Client(transport=transport) as http_client:
        client = InstagramMessagingClient(cfg, http_client=http_client)
        with pytest.raises(InstagramApiError, match="Invalid OAuth access token"):
            client.list_conversations()


def test_service_raises_when_not_configured():
    gateway = MagicMock()
    gateway.config.return_value = InstagramConfig()
    service = InstagramChatService(gateway=gateway)
    with pytest.raises(InstagramNotConfiguredError):
        service.list_conversations(MagicMock())


def test_service_normalizes_conversations_and_messages():
    gateway = MagicMock()
    gateway.config.return_value = InstagramConfig(
        account_id="17841400008460056", access_token="tok", graph_version="v24.0"
    )
    fake_client = MagicMock()
    fake_client.list_conversations.return_value = {
        "data": [
            {
                "id": "conv_1",
                "updated_time": "2026-12-07T10:00:00+0000",
                "participants": {
                    "data": [
                        {"id": "17841400008460056", "username": "myshop"},
                        {"id": "999", "username": "mario_rossi"},
                    ]
                },
                "messages": {
                    "data": [{"id": "m1", "message": "Ciao, è disponibile?", "created_time": "2026-12-07T10:00:00+0000"}]
                },
            }
        ],
        "paging": {"cursors": {"after": "cur_2"}},
    }
    fake_client.get_conversation_messages.return_value = {
        "data": [
            {"id": "m2", "message": "Sì!", "from": {"id": "17841400008460056", "username": "myshop"}},
            {"id": "m1", "message": "Ciao, è disponibile?", "from": {"id": "999", "username": "mario_rossi"}},
        ]
    }
    service = InstagramChatService(gateway=gateway, client_factory=lambda _cfg: fake_client)

    convs = service.list_conversations(MagicMock())
    assert convs["conversations"][0]["participant"]["username"] == "mario_rossi"
    assert convs["next_cursor"] == "cur_2"

    msgs = service.get_messages(MagicMock(), "conv_1")
    assert [m["direction"] for m in msgs["messages"]] == ["inbound", "outbound"]


def test_plugin_contract():
    plugin = InstagramIntegrationPlugin()
    assert plugin.id == "instagram_integration"
    assert plugin.get_api_router() is not None
    assert len(plugin.get_permissions()) == 1
    assert len(plugin.get_navigation_items()) == 1
    assert len(plugin.get_backoffice_pages()) == 1
    assert len(plugin.get_extra_settings_schema()) == 3
