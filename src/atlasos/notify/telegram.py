"""TelegramNotifier — push proactive agent output to Telegram.

Used by the scheduler: when daily-brief or weekly-review fires,
the output is pushed directly to your Telegram chat.

Requires:
  TELEGRAM_BOT_TOKEN=<your-bot-token>
  TELEGRAM_CHAT_ID=<your-chat-id>

No external library dependency beyond httpx (already a project dependency).
"""

from __future__ import annotations

import logging
import os
from typing import Literal

import httpx

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"


class TelegramNotifier:
    """Sends messages to a Telegram chat via Bot API.

    Usage::

        notifier = TelegramNotifier.from_env()
        if notifier:
            await notifier.send("Good morning! Here's your daily brief...")
    """

    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id

    @classmethod
    def from_env(cls) -> TelegramNotifier | None:
        """Build from environment variables. Returns None if not configured."""
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if not token or not chat_id:
            return None
        return cls(bot_token=token, chat_id=chat_id)

    async def send(
        self,
        text: str,
        parse_mode: Literal["Markdown", "HTML", "MarkdownV2"] = "Markdown",
        disable_preview: bool = True,
    ) -> bool:
        """Send a text message. Returns True on success."""
        # Truncate to Telegram's 4096 char limit
        if len(text) > 4000:
            text = text[:3990] + "\n\n…*(truncated)*"

        url = TELEGRAM_API.format(token=self.bot_token, method="sendMessage")
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_preview,
        }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                logger.info("Telegram message sent (chat_id=%s)", self.chat_id)
                return True
        except httpx.HTTPStatusError as e:
            logger.error("Telegram API error: %s — %s", e.response.status_code, e.response.text)
        except Exception as e:
            logger.error("Telegram send failed: %s", e)
        return False

    async def send_file(self, file_path: str, caption: str = "") -> bool:
        """Send a file (e.g., weekly review PDF)."""
        url = TELEGRAM_API.format(token=self.bot_token, method="sendDocument")
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                with open(file_path, "rb") as f:
                    resp = await client.post(
                        url,
                        data={"chat_id": self.chat_id, "caption": caption[:1024]},
                        files={"document": f},
                    )
                resp.raise_for_status()
                return True
        except Exception as e:
            logger.error("Telegram file send failed: %s", e)
        return False

    async def test_connection(self) -> bool:
        """Send a test message to verify configuration."""
        return await self.send("🤖 Atlas OS connected. Ready for proactive updates.")
