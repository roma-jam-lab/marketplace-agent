"""Minimal client for private text messages via the Telegram Bot API."""

import http.client
import json
import os
import re
from dataclasses import dataclass, field


class TelegramError(Exception):
    """Base exception for Telegram integration failures."""


class TelegramAuthenticationError(TelegramError):
    """Telegram rejected the configured token."""


class TelegramRateLimitError(TelegramError):
    """Telegram rate-limited the request."""

    def __init__(self, retry_after: int | None):
        super().__init__("Telegram rate limit exceeded")
        self.retry_after = retry_after


class TelegramResponseError(TelegramError):
    """Telegram returned an unexpected response."""


class TelegramNetworkError(TelegramError):
    """The HTTPS exchange failed."""


@dataclass(frozen=True)
class TextUpdate:
    update_id: int
    chat_id: int = field(repr=False)
    text: str = field(repr=False)


@dataclass(frozen=True)
class UpdateBatch:
    messages: tuple[TextUpdate, ...]
    next_offset: int | None


class TelegramClient:
    """Read the bot token from the process environment at construction."""

    def __init__(self):
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
            raise TelegramError("TELEGRAM_BOT_TOKEN is missing or invalid")
        self._token = token

    def get_me(self) -> None:
        """Verify authentication without returning bot identity metadata."""
        result = self._request("getMe", {})
        if not isinstance(result, dict) or result.get("is_bot") is not True:
            raise TelegramResponseError("Invalid Telegram bot response")

    def get_updates(self, *, offset: int | None = None) -> UpdateBatch:
        """Fetch one batch. The caller decides when to confirm it via an offset."""
        if offset is not None and type(offset) is not int:
            raise TelegramError("Telegram update offset must be an integer")
        payload = {"allowed_updates": ["message"], "timeout": 0}
        if offset is not None:
            payload["offset"] = offset
        result = self._request("getUpdates", payload)
        if not isinstance(result, list):
            raise TelegramResponseError("Invalid Telegram updates response")

        messages = []
        next_offset = None
        for update in result:
            if not isinstance(update, dict) or type(update.get("update_id")) is not int:
                raise TelegramResponseError("Invalid Telegram update ID")
            update_id = update["update_id"]
            if next_offset is None or update_id >= next_offset:
                next_offset = update_id + 1
            if "message" not in update:
                continue
            message = update["message"]
            if not isinstance(message, dict) or not isinstance(message.get("chat"), dict):
                raise TelegramResponseError("Invalid Telegram message response")
            chat = message["chat"]
            if chat.get("type") not in ("private", "group", "supergroup", "channel"):
                raise TelegramResponseError("Invalid Telegram chat type")
            if chat["type"] != "private" or "text" not in message:
                continue
            chat_id = chat.get("id")
            if type(chat_id) is not int or chat_id <= 0 or not isinstance(message["text"], str):
                raise TelegramResponseError("Invalid Telegram private text message")
            messages.append(TextUpdate(update_id, chat_id, message["text"]))
        return UpdateBatch(tuple(messages), next_offset)

    def send_message(self, *, authorized_chat_id: int, text: str) -> None:
        """Send plain text once to the private chat authorized by the caller."""
        if type(authorized_chat_id) is not int or authorized_chat_id <= 0:
            raise TelegramError("Telegram recipient must be a positive integer chat ID")
        if not isinstance(text, str) or not 1 <= len(text) <= 4096:
            raise TelegramError("Telegram text must contain 1 to 4096 characters")
        result = self._request("sendMessage", {"chat_id": authorized_chat_id, "text": text})
        if not isinstance(result, dict) or type(result.get("message_id")) is not int:
            raise TelegramResponseError("Invalid Telegram send response")

    def _request(self, method: str, payload: dict) -> object:
        # HTTPSConnection uses the default certificate and hostname checks and
        # does not follow redirects or retry requests.
        try:
            connection = http.client.HTTPSConnection("api.telegram.org", timeout=10)
            try:
                connection.request(
                    "POST", f"/bot{self._token}/{method}", json.dumps(payload),
                    {"Content-Type": "application/json"},
                )
                with connection.getresponse() as response:
                    status = response.status
                    body = response.read()
            finally:
                connection.close()
        except (OSError, http.client.HTTPException):
            pass
        else:
            return self._decode_response(status, body)
        # Raise outside the handler so the transport exception is not retained.
        raise TelegramNetworkError("Telegram HTTPS request failed")

    @staticmethod
    def _decode_response(status: int, body: bytes) -> object:
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            data = None
        error_code = None
        if isinstance(data, dict) and data.get("ok") is False:
            error_code = data.get("error_code")
        if status in (401, 404) or error_code in (401, 404):
            raise TelegramAuthenticationError("Telegram authentication failed")
        if status == 429 or error_code == 429:
            parameters = data.get("parameters") if isinstance(data, dict) else None
            retry_after = parameters.get("retry_after") if isinstance(parameters, dict) else None
            raise TelegramRateLimitError(
                retry_after if type(retry_after) is int and retry_after >= 0 else None
            )
        if not 200 <= status < 300 or error_code is not None:
            raise TelegramError("Telegram rejected the request")
        if not isinstance(data, dict) or data.get("ok") is not True or "result" not in data:
            raise TelegramResponseError("Invalid Telegram API response")
        return data["result"]
