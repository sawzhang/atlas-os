"""SQLite-backed persistence for the coordinator.

Fills the gap in SkillEngine's CoordinatorAgent: all routing history
and agent stats survive restarts.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from atlasos.coordinator.models import AgentHealthSnapshot, CoordinatorTask, RoutingRecord

logger = logging.getLogger(__name__)

# ── Schema ────────────────────────────────────────────────────────────────────

metadata = sa.MetaData()

routing_records_table = sa.Table(
    "routing_records",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("task_id", sa.String(64), nullable=False, index=True),
    sa.Column("query_pattern", sa.Text, nullable=False),
    sa.Column("agent_name", sa.String(128), nullable=False),
    sa.Column("skill_name", sa.String(128), nullable=False),
    sa.Column("success", sa.Boolean, nullable=False),
    sa.Column("latency_ms", sa.Float, nullable=False),
    sa.Column("error_message", sa.Text, nullable=True),
    sa.Column("created_at", sa.DateTime, nullable=False),
)

agent_health_table = sa.Table(
    "agent_health_snapshots",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("agent_name", sa.String(128), nullable=False, index=True),
    sa.Column("total_calls", sa.Integer, nullable=False),
    sa.Column("success_count", sa.Integer, nullable=False),
    sa.Column("avg_latency_ms", sa.Float, nullable=False),
    sa.Column("snapshot_at", sa.DateTime, nullable=False),
)

tasks_table = sa.Table(
    "coordinator_tasks",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("task_id", sa.String(64), nullable=False, unique=True),
    sa.Column("skill_name", sa.String(128), nullable=False),
    sa.Column("input_text", sa.Text, nullable=False),
    sa.Column("status", sa.String(32), nullable=False, default="pending"),
    sa.Column("routed_to", sa.String(128), nullable=True),
    sa.Column("output", sa.Text, nullable=True),
    sa.Column("error", sa.Text, nullable=True),
    sa.Column("created_at", sa.DateTime, nullable=False),
    sa.Column("completed_at", sa.DateTime, nullable=True),
)

scheduled_jobs_table = sa.Table(
    "scheduled_jobs",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("job_id", sa.String(64), nullable=False, unique=True),
    sa.Column("skill_name", sa.String(128), nullable=False),
    sa.Column("cron_expr", sa.String(64), nullable=False),
    sa.Column("description", sa.Text, nullable=True),
    sa.Column("default_prompt", sa.Text, nullable=True),
    sa.Column("enabled", sa.Boolean, nullable=False, default=True),
    sa.Column("last_run_at", sa.DateTime, nullable=True),
    sa.Column("next_run_at", sa.DateTime, nullable=True),
    sa.Column("created_at", sa.DateTime, nullable=False),
)


# ── Store ─────────────────────────────────────────────────────────────────────


class CoordinatorStore:
    """Async SQLite store for coordinator state."""

    def __init__(self, db_path: Path | str = "./data/atlas.db"):
        db_path = Path(db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._engine = create_async_engine(
            f"sqlite+aiosqlite:///{db_path}",
            echo=False,
        )
        self._session_factory = async_sessionmaker(self._engine, expire_on_commit=False)

    async def initialize(self) -> None:
        """Create tables if they don't exist."""
        async with self._engine.begin() as conn:
            await conn.run_sync(metadata.create_all)
        logger.info("CoordinatorStore initialized")

    async def close(self) -> None:
        await self._engine.dispose()

    # ── Routing Records ───────────────────────────────────────────────────────

    async def save_routing_record(self, record: RoutingRecord) -> None:
        async with self._session_factory() as session:
            await session.execute(
                routing_records_table.insert().values(
                    task_id=record.task_id,
                    query_pattern=record.query_pattern[:500],
                    agent_name=record.agent_name,
                    skill_name=record.skill_name,
                    success=record.success,
                    latency_ms=record.latency_ms,
                    error_message=record.error_message,
                    created_at=record.created_at,
                )
            )
            await session.commit()

    async def load_routing_history(self, limit: int = 2000) -> list[RoutingRecord]:
        async with self._session_factory() as session:
            result = await session.execute(
                routing_records_table.select()
                .order_by(routing_records_table.c.created_at.desc())
                .limit(limit)
            )
            rows = result.fetchall()

        return [
            RoutingRecord(
                task_id=row.task_id,
                query_pattern=row.query_pattern,
                agent_name=row.agent_name,
                skill_name=row.skill_name,
                success=row.success,
                latency_ms=row.latency_ms,
                error_message=row.error_message,
                created_at=row.created_at,
            )
            for row in rows
        ]

    # ── Agent Health ──────────────────────────────────────────────────────────

    async def save_agent_health(self, snapshot: AgentHealthSnapshot) -> None:
        async with self._session_factory() as session:
            await session.execute(
                agent_health_table.insert().values(
                    agent_name=snapshot.agent_name,
                    total_calls=snapshot.total_calls,
                    success_count=snapshot.success_count,
                    avg_latency_ms=snapshot.avg_latency_ms,
                    snapshot_at=snapshot.snapshot_at,
                )
            )
            await session.commit()

    async def load_latest_agent_health(self) -> dict[str, AgentHealthSnapshot]:
        """Returns the most recent snapshot per agent."""
        async with self._session_factory() as session:
            # Latest snapshot per agent via subquery
            subq = (
                sa.select(
                    agent_health_table.c.agent_name,
                    sa.func.max(agent_health_table.c.snapshot_at).label("latest"),
                )
                .group_by(agent_health_table.c.agent_name)
                .subquery()
            )
            result = await session.execute(
                sa.select(agent_health_table).join(
                    subq,
                    sa.and_(
                        agent_health_table.c.agent_name == subq.c.agent_name,
                        agent_health_table.c.snapshot_at == subq.c.latest,
                    ),
                )
            )
            rows = result.fetchall()

        return {
            row.agent_name: AgentHealthSnapshot(
                agent_name=row.agent_name,
                total_calls=row.total_calls,
                success_count=row.success_count,
                avg_latency_ms=row.avg_latency_ms,
                snapshot_at=row.snapshot_at,
            )
            for row in rows
        }

    # ── Tasks ──────────────────────────────────────────────────────────────────

    async def save_task(self, task: CoordinatorTask) -> None:
        async with self._session_factory() as session:
            await session.execute(
                tasks_table.insert().values(
                    task_id=task.task_id,
                    skill_name=task.skill_name,
                    input_text=task.input_text[:2000],
                    status=task.status,
                    routed_to=task.routed_to,
                    output=task.output,
                    error=task.error,
                    created_at=task.created_at,
                    completed_at=task.completed_at,
                )
            )
            await session.commit()

    async def update_task_status(
        self,
        task_id: str,
        status: str,
        routed_to: str | None = None,
        output: str | None = None,
        error: str | None = None,
    ) -> None:
        updates: dict = {"status": status}
        if routed_to is not None:
            updates["routed_to"] = routed_to
        if output is not None:
            updates["output"] = output[:5000]
        if error is not None:
            updates["error"] = error[:1000]
        if status in ("completed", "failed"):
            updates["completed_at"] = datetime.utcnow()

        async with self._session_factory() as session:
            await session.execute(
                tasks_table.update()
                .where(tasks_table.c.task_id == task_id)
                .values(**updates)
            )
            await session.commit()

    async def get_recent_tasks(self, hours: int = 24, limit: int = 100) -> list[CoordinatorTask]:
        from datetime import timedelta
        cutoff = datetime.utcnow() - timedelta(hours=hours)
        async with self._session_factory() as session:
            result = await session.execute(
                tasks_table.select()
                .where(tasks_table.c.created_at >= cutoff)
                .order_by(tasks_table.c.created_at.desc())
                .limit(limit)
            )
            rows = result.fetchall()

        return [
            CoordinatorTask(
                task_id=row.task_id,
                skill_name=row.skill_name,
                input_text=row.input_text,
                status=row.status,
                routed_to=row.routed_to,
                output=row.output,
                error=row.error,
                created_at=row.created_at,
                completed_at=row.completed_at,
            )
            for row in rows
        ]
