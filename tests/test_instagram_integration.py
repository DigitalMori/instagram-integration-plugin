import hashlib
import hmac
from unittest.mock import MagicMock

import httpx
import pytest

from app.plugins.instagram_integration.config import (
    ACCESS_TOKEN_KEY,
    ACCOUNT_ID_KEY,
    AUTO_REPLY_ENABLED_KEY,
    AUTO_REPLY_MESSAGE_KEY,
    GRAPH_VERSION_KEY,
    WEBHOOK_VERIFY_TOKEN_KEY,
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
from app.plugins.instagram_integration.webhook import (
    parse_webhook_events,
    verify_signature,
    verify_webhook_challenge,
)


def test_config_from_settings_valid():
    cfg = InstagramConfig.from_settings(
        {
            ACCOUNT_ID_KEY: "17841400008460056",
            ACCESS_TOKEN_KEY: "IGQVJ_test_token",
            GRAPH_VERSION_KEY: "v23.0",
            WEBHOOK_VERIFY_TOKEN_KEY: "my_verify_tok",
            AUTO_REPLY_ENABLED_KEY: "true",
            AUTO_REPLY_MESSAGE_KEY: "Grazie per averci scritto!",
        }
    )
    assert cfg.account_id == "17841400008460056"
    assert cfg.access_token == "IGQVJ_test_token"
    assert cfg.graph_version == "v23.0"
    assert cfg.webhook_verify_token == "my_verify_tok"
    assert cfg.auto_reply_enabled is True
    assert cfg.auto_reply_message == "Grazie per averci scritto!"
    assert cfg.api_ready is True


def test_config_from_settings_invalid_account_id():
    cfg = InstagramConfig.from_settings({ACCOUNT_ID_KEY: "abc", ACCESS_TOKEN_KEY: "tok"})
    assert cfg.account_id == ""
    assert cfg.api_ready is False


def test_client_messaging_comments_insights_and_tags():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith("/conversations"):
            return httpx.Response(200, json={"data": [{"id": "conv_1"}]})
        if request.method == "POST" and path.endswith("/messages"):
            return httpx.Response(200, json={"recipient_id": "user_2", "message_id": "mid_1"})
        if request.method == "GET" and path.endswith("/media"):
            return httpx.Response(200, json={"data": [{"id": "med_1", "caption": "Nuovo prodotto"}]})
        if request.method == "GET" and path.endswith("/comments"):
            return httpx.Response(200, json={"data": [{"id": "com_1", "text": "Prezzo?"}]})
        if request.method == "POST" and path.endswith("/replies"):
            return httpx.Response(200, json={"id": "com_2"})
        if request.method == "POST" and path.endswith("/com_1"):
            return httpx.Response(200, json={"success": True})
        if request.method == "DELETE" and path.endswith("/com_1"):
            return httpx.Response(200, json={"success": True})
        if request.method == "GET" and path.endswith("/insights"):
            return httpx.Response(200, json={"data": [{"name": "reach", "values": [{"value": 120}]}]})
        if request.method == "GET" and path.endswith("/tags"):
            return httpx.Response(200, json={"data": [{"id": "tag_1", "username": "fan"}]})
        return httpx.Response(404, json={"error": {"message": "Not found"}})

    transport = httpx.MockTransport(handler)
    cfg = InstagramConfig(account_id="17841400008460056", access_token="tok", graph_version="v24.0")
    with httpx.Client(transport=transport) as http_client:
        client = InstagramMessagingClient(cfg, http_client=http_client)
        assert client.list_conversations()["data"][0]["id"] == "conv_1"
        assert client.send_message("user_2", "Ciao!")["message_id"] == "mid_1"
        assert client.list_media()["data"][0]["id"] == "med_1"
        assert client.list_comments("med_1")["data"][0]["id"] == "com_1"
        assert client.reply_to_comment("com_1", "Scrivici in DM!")["id"] == "com_2"
        assert client.hide_comment("com_1", True)["success"] is True
        assert client.delete_comment("com_1")["success"] is True
        assert client.get_account_insights(["reach"])["data"][0]["name"] == "reach"
        assert client.list_tags()["data"][0]["id"] == "tag_1"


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


def test_webhook_challenge_and_signature():
    assert verify_webhook_challenge("subscribe", "secret", "12345", "secret") == "12345"
    with pytest.raises(PermissionError):
        verify_webhook_challenge("subscribe", "wrong", "12345", "secret")

    body = b'{"entry": []}'
    sig = "sha256=" + hmac.new(b"app_sec", body, hashlib.sha256).hexdigest()
    assert verify_signature(body, sig, "app_sec") is True
    assert verify_signature(body, "sha256=bad", "app_sec") is False


def test_webhook_auto_reply_for_dm_and_comment():
    gateway = MagicMock()
    gateway.config.return_value = InstagramConfig(
        account_id="17841400008460056",
        access_token="tok",
        auto_reply_enabled=True,
        auto_reply_message="Grazie! Ti rispondiamo subito.",
    )
    fake_client = MagicMock()
    service = InstagramChatService(gateway=gateway, client_factory=lambda _cfg: fake_client)

    payload = {
        "entry": [
            {
                "messaging": [
                    {"sender": {"id": "user_55"}, "message": {"mid": "m1", "text": "Info?"}},
                    {"sender": {"id": "17841400008460056"}, "message": {"mid": "m2", "text": "echo", "is_echo": True}},
                ],
                "changes": [
                    {
                        "field": "comments",
                        "value": {"id": "c_10", "text": "Bello!", "from": {"id": "user_66", "username": "anna"}},
                    },
                    {"field": "mentions", "value": {"media_id": "med_99", "comment_id": ""}},
                ],
            }
        ]
    }
    result = service.handle_webhook(MagicMock(), raw_body=b"{}", signature="", payload=payload)
    assert result["received"] == 3
    assert result["auto_replies"] == 2
    fake_client.send_message.assert_called_once_with("user_55", "Grazie! Ti rispondiamo subito.")
    fake_client.reply_to_comment.assert_called_once_with("c_10", "Grazie! Ti rispondiamo subito.")


def test_plugin_contract():
    plugin = InstagramIntegrationPlugin()
    assert plugin.id == "instagram_integration"
    assert plugin.version == "1.1.0"
    assert plugin.get_api_router() is not None
    assert len(plugin.get_permissions()) == 1
    assert len(plugin.get_navigation_items()) == 1
    assert len(plugin.get_backoffice_pages()) == 1
    assert len(plugin.get_extra_settings_schema()) == 7
