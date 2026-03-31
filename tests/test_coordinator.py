"""Tests for PersistentCoordinatorAgent and CoordinatorStore."""

import pytest
from datetime import datetime

from atlasos.coordinator.models import AgentHealthSnapshot, CoordinatorTask, RoutingRecord
from atlasos.coordinator.store import CoordinatorStore


@pytest.mark.asyncio
async def test_store_routing_record_roundtrip(store: CoordinatorStore):
    record = RoutingRecord(
        task_id="test-123",
        query_pattern="plan my day",
        agent_name="chief-of-staff",
        skill_name="chief-of-staff",
        success=True,
        latency_ms=1200.5,
    )
    await store.save_routing_record(record)

    history = await store.load_routing_history(limit=10)
    assert len(history) == 1
    assert history[0].task_id == "test-123"
    assert history[0].success is True
    assert history[0].latency_ms == pytest.approx(1200.5)


@pytest.mark.asyncio
async def test_store_multiple_records_ordered(store: CoordinatorStore):
    for i in range(5):
        await store.save_routing_record(
            RoutingRecord(
                task_id=f"task-{i}",
                query_pattern=f"query {i}",
                agent_name="test-agent",
                skill_name="test-skill",
                success=(i % 2 == 0),
                latency_ms=float(100 * i),
            )
        )

    history = await store.load_routing_history(limit=3)
    assert len(history) == 3  # Respects limit


@pytest.mark.asyncio
async def test_store_agent_health_snapshot(store: CoordinatorStore):
    snapshot = AgentHealthSnapshot(
        agent_name="health-tracker",
        total_calls=50,
        success_count=48,
        avg_latency_ms=850.0,
    )
    await store.save_agent_health(snapshot)

    health = await store.load_latest_agent_health()
    assert "health-tracker" in health
    assert health["health-tracker"].success_rate == pytest.approx(0.96)


@pytest.mark.asyncio
async def test_store_task_lifecycle(store: CoordinatorStore):
    task = CoordinatorTask(
        task_id="task-abc",
        skill_name="work-focus",
        input_text="what should I work on today?",
        status="routing",
    )
    await store.save_task(task)
    await store.update_task_status(
        task_id="task-abc",
        status="completed",
        routed_to="work-focus-agent",
        output="Focus on the atlas-os README today.",
    )

    recent = await store.get_recent_tasks(hours=24)
    assert any(t.task_id == "task-abc" for t in recent)
    completed = next(t for t in recent if t.task_id == "task-abc")
    assert completed.status == "completed"
    assert completed.routed_to == "work-focus-agent"


@pytest.mark.asyncio
async def test_store_survives_reopen(tmp_dir):
    """Data persists across store instances (simulates restart)."""
    from atlasos.coordinator.store import CoordinatorStore

    db_path = tmp_dir / "test.db"

    store1 = CoordinatorStore(db_path=db_path)
    await store1.initialize()
    await store1.save_routing_record(
        RoutingRecord(
            task_id="persist-test",
            query_pattern="test query",
            agent_name="test-agent",
            skill_name="test",
            success=True,
            latency_ms=500.0,
        )
    )
    await store1.close()

    # Reopen — data should still be there
    store2 = CoordinatorStore(db_path=db_path)
    await store2.initialize()
    history = await store2.load_routing_history()
    assert any(r.task_id == "persist-test" for r in history)
    await store2.close()
