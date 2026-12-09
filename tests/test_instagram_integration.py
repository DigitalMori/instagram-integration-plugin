import hashlib
import hmac
from unittest.mock import MagicMock

import httpx
import pytest

from app.core.security import is_sensitive_key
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
from app.plugins.instagram_integration.reply_guard import MemoryReplyGuard, SharedReplyGuard
from app.plugins.instagram_integration.service import (
    InstagramChatService,
    InstagramNotConfiguredError,
)
from app.plugins.instagram_integration.webhook import (
    parse_webhook_events,
    verify_signature,
    verify_webhook_challenge,
)


def _sign(body: bytes) -> str:
    return "sha256=" + hmac.new(b"app_sec", body, hashlib.sha256).hexdigest()


def test_webhook_rejected_without_app_secret():
    gateway = MagicMock()
    gateway.config.return_value = InstagramConfig(account_id="17841400008460056", access_token="tok")
    service = InstagramChatService(gateway=gateway)
    with pytest.raises(PermissionError):
        service.handle_webhook(MagicMock(), raw_body=b"{}", signature=_sign(b"{}"), payload={})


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


def test_verify_token_key_is_treated_as_secret_by_core():
    assert is_sensitive_key(WEBHOOK_VERIFY_TOKEN_KEY)


def test_config_from_settings_invalid_account_id():
    cfg = InstagramConfig.from_settings({ACCOUNT_ID_KEY: "abc", ACCESS_TOKEN_KEY: "tok"})
    assert cfg.account_id == ""
    assert cfg.api_ready is False


def test_client_messaging_comments_insights_and_tags():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        assert request.headers["Authorization"] == "Bearer tok"
        assert "access_token" not in str(request.url)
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


@pytest.mark.parametrize("bad_id", ["", "..", "a/b", "me?fields=x", "a#b", "%2e%2e"])
def test_client_rejects_ids_that_change_the_endpoint(bad_id):
    http_client = MagicMock()
    client = InstagramMessagingClient(InstagramConfig(access_token="tok"), http_client=http_client)
    for call in (
        client.get_conversation_messages,
        client.list_comments,
        client.hide_comment,
        client.delete_comment,
        lambda i: client.get_media_insights(i, ["reach"]),
        lambda i: client.reply_to_comment(i, "x"),
    ):
        with pytest.raises(InstagramApiError):
            call(bad_id)
    http_client.request.assert_not_called()


def test_client_raises_on_graph_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "Invalid OAuth access token"}})

    transport = httpx.MockTransport(handler)
    cfg = InstagramConfig(account_id="17841400008460056", access_token="bad", graph_version="v24.0")
    with httpx.Client(transport=transport) as http_client:
        client = InstagramMessagingClient(cfg, http_client=http_client)
        with pytest.raises(InstagramApiError, match="Invalid OAuth access token") as error:
            client.list_conversations()
        assert error.value.status_code == 502


def test_service_rejects_oversized_texts():
    service = InstagramChatService(gateway=MagicMock())
    with pytest.raises(ValueError):
        service.send_reply(MagicMock(), recipient_id="1", text="x" * 1001)
    with pytest.raises(ValueError):
        service.reply_to_comment(MagicMock(), comment_id="1", message="x" * 2201)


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
    service = InstagramChatService(gateway=gateway, client_factory=lambda _cfg: fake_client, reply_guard=MemoryReplyGuard())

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
        app_secret="app_sec",
        auto_reply_enabled=True,
        auto_reply_message="Grazie! Ti rispondiamo subito.",
    )
    fake_client = MagicMock()
    service = InstagramChatService(gateway=gateway, client_factory=lambda _cfg: fake_client, reply_guard=MemoryReplyGuard())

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
    result = service.handle_webhook(MagicMock(), raw_body=b"{}", signature=_sign(b"{}"), payload=payload)
    assert result["received"] == 3
    assert result["auto_replies"] == 2
    fake_client.send_message.assert_called_once_with("user_55", "Grazie! Ti rispondiamo subito.")
    fake_client.reply_to_comment.assert_called_once_with("c_10", "Grazie! Ti rispondiamo subito.")

    redelivered = service.handle_webhook(MagicMock(), raw_body=b"{}", signature=_sign(b"{}"), payload=payload)
    assert redelivered["auto_replies"] == 0


