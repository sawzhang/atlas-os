"""Tests for value drift detection."""

from __future__ import annotations

from datetime import datetime
from dataclasses import dataclass

import pytest

from atlasos.values.drift import ValueDriftReport, compute_drift


@dataclass
class _FakeEvent:
    ts: str
    value_name: str
    severity: str  # "warn" | "block"


_NOW = datetime.utcnow().isoformat()


def _make_events(value_name: str, warned: int, blocked: int) -> list[_FakeEvent]:
    events = []
    for _ in range(warned):
        events.append(_FakeEvent(ts=_NOW, value_name=value_name, severity="warn"))
    for _ in range(blocked):
        events.append(_FakeEvent(ts=_NOW, value_name=value_name, severity="block"))
    return events


def test_full_drift() -> None:
    events = _make_events("health", warned=10, blocked=0)
    reports = compute_drift(events, days=30)
    assert len(reports) == 1
    assert reports[0].drift_score == pytest.approx(1.0)
    assert reports[0].warned_count == 10
    assert reports[0].blocked_count == 0


def test_full_alignment() -> None:
    events = _make_events("health", warned=0, blocked=10)
    reports = compute_drift(events, days=30)
    assert len(reports) == 1
    assert reports[0].drift_score == pytest.approx(0.0)
    assert reports[0].warned_count == 0
    assert reports[0].blocked_count == 10


def test_mixed_drift() -> None:
    events = _make_events("growth", warned=5, blocked=5)
    reports = compute_drift(events, days=30)
    assert len(reports) == 1
    assert reports[0].drift_score == pytest.approx(0.5)
    assert reports[0].warned_count == 5
    assert reports[0].blocked_count == 5


def test_no_events_returns_empty() -> None:
    reports = compute_drift([], days=30)
    assert reports == []


def test_alignment_bar_format() -> None:
    # Test various drift scores
    for drift in [0.0, 0.2, 0.5, 0.8, 1.0]:
        report = ValueDriftReport(
            value_name="test",
            warned_count=0,
            blocked_count=0,
            drift_score=drift,
        )
        bar = report.alignment_bar
        # Must be exactly 10 characters
        assert len(bar) == 10, f"Bar length wrong for drift={drift}: '{bar}'"
        # Must only contain these two characters
        for ch in bar:
            assert ch in ("█", "░"), f"Unexpected character '{ch}' in bar '{bar}'"
