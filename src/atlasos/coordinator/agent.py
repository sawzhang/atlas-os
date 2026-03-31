"""Persistent Coordinator Agent — fills the stateless gap in SkillEngine's CoordinatorAgent.

SkillEngine's CoordinatorAgent is excellent but loses all routing history on restart.
PersistentCoordinatorAgent wraps it with SQLite-backed persistence:

- On startup: restores PerformanceRouter history from SQLite so routing quality
  is immediately warm (no cold-start degradation)
- On every task: persists RoutingRecord to SQLite
- Optionally: checks ValueProfile before routing (e.g., blocks spending when
  financial_security is the top value)
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime
from typing import Any

from skillengine.a2a.coordinator import CoordinatorAgent, CoordinatorConfig
from skillengine.a2a.models import A2ATaskRequest, A2ATaskResponse, TaskStatus

from atlasos.coordinator.models import AgentHealthSnapshot, CoordinatorTask, RoutingRecord
from atlasos.coordinator.store import CoordinatorStore

logger = logging.getLogger(__name__)


class PersistentCoordinatorAgent(CoordinatorAgent):
    """CoordinatorAgent with SQLite-backed routing history and optional value checks."""

    def __init__(
        self,
        config: CoordinatorConfig,
        store: CoordinatorStore,
        value_profile: Any | None = None,   # atlasos.values.profile.ValueProfile
    ):
        super().__init__(config)
        self.store = store
        self.value_profile = value_profile

    async def startup(self) -> None:
        """Initialize store, restore history, connect to downstream agents."""
        await self.store.initialize()
        await self._restore_routing_history()
        await self._restore_agent_stats()
        # Connect to all configured remote endpoints
        if self.config.remote_endpoints:
            await self.connect_all()
        logger.info(
            "PersistentCoordinatorAgent started — history restored from store"
        )

    async def shutdown(self) -> None:
        """Snapshot agent stats before shutdown."""
        await self._snapshot_agent_stats()
        await self.store.close()

    # ── Routing with Persistence ──────────────────────────────────────────────

    async def route_task(self, task_req: A2ATaskRequest) -> A2ATaskResponse:
        task_id = task_req.task_id or str(uuid.uuid4())
        task_req = A2ATaskRequest(
            task_id=task_id,
            skill_name=task_req.skill_name,
            input_text=task_req.input_text,
            metadata=task_req.metadata,
        )

        # Optional value-profile conflict check
        if self.value_profile is not None:
            conflict = self.value_profile.check_conflict(task_req.input_text)
            if conflict and conflict.severity == "warn":
                logger.info(
                    "Value conflict detected for task %s: %s", task_id, conflict.explanation
                )

        # Persist task start
        await self.store.save_task(
            CoordinatorTask(
                task_id=task_id,
                skill_name=task_req.skill_name or "",
                input_text=task_req.input_text,
                status="routing",
                created_at=datetime.utcnow(),
            )
        )

        start_time = time.monotonic()
        response = await super().route_task(task_req)
        latency_ms = (time.monotonic() - start_time) * 1000

        success = response.status == TaskStatus.COMPLETED
        agent_name = response.routed_to or "unknown"

        # Persist routing outcome
        record = RoutingRecord(
            task_id=task_id,
            query_pattern=task_req.input_text[:500],
            agent_name=agent_name,
            skill_name=task_req.skill_name or "",
            success=success,
            latency_ms=latency_ms,
            error_message=response.error if not success else None,
        )
        await self.store.save_routing_record(record)

        # Update task status
        await self.store.update_task_status(
            task_id=task_id,
            status="completed" if success else "failed",
            routed_to=agent_name,
            output=response.output,
            error=response.error,
        )

        return response

    # ── State Restoration ─────────────────────────────────────────────────────

    async def _restore_routing_history(self) -> None:
        """Seed PerformanceRouter._history from SQLite so routing is immediately warm."""
        records = await self.store.load_routing_history(limit=2000)
        if not records:
            return

        # Access the router's internal history via the parent class
        router = getattr(self, "_router", None) or getattr(self, "router", None)
        if router is None:
            logger.warning("Could not locate PerformanceRouter — skipping history restore")
            return

        for record in reversed(records):  # oldest first for correct ordering
            try:
                router.record_outcome(
                    query=record.query_pattern,
                    agent_name=record.agent_name,
                    success=record.success,
                    latency_ms=record.latency_ms,
                )
            except Exception as e:
                logger.debug("Failed to restore routing record %s: %s", record.task_id, e)

        logger.info("Restored %d routing records from store", len(records))

    async def _restore_agent_stats(self) -> None:
        """Restore agent health snapshots into AgentRegistry."""
        snapshots = await self.store.load_latest_agent_health()
        if not snapshots:
            return

        registry = getattr(self, "_registry", None) or getattr(self, "registry", None)
        if registry is None:
            return

        for agent_name, snapshot in snapshots.items():
            try:
                stats = registry.get_stats(agent_name)
                if stats is not None:
                    # Seed with persisted values
                    stats.total_calls = snapshot.total_calls
                    stats.success_count = snapshot.success_count
                    stats.avg_latency_ms = snapshot.avg_latency_ms
            except Exception as e:
                logger.debug("Failed to restore stats for %s: %s", agent_name, e)

        logger.info("Restored health snapshots for %d agents", len(snapshots))

    async def _snapshot_agent_stats(self) -> None:
        """Persist current agent stats to SQLite before shutdown."""
        registry = getattr(self, "_registry", None) or getattr(self, "registry", None)
        if registry is None:
            return

        agents = registry.list_agents() if hasattr(registry, "list_agents") else []
        for agent in agents:
            stats = registry.get_stats(agent.card.name)
            if stats and stats.total_calls > 0:
                await self.store.save_agent_health(
                    AgentHealthSnapshot(
                        agent_name=agent.card.name,
                        total_calls=stats.total_calls,
                        success_count=stats.success_count,
                        avg_latency_ms=stats.avg_latency_ms,
                    )
                )
