"""Tests for ValueHistoryStore."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from atlasos.values.history import ConflictEvent, ValueHistoryStore


def _make_event(value_name: str = "health", severity: str = "warn", ts: str | None = None) -> ConflictEvent:
    return ConflictEvent(
        ts=ts or datetime.utcnow().isoformat(),
        value_name=value_name,
        severity=severity,
        tool_name="Bash",
        command_preview="rm -rf /tmp/test",
        explanation="This touched your health value.",
    )


def test_append_and_load(tmp_path: Path) -> None:
    store = ValueHistoryStore(data_dir=str(tmp_path))
    event = _make_event()
    store.append(event)

    loaded = store.load_all()
    assert len(loaded) == 1
    assert loaded[0].value_name == event.value_name
    assert loaded[0].severity == event.severity
    assert loaded[0].tool_name == event.tool_name


def test_load_since_cutoff(tmp_path: Path) -> None:
    store = ValueHistoryStore(data_dir=str(tmp_path))

    old_ts = (datetime.utcnow() - timedelta(days=10)).isoformat()
    new_ts = datetime.utcnow().isoformat()

    store.append(_make_event(ts=old_ts))
    store.append(_make_event(ts=new_ts))

    cutoff = datetime.utcnow() - timedelta(days=5)
    recent = store.load_since(cutoff)

    assert len(recent) == 1
    assert recent[0].ts == new_ts


def test_jsonl_roundtrip(tmp_path: Path) -> None:
    store = ValueHistoryStore(data_dir=str(tmp_path))
    event = ConflictEvent(
        ts="2025-01-15T10:30:00",
        value_name="financial_security",
        severity="block",
        tool_name="Write",
        command_preview="buy expensive course",
        explanation="Exceeds spending limit of $200.",
    )
    store.append(event)

    loaded = store.load_all()
    assert len(loaded) == 1
    e = loaded[0]
    assert e.ts == "2025-01-15T10:30:00"
    assert e.value_name == "financial_security"
    assert e.severity == "block"
    assert e.tool_name == "Write"
    assert e.command_preview == "buy expensive course"
    assert e.explanation == "Exceeds spending limit of $200."


def test_empty_store_returns_empty_list(tmp_path: Path) -> None:
    store = ValueHistoryStore(data_dir=str(tmp_path))
    result = store.load_all()
    assert result == []