def test_webhook_send_failure_does_not_stop_the_batch():
    gateway = MagicMock()
    gateway.config.return_value = InstagramConfig(
        account_id="17841400008460056", access_token="tok", app_secret="app_sec",
        auto_reply_enabled=True, auto_reply_message="Ciao",
    )
    fake_client = MagicMock()
    fake_client.send_message.side_effect = [InstagramApiError("blocked"), {}]
    service = InstagramChatService(gateway=gateway, client_factory=lambda _cfg: fake_client, reply_guard=MemoryReplyGuard())
    payload = {"entry": [{"messaging": [
        {"sender": {"id": "1"}, "message": {"mid": "a"}},
        {"sender": {"id": "2"}, "message": {"mid": "b"}},
    ]}]}
    result = service.handle_webhook(MagicMock(), raw_body=b"{}", signature=_sign(b"{}"), payload=payload)
    assert result["auto_replies"] == 1


def test_plugin_contract():
    plugin = InstagramIntegrationPlugin()
    assert plugin.id == "instagram_integration"
    assert plugin.version == "1.2.8"
    assert plugin.get_api_router() is not None
    assert len(plugin.get_permissions()) == 1
    assert len(plugin.get_navigation_items()) == 1
    assert len(plugin.get_backoffice_pages()) == 1
    assert len(plugin.get_extra_settings_schema()) == 8


# ---- automatic replies: one per event, one per person per hour, a cap per hour ------------------------------------


def _auto_reply_service(guard, **config):
    gateway = MagicMock()
    gateway.config.return_value = InstagramConfig(
        account_id="17841400008460056", access_token="tok", app_secret="app_sec",
        auto_reply_enabled=True, auto_reply_message="Ciao", **config,
    )
    client = MagicMock()
    return InstagramChatService(gateway=gateway, client_factory=lambda _cfg: client, reply_guard=guard), client


def _dm(sender, mid):
    return {"entry": [{"messaging": [{"sender": {"id": sender}, "message": {"mid": mid, "text": "hi"}}]}]}


def _handle(service, payload):
    return service.handle_webhook(MagicMock(), raw_body=b"{}", signature=_sign(b"{}"), payload=payload)


def test_a_person_gets_one_automatic_reply_per_hour():
    now = [1_000_000.0]
    service, client = _auto_reply_service(MemoryReplyGuard(clock=lambda: now[0]))
    assert _handle(service, _dm("spammer", "m1"))["auto_replies"] == 1
    for index in range(2, 12):                      # ten more messages, each a new event
        assert _handle(service, _dm("spammer", f"m{index}"))["auto_replies"] == 0
    assert client.send_message.call_count == 1
    now[0] += 3601
    assert _handle(service, _dm("spammer", "m99"))["auto_replies"] == 1


def test_the_account_has_an_hourly_cap_whoever_writes():
    service, client = _auto_reply_service(MemoryReplyGuard(max_per_hour=2))
    results = [_handle(service, _dm(f"user_{n}", f"m{n}"))["auto_replies"] for n in range(5)]
    assert results == [1, 1, 0, 0, 0] and client.send_message.call_count == 2


def test_events_without_an_id_are_never_answered():
    service, client = _auto_reply_service(MemoryReplyGuard())
    assert _handle(service, {"entry": [{"messaging": [{"sender": {"id": "u"}, "message": {"text": "no mid"}}]}]})["auto_replies"] == 0
    client.send_message.assert_not_called()


class _FakeStore:
    """Behaves like the core's single-use store: ``claim`` is True the first time a key is seen."""

    def __init__(self):
        self.keys = set()

    def claim(self, key, expires_at=None):
        if key in self.keys:
            return False
        self.keys.add(key)
        return True


def test_shared_guard_uses_the_shared_store_with_short_keys():
    store = _FakeStore()
    guard = SharedReplyGuard(store=store, clock=lambda: 7200.0, max_per_hour=2)
    long_mid = "m_" + "x" * 400
    assert guard.claim_event(f"message:{long_mid}") and not guard.claim_event(f"message:{long_mid}")
    assert guard.allow_reply("a") and not guard.allow_reply("a")
    assert guard.allow_reply("b") and not guard.allow_reply("c")       # 2 slots per hour
    assert all(len(key) < 80 for key in store.keys)
    assert guard.allow_reply("") is False                              # no slot left, no sender to throttle


def test_webhook_errors_do_not_reveal_the_configuration():
    with pytest.raises(PermissionError) as unset:
        verify_webhook_challenge("subscribe", "x", "1", "")
    with pytest.raises(PermissionError) as wrong:
        verify_webhook_challenge("subscribe", "é", "1", "secret")
    assert str(unset.value) == str(wrong.value) == "Webhook verification failed."


def test_signature_is_checked_before_the_body_is_parsed():
    service, client = _auto_reply_service(MemoryReplyGuard())
    with pytest.raises(PermissionError):
        service.handle_webhook(MagicMock(), raw_body=b"not json at all", signature="sha256=bad")
    body = b'{"entry": []}'
    assert service.handle_webhook(MagicMock(), raw_body=body, signature=_sign(body))["received"] == 0
