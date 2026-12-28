import http.client
import json
from unittest.mock import patch

import pytest

from marketplace_agent.telegram import (
    TelegramAuthenticationError,
    TelegramClient,
    TelegramError,
    TelegramNetworkError,
    TelegramRateLimitError,
    TelegramResponseError,
    TextUpdate,
    UpdateBatch,
)


TOKEN = "123456:synthetic-token"
CHAT_ID = 9876543210
MESSAGE = "Synthetic <draft> & **text**"


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    with patch("marketplace_agent.telegram.http.client.HTTPSConnection") as https:
        connection = https.return_value
        response = connection.getresponse.return_value.__enter__.return_value
        response.status = 200
        yield TelegramClient(), https, connection, response


def reply(response, result):
    response.read.return_value = json.dumps({"ok": True, "result": result}).encode()


def assert_request(connection, method, payload):
    connection.request.assert_called_once()
    verb, path, body, headers = connection.request.call_args.args
    assert (verb, path) == ("POST", f"/bot{TOKEN}/{method}")
    assert headers == {"Content-Type": "application/json"}
    assert json.loads(body) == payload
    connection.close.assert_called_once()


def test_get_me(api):
    client, https, connection, response = api
    reply(response, {"id": 123456, "is_bot": True, "first_name": "Test"})
    assert client.get_me() is None
    https.assert_called_once_with("api.telegram.org", timeout=10)
    assert_request(connection, "getMe", {})


def test_get_updates_filters_and_reports_offset_across_all_updates(api):
    client, _, connection, response = api
    reply(response, [
        {"update_id": 41, "message": {"chat": {"type": "private", "id": CHAT_ID}, "text": MESSAGE}},
        {"update_id": 42, "message": {"chat": {"type": "group", "id": -100}, "text": MESSAGE}},
        {"update_id": 43, "message": {"chat": {"type": "supergroup", "id": -101}, "text": MESSAGE}},
        {"update_id": 44, "message": {"chat": {"type": "private", "id": CHAT_ID}, "photo": []}},
        {"update_id": 45, "channel_post": {"chat": {"type": "channel", "id": -102}, "text": MESSAGE}},
    ])
    batch = client.get_updates(offset=41)
    assert batch == UpdateBatch((TextUpdate(41, CHAT_ID, MESSAGE),), 46)
    assert str(CHAT_ID) not in repr(batch)
    assert MESSAGE not in repr(batch)
    assert_request(connection, "getUpdates", {"offset": 41, "allowed_updates": ["message"], "timeout": 0})


def test_get_updates_without_offset(api):
    client, _, connection, response = api
    reply(response, [])
    assert client.get_updates() == UpdateBatch((), None)
    assert_request(connection, "getUpdates", {"allowed_updates": ["message"], "timeout": 0})


def test_send_plain_text(api):
    client, _, connection, response = api
    reply(response, {"message_id": 52})
    assert client.send_message(authorized_chat_id=CHAT_ID, text=MESSAGE) is None
    assert_request(connection, "sendMessage", {"chat_id": CHAT_ID, "text": MESSAGE})


@pytest.mark.parametrize("recipient", [0, -100, True, str(CHAT_ID), "@synthetic"])
def test_send_rejects_invalid_recipient(api, recipient):
    client, https, _, _ = api
    with pytest.raises(TelegramError, match="positive integer"):
        client.send_message(authorized_chat_id=recipient, text=MESSAGE)
    https.assert_not_called()


@pytest.mark.parametrize("token", [None, "invalid secret"])
def test_requires_token(monkeypatch, token):
    if token is None:
        monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    else:
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    with pytest.raises(TelegramError, match="missing or invalid"):
        TelegramClient()


@pytest.mark.parametrize(("status", "code", "error"), [
    (401, 401, TelegramAuthenticationError),
    (404, None, TelegramAuthenticationError),
    (200, 401, TelegramAuthenticationError),
    (429, 429, TelegramRateLimitError),
    (200, 429, TelegramRateLimitError),
    (400, 400, TelegramError),
    (302, None, TelegramError),
])
def test_api_errors_are_sanitized(api, status, code, error):
    client, _, connection, response = api
    response.status = status
    response.read.return_value = json.dumps({
        "ok": False, "error_code": code,
        "description": f"/bot{TOKEN}/sendMessage {CHAT_ID} {MESSAGE}",
        "parameters": {"retry_after": 25},
    }).encode()
    with pytest.raises(error) as failure:
        client.send_message(authorized_chat_id=CHAT_ID, text=MESSAGE)
    if error is TelegramRateLimitError:
        assert failure.value.retry_after == 25
    assert all(value not in str(failure.value) for value in (TOKEN, str(CHAT_ID), MESSAGE))
    connection.request.assert_called_once()


@pytest.mark.parametrize("body", [b"invalid JSON", b"[]", b'{"ok": true}', b'{"ok": true, "result": []}'])
def test_malformed_bot_response(api, body):
    client, _, _, response = api
    response.read.return_value = body
    with pytest.raises(TelegramResponseError) as failure:
        client.get_me()
    assert failure.value.__context__ is None


def test_rejects_non_numeric_private_chat_id(api):
    client, _, _, response = api
    reply(response, [
        {"update_id": 41, "message": {"chat": {"type": "private", "id": str(CHAT_ID)}, "text": MESSAGE}},
    ])
    with pytest.raises(TelegramResponseError, match="private text message"):
        client.get_updates()


@pytest.mark.parametrize("transport_error", [TimeoutError, http.client.IncompleteRead])
def test_uncertain_send_does_not_retry_or_expose_transport_error(api, transport_error):
    client, _, connection, response = api
    response.read.side_effect = transport_error(f"/bot{TOKEN}/sendMessage {CHAT_ID} {MESSAGE}".encode())
    with pytest.raises(TelegramNetworkError) as failure:
        client.send_message(authorized_chat_id=CHAT_ID, text=MESSAGE)
    assert failure.value.__context__ is None
    assert all(value not in str(failure.value) for value in (TOKEN, str(CHAT_ID), MESSAGE))
    connection.request.assert_called_once()
    connection.close.assert_called_once()
