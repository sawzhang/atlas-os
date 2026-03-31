"""Tests for fact age weighting."""

from datetime import datetime, timedelta

import pytest

from atlasos.knowledge.aging import compute_weight


def test_weight_is_one_for_fresh_fact():
    """A fact from 1 minute ago should have weight very close to 1.0."""
    asserted_at = datetime.utcnow() - timedelta(minutes=1)
    weight = compute_weight(asserted_at)
    assert weight >= 0.99, f"Expected weight close to 1.0, got {weight}"


def test_weight_decays_over_time():
    """A fact from 30 days ago (one half-life) should have weight ≈ 0.5."""
    asserted_at = datetime.utcnow() - timedelta(days=30)
    weight = compute_weight(asserted_at)
    assert 0.45 <= weight <= 0.55, f"Expected weight ≈ 0.5 for 30-day-old fact, got {weight}"


def test_weight_is_low_for_old_fact():
    """A 90-day-old fact (3 half-lives) should have weight < 0.2."""
    asserted_at = datetime.utcnow() - timedelta(days=90)
    weight = compute_weight(asserted_at)
    assert weight < 0.2, f"Expected weight < 0.2 for 90-day-old fact, got {weight}"


def test_weight_never_zero():
    """Even a very old fact (365 days) should have weight > 0."""
    asserted_at = datetime.utcnow() - timedelta(days=365)
    weight = compute_weight(asserted_at)
    assert weight > 0, f"Expected weight > 0, got {weight}"
