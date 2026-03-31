"""Tests for TelegramNotifier."""

from __future__ import annotations

import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from atlasos.notify.telegram import TelegramNotifier


def test_from_env_returns_none_when_not_configured(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert TelegramNotifier.from_env() is None


def test_from_env_returns_notifier_when_configured(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    n = TelegramNotifier.from_env()
    assert n is not None
    assert n.bot_token == "test-token"
    assert n.chat_id == "12345"


@pytest.mark.asyncio
async def test_send_truncates_long_message():
    notifier = TelegramNotifier("token", "chat123")

    sent_texts = []

    async def mock_post(url, json):
        sent_texts.append(json["text"])
        return MagicMock(raise_for_status=lambda: None)

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=MagicMock(
            raise_for_status=MagicMock(),
        ))
        mock_client_cls.return_value = mock_client

        long_text = "x" * 5000
        await notifier.send(long_text)

        call_args = mock_client.post.call_args
        sent_text = call_args.kwargs["json"]["text"]
        assert len(sent_text) <= 4096
        assert "truncated" in sent_text


@pytest.mark.asyncio
async def test_send_returns_false_on_error():
    notifier = TelegramNotifier("bad-token", "chat123")

    import httpx
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(side_effect=Exception("Network error"))
        mock_client_cls.return_value = mock_client

        result = await notifier.send("test message")
        assert result is False
