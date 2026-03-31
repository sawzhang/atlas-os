"""CronRunner — proactive trigger engine for Atlas OS.

Wraps SQLite-persisted ScheduledJobs into the SkillEngine A2A protocol.
Jobs survive restarts; the coordinator routes them to the right skill.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from atlasos.coordinator.store import scheduled_jobs_table
from atlasos.scheduler.builtin_jobs import default_jobs
from atlasos.scheduler.models import JobResult, ScheduledJob, TriggerType

logger = logging.getLogger(__name__)


class CronRunner:
    """Persistent cron scheduler that routes fired jobs through the coordinator.

    Usage::

        runner = CronRunner(db_path="./data/atlas.db")
        await runner.initialize(seed_defaults=True)
        await runner.start(task_callback=coordinator.route_task)
        # ... run forever ...
        await runner.stop()
    """

    def __init__(self, db_path: Path | str = "./data/atlas.db"):
        db_path = Path(db_path)
        self._engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", echo=False)
        self._session_factory = async_sessionmaker(self._engine, expire_on_commit=False)
        self._task_callback: Callable | None = None
        self._running = False
        self._loop_task: asyncio.Task | None = None
        self._jobs: dict[str, ScheduledJob] = {}

    async def initialize(self, seed_defaults: bool = True) -> None:
        """Load persisted jobs; optionally seed the built-in ones."""
        async with self._engine.begin() as conn:
            await conn.run_sync(
                sa.MetaData().create_all,   # table already exists from CoordinatorStore
                checkfirst=True,
            )

        self._jobs = {j.job_id: j for j in await self._load_jobs()}

        if seed_defaults:
            for job in default_jobs():
                if job.job_id not in self._jobs:
                    await self.add_job(job)
                    logger.info("Seeded built-in job: %s", job.job_id)

        logger.info("CronRunner initialized with %d jobs", len(self._jobs))

    async def start(self, task_callback: Callable) -> None:
        """Start the scheduler loop."""
        self._task_callback = task_callback
        self._running = True
        self._loop_task = asyncio.create_task(self._loop())
        logger.info("CronRunner started")

    async def stop(self) -> None:
        self._running = False
        if self._loop_task:
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
        logger.info("CronRunner stopped")

    # ── Job Management ────────────────────────────────────────────────────────

    async def add_job(self, job: ScheduledJob) -> None:
        async with self._session_factory() as session:
            await session.execute(
                scheduled_jobs_table.insert().values(
                    job_id=job.job_id,
                    skill_name=job.skill_name,
                    cron_expr=job.cron_expr,
                    description=job.description,
                    default_prompt=job.default_prompt,
                    enabled=job.enabled,
                    last_run_at=job.last_run_at,
                    next_run_at=self._next_run(job.cron_expr),
                    created_at=job.created_at,
                )
            )
            await session.commit()
        self._jobs[job.job_id] = job

    async def enable_job(self, job_id: str) -> None:
        await self._set_enabled(job_id, True)

    async def disable_job(self, job_id: str) -> None:
        await self._set_enabled(job_id, False)

    def list_jobs(self) -> list[ScheduledJob]:
        return list(self._jobs.values())

    # ── Scheduling Loop ───────────────────────────────────────────────────────

    async def _loop(self) -> None:
        """Check every 60 seconds whether any job is due."""
        while self._running:
            now = datetime.utcnow()
            for job in list(self._jobs.values()):
                if not job.enabled:
                    continue
                if job.next_run_at and job.next_run_at <= now:
                    asyncio.create_task(self._fire(job))
            await asyncio.sleep(60)

    async def _fire(self, job: ScheduledJob) -> None:
        """Execute a single job by routing through the coordinator."""
        if self._task_callback is None:
            return

        logger.info("Firing job: %s → skill: %s", job.job_id, job.skill_name)
        start = time.monotonic()
        result = JobResult(job_id=job.job_id, run_at=datetime.utcnow(), success=False)

        try:
            from skillengine.a2a.models import A2ATaskRequest

            task_req = A2ATaskRequest(
                task_id=str(uuid.uuid4()),
                skill_name=job.skill_name,
                input_text=job.default_prompt or f"Run scheduled task: {job.skill_name}",
            )
            response = await self._task_callback(task_req)
            result.success = response.status.value == "completed"
            result.output = response.output
        except Exception as e:
            result.error = str(e)
            logger.error("Job %s failed: %s", job.job_id, e)
        finally:
            result.duration_ms = (time.monotonic() - start) * 1000

        # Update next_run_at
        next_run = self._next_run(job.cron_expr)
        job.last_run_at = result.run_at
        job.next_run_at = next_run

        async with self._session_factory() as session:
            await session.execute(
                scheduled_jobs_table.update()
                .where(scheduled_jobs_table.c.job_id == job.job_id)
                .values(last_run_at=result.run_at, next_run_at=next_run)
            )
            await session.commit()

    def _next_run(self, cron_expr: str) -> datetime:
        """Calculate next run time from cron expression.

        Uses simple 1-minute granularity scan (avoids heavy dependency on croniter).
        Install `croniter` for precise calculation.
        """
        try:
            from croniter import croniter
            return croniter(cron_expr, datetime.utcnow()).get_next(datetime)
        except ImportError:
            # Fallback: next run in 24 hours
            return datetime.utcnow() + timedelta(hours=24)

    # ── Persistence ───────────────────────────────────────────────────────────

    async def _load_jobs(self) -> list[ScheduledJob]:
        async with self._session_factory() as session:
            result = await session.execute(scheduled_jobs_table.select())
            rows = result.fetchall()

        jobs = []
        for row in rows:
            jobs.append(
                ScheduledJob(
                    job_id=row.job_id,
                    skill_name=row.skill_name,
                    cron_expr=row.cron_expr,
                    description=row.description or "",
                    default_prompt=row.default_prompt or "",
                    enabled=row.enabled,
                    last_run_at=row.last_run_at,
                    next_run_at=row.next_run_at,
                    created_at=row.created_at,
                )
            )
        return jobs

    async def _set_enabled(self, job_id: str, enabled: bool) -> None:
        async with self._session_factory() as session:
            await session.execute(
                scheduled_jobs_table.update()
                .where(scheduled_jobs_table.c.job_id == job_id)
                .values(enabled=enabled)
            )
            await session.commit()
        if job_id in self._jobs:
            self._jobs[job_id].enabled = enabled
