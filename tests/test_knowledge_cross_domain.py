"""Tests for cross_domain_query."""

import pytest

from atlasos.knowledge.graph import KnowledgeGraph
from atlasos.knowledge.schema import HealthFact, WorkFact


@pytest.mark.asyncio
async def test_cross_domain_returns_facts_by_domain(knowledge_graph: KnowledgeGraph):
    """Pushing health + work facts and querying both domains returns facts for each."""
    await knowledge_graph.assert_fact(
        HealthFact(metric="sleep_hours", value=7.5, source_agent="test")
    )
    await knowledge_graph.assert_fact(
        WorkFact(metric="focus_hours_today", value=5.0, entity_id="self", source_agent="test")
    )

    result = await knowledge_graph.cross_domain_query(["health", "work"])

    assert "health" in result.facts_by_domain
    assert "work" in result.facts_by_domain
    assert len(result.facts_by_domain["health"]) >= 1
    assert len(result.facts_by_domain["work"]) >= 1
    assert result.domains_queried == ["health", "work"]


@pytest.mark.asyncio
async def test_single_domain_query(knowledge_graph: KnowledgeGraph):
    """Querying only one domain returns facts only for that domain."""
    await knowledge_graph.assert_fact(
        HealthFact(metric="recovery_score", value=85, source_agent="test")
    )
    await knowledge_graph.assert_fact(
        WorkFact(metric="tasks_completed", value=5, entity_id="self", source_agent="test")
    )

    result = await knowledge_graph.cross_domain_query(["health"])

    assert "health" in result.facts_by_domain
    assert "work" not in result.facts_by_domain
    assert result.domains_queried == ["health"]


@pytest.mark.asyncio
async def test_sleep_work_correlation_detected(knowledge_graph: KnowledgeGraph):
    """Low sleep (5.5h) and low focus (2.0h) should trigger a correlation observation."""
    await knowledge_graph.assert_fact(
        HealthFact(metric="sleep_hours", value=5.5, source_agent="test")
    )
    await knowledge_graph.assert_fact(
        WorkFact(metric="focus_hours_today", value=2.0, entity_id="self", source_agent="test")
    )

    result = await knowledge_graph.cross_domain_query(["health", "work"])

    assert len(result.correlations) >= 1
    # At least one correlation should mention sleep and focus
    combined = " ".join(result.correlations).lower()
    assert "sleep" in combined or "focus" in combined
