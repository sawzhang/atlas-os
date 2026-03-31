"""Tests for KnowledgeGraph and fact schemas."""

import pytest
from datetime import datetime

from atlasos.knowledge.graph import KnowledgeGraph
from atlasos.knowledge.schema import FinanceFact, GoalFact, HealthFact, KnowledgeFact, fact_from_dict


@pytest.mark.asyncio
async def test_assert_and_query_health_fact(knowledge_graph: KnowledgeGraph):
    fact = HealthFact(
        metric="sleep_hours",
        value=7.2,
        source_agent="health-tracker",
    )
    key = await knowledge_graph.assert_fact(fact)
    assert "health" in key
    assert "sleep_hours" in key

    results = await knowledge_graph.query_facts("sleep", domain="health")
    assert len(results) >= 1
    assert any(f.predicate == "sleep_hours" for f in results)


@pytest.mark.asyncio
async def test_assert_multiple_domains(knowledge_graph: KnowledgeGraph):
    await knowledge_graph.assert_fact(
        HealthFact(metric="steps", value=8500, source_agent="health-tracker")
    )
    await knowledge_graph.assert_fact(
        FinanceFact(metric="savings_rate", value=0.22, source_agent="finance-advisor")
    )

    health_facts = await knowledge_graph.query_facts("steps", domain="health")
    finance_facts = await knowledge_graph.query_facts("savings", domain="finance")

    assert len(health_facts) >= 1
    assert len(finance_facts) >= 1

    # Domain filtering works
    health_predicates = {f.predicate for f in health_facts}
    assert "savings_rate" not in health_predicates


@pytest.mark.asyncio
async def test_domain_summary(knowledge_graph: KnowledgeGraph):
    await knowledge_graph.assert_fact(
        HealthFact(metric="sleep_hours", value=6.5, source_agent="health-tracker")
    )
    await knowledge_graph.assert_fact(
        HealthFact(metric="recovery_score", value=72, source_agent="health-tracker")
    )

    summary = await knowledge_graph.get_domain_summary("health")
    assert "Health Facts" in summary
    assert "sleep_hours" in summary


@pytest.mark.asyncio
async def test_knowledge_graph_persists(tmp_dir):
    """Facts survive across KnowledgeGraph instances (local JSON fallback)."""
    from pathlib import Path
    path = tmp_dir / "kg.json"

    kg1 = KnowledgeGraph(local_path=path)
    await kg1.initialize()
    await kg1.assert_fact(
        FinanceFact(metric="net_worth", value=150000, source_agent="finance-advisor")
    )

    kg2 = KnowledgeGraph(local_path=path)
    await kg2.initialize()
    results = await kg2.query_facts("net_worth", domain="finance")
    assert any(f.predicate == "net_worth" for f in results)


def test_fact_from_dict_typed():
    data = {
        "domain": "health",
        "entity_id": "self",
        "predicate": "sleep_hours",
        "metric": "sleep_hours",
        "value": 7.5,
        "source_agent": "health-tracker",
        "asserted_at": datetime.utcnow().isoformat(),
    }
    fact = fact_from_dict(data)
    assert isinstance(fact, HealthFact)
    assert fact.value == 7.5


def test_health_fact_storage_key():
    fact = HealthFact(metric="mood_score", value=8, source_agent="health-tracker")
    assert fact.storage_key == "atlas://health/self/mood_score"
