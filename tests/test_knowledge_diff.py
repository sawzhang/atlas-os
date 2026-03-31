"""Tests for KnowledgeGraph.diff_since."""

from datetime import datetime, timedelta

import pytest

from atlasos.knowledge.graph import KnowledgeGraph
from atlasos.knowledge.schema import HealthFact


@pytest.mark.asyncio
async def test_new_fact_appears_in_diff(knowledge_graph: KnowledgeGraph):
    """A fact asserted after the cutoff should appear in new_facts."""
    cutoff = datetime.utcnow() - timedelta(seconds=1)

    await knowledge_graph.assert_fact(
        HealthFact(metric="sleep_hours", value=7.0, source_agent="test")
    )

    diff = await knowledge_graph.diff_since(cutoff)
    assert len(diff.new_facts) >= 1
    predicates = [f.get("predicate") for f in diff.new_facts]
    assert "sleep_hours" in predicates


@pytest.mark.asyncio
async def test_changed_fact_appears_in_diff(tmp_dir):
    """A fact asserted before cutoff and then updated after should appear in changed_facts."""
    from pathlib import Path

    kg = KnowledgeGraph(local_path=tmp_dir / "kg_diff.json")
    await kg.initialize()

    # Assert an "old" fact by manually injecting it with a past timestamp
    old_dt = datetime.utcnow() - timedelta(days=2)
    old_fact_dict = {
        "fact_id": "test-id-1",
        "domain": "health",
        "entity_id": "self",
        "predicate": "steps",
        "metric": "steps",
        "value": 5000,
        "confidence": 1.0,
        "source_agent": "test",
        "asserted_at": old_dt.isoformat(),
        "expires_at": None,
    }
    kg._local_cache["atlas://health/self/steps"] = [old_fact_dict]

    cutoff = datetime.utcnow() - timedelta(seconds=1)

    # Now assert a new version of the same fact
    await kg.assert_fact(
        HealthFact(metric="steps", value=9000, source_agent="test")
    )

    diff = await kg.diff_since(cutoff)
    assert len(diff.changed_facts) >= 1
    changed_predicates = [pair["new"].get("predicate") for pair in diff.changed_facts]
    assert "steps" in changed_predicates


@pytest.mark.asyncio
async def test_fact_before_cutoff_not_in_diff(tmp_dir):
    """A fact asserted before the cutoff should not appear in new_facts or changed_facts."""
    from pathlib import Path

    kg = KnowledgeGraph(local_path=tmp_dir / "kg_old.json")
    await kg.initialize()

    # Inject an old fact
    old_dt = datetime.utcnow() - timedelta(days=10)
    old_fact_dict = {
        "fact_id": "test-id-2",
        "domain": "health",
        "entity_id": "self",
        "predicate": "mood_score",
        "metric": "mood_score",
        "value": 7,
        "confidence": 1.0,
        "source_agent": "test",
        "asserted_at": old_dt.isoformat(),
        "expires_at": None,
    }
    kg._local_cache["atlas://health/self/mood_score"] = [old_fact_dict]

    cutoff = datetime.utcnow() - timedelta(days=1)
    diff = await kg.diff_since(cutoff)

    new_predicates = [f.get("predicate") for f in diff.new_facts]
    changed_predicates = [pair["new"].get("predicate") for pair in diff.changed_facts]

    assert "mood_score" not in new_predicates
    assert "mood_score" not in changed_predicates
