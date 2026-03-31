"""CronRunner — proactive trigger engine for Atlas OS.

Wraps SQLite-persisted ScheduledJobs into the SkillEngine A2A protocol.
Jobs survive restarts; the coordinator routes them to the right skill.

Phase 2 additions:
- JobStore integration: every run is persisted with output/error/duration
- Timezone support via config
- Manual trigger: fire a job immediately without waiting for its schedule
- Missed-run detection: if Atlas was offline, catch up on overdue jobs
- In-memory dedup: prevent double-firing if loop overlaps
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from atlasos.coordinator.store import scheduled_jobs_table
from atlasos.scheduler.builtin_jobs import default_jobs
from atlasos.scheduler.job_store import JobStore
from atlasos.scheduler.models import JobResult, ScheduledJob, TriggerType

logger = logging.getLogger(__name__)


class CronRunner:
    """Persistent cron scheduler that routes fired jobs through the coordinator.

    Usage::

        runner = CronRunner(db_path="./data/atlas.db", timezone="Asia/Shanghai")
        await runner.initialize(seed_defaults=True)
        await runner.start(task_callback=coordinator.route_task)
        # ... runs in background ...
        await runner.trigger_now("builtin-daily-brief")  # manual trigger
        await runner.stop()
    """

    def __init__(
        self,
        db_path: Path | str = "./data/atlas.db",
        tz_name: str = "UTC",
        notifier=None,   # TelegramNotifier | None
    ):
        db_path = Path(db_path)
        self._engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", echo=False)
        self._session_factory = async_sessionmaker(self._engine, expire_on_commit=False)
        self._task_callback: Callable | None = None
        self._running = False
        self._loop_task: asyncio.Task | None = None
        self._jobs: dict[str, ScheduledJob] = {}
        self._firing: set[str] = set()   # dedup: job_ids currently executing
        self._job_store = JobStore(db_path=db_path)
        self._tz_name = tz_name
        self._tz = self._resolve_tz(tz_name)
        self._notifier = notifier   # optional Telegram push

    async def initialize(self, seed_defaults: bool = True) -> None:
        """Load persisted jobs; optionally seed the built-in ones."""
        # Create tables from the correct metadata objects
        from atlasos.coordinator.store import metadata as coord_metadata
        from atlasos.scheduler.job_store import _metadata as job_metadata

        async with self._engine.begin() as conn:
            await conn.run_sync(coord_metadata.create_all, checkfirst=True)
            await conn.run_sync(job_metadata.create_all, checkfirst=True)

        await self._job_store.initialize()

        self._jobs = {j.job_id: j for j in await self._load_jobs()}

        if seed_defaults:
            for job in default_jobs():
                if job.job_id not in self._jobs:
                    await self.add_job(job)
                    logger.info("Seeded built-in job: %s", job.job_id)
                else:
                    # Update next_run if it's None (first boot after adding)
                    existing = self._jobs[job.job_id]
                    if existing.next_run_at is None:
                        await self._update_next_run(job.job_id, job.cron_expr)

        logger.info(
            "CronRunner initialized: %d jobs, timezone=%s",
            len(self._jobs),
            self._tz_name,
        )

    async def start(self, task_callback: Callable) -> None:
        """Start the scheduler loop."""
        self._task_callback = task_callback
        self._running = True
        self._loop_task = asyncio.create_task(self._loop(), name="atlas-cron-loop")
        logger.info("CronRunner started (check interval: 60s)")

    async def stop(self) -> None:
        self._running = False
        if self._loop_task:
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
        await self._engine.dispose()
        logger.info("CronRunner stopped")

    # ── Job Management ────────────────────────────────────────────────────────

    async def add_job(self, job: ScheduledJob) -> None:
        next_run = self._next_run(job.cron_expr)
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
                    next_run_at=next_run,
                    created_at=job.created_at,
                )
            )
            await session.commit()
        job.next_run_at = next_run
        self._jobs[job.job_id] = job

    async def remove_job(self, job_id: str) -> bool:
        if job_id not in self._jobs:
            return False
        async with self._session_factory() as session:
            await session.execute(
                scheduled_jobs_table.delete().where(
                    scheduled_jobs_table.c.job_id == job_id
                )
            )
            await session.commit()
        del self._jobs[job_id]
        return True

    async def enable_job(self, job_id: str) -> None:
        await self._set_enabled(job_id, True)

    async def disable_job(self, job_id: str) -> None:
        await self._set_enabled(job_id, False)

    async def trigger_now(self, job_id: str) -> JobResult | None:
        """Manually fire a job immediately, regardless of schedule."""
        job = self._jobs.get(job_id)
        if job is None:
            logger.warning("trigger_now: job not found: %s", job_id)
            return None
        logger.info("Manual trigger: %s", job_id)
        return await self._fire(job, manual=True)

    def list_jobs(self) -> list[ScheduledJob]:
        return list(self._jobs.values())

    async def get_job_history(self, job_id: str, limit: int = 10) -> list[JobResult]:
        return await self._job_store.get_history(job_id=job_id, limit=limit)

    async def get_last_output(self, job_id: str) -> str | None:
        return await self._job_store.get_last_output(job_id)

    # ── Scheduling Loop ───────────────────────────────────────────────────────

    async def _loop(self) -> None:
        """Check every 60 seconds whether any job is due.

        Also handles missed runs: if Atlas was offline when a job was due,
        run it now (once) rather than skipping it.
        """
        while self._running:
            now = datetime.utcnow()
            for job in list(self._jobs.values()):
                if not job.enabled:
                    continue
                if job.job_id in self._firing:
                    continue  # already running
                if job.next_run_at and job.next_run_at <= now:
                    # Check for missed run: if next_run_at is > 1 cron interval ago
                    # still fire once (catch-up), then recalculate
                    asyncio.create_task(
                        self._fire(job),
                        name=f"atlas-job-{job.job_id}",
                    )
            await asyncio.sleep(60)

    async def _fire(self, job: ScheduledJob, manual: bool = False) -> JobResult:
        """Execute a single job by routing through the coordinator."""
        self._firing.add(job.job_id)

        if self._task_callback is None:
            self._firing.discard(job.job_id)
            return JobResult(
                job_id=job.job_id,
                run_at=datetime.utcnow(),
                success=False,
                error="No task callback configured",
            )

        trigger_type = "manual" if manual else "scheduled"
        logger.info(
            "[%s] Firing job: %s → skill: %s",
            trigger_type,
            job.job_id,
            job.skill_name,
        )
        start = time.monotonic()
        result = JobResult(job_id=job.job_id, run_at=datetime.utcnow(), success=False)

        try:
            # Build task request — try SkillEngine A2A, fall back to dict
            try:
                from skillengine.a2a.models import A2ATaskRequest
                task_req = A2ATaskRequest(
                    task_id=str(uuid.uuid4()),
                    skill_name=job.skill_name,
                    input_text=job.default_prompt or f"Run: {job.skill_name}",
                )
            except ImportError:
                # Stub for testing without SkillEngine
                task_req = type("Req", (), {
                    "task_id": str(uuid.uuid4()),
                    "skill_name": job.skill_name,
                    "input_text": job.default_prompt,
                })()

            response = await self._task_callback(task_req)

            # Handle both SkillEngine response objects and dicts
            status = getattr(response, "status", None)
            if status is not None:
                status_val = status.value if hasattr(status, "value") else str(status)
                result.success = status_val == "completed"
            else:
                result.success = True

            result.output = getattr(response, "output", None) or str(response)

        except Exception as e:
            result.error = str(e)
            logger.error("Job %s failed: %s", job.job_id, e, exc_info=True)
        finally:
            result.duration_ms = (time.monotonic() - start) * 1000
            self._firing.discard(job.job_id)

        # Persist result
        await self._job_store.save_result(result)

        # Push to Telegram if configured and job succeeded
        if result.success and result.output and self._notifier is not None:
            header = f"*{job.skill_name}* — {job.description or 'scheduled run'}\n\n"
            asyncio.create_task(
                self._notifier.send(header + result.output),
                name=f"atlas-notify-{job.job_id}",
            )

        # Update next_run_at (only for scheduled, not manual)
        if not manual:
            next_run = self._next_run(job.cron_expr)
            job.last_run_at = result.run_at
            job.next_run_at = next_run
            await self._update_next_run_ts(job.job_id, result.run_at, next_run)

        logger.info(
            "Job %s %s in %.0fms",
            job.job_id,
            "succeeded" if result.success else "FAILED",
            result.duration_ms,
        )
        return result

    # ── Cron Calculation ──────────────────────────────────────────────────────

    def _next_run(self, cron_expr: str) -> datetime:
        """Calculate next run time from cron expression (UTC)."""
        try:
            from croniter import croniter
            # Use UTC now as base; croniter works in local time by default
            base = datetime.utcnow()
            return croniter(cron_expr, base).get_next(datetime)
        except ImportError:
            logger.debug("croniter not installed — falling back to 24h interval")
            return datetime.utcnow() + timedelta(hours=24)
        except Exception as e:
            logger.warning("Invalid cron expr '%s': %s — using 24h fallback", cron_expr, e)
            return datetime.utcnow() + timedelta(hours=24)

    # ── Persistence Helpers ───────────────────────────────────────────────────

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

    async def _update_next_run(self, job_id: str, cron_expr: str) -> None:
        next_run = self._next_run(cron_expr)
        await self._update_next_run_ts(job_id, None, next_run)
        if job_id in self._jobs:
            self._jobs[job_id].next_run_at = next_run

    async def _update_next_run_ts(
        self,
        job_id: str,
        last_run_at: datetime | None,
        next_run_at: datetime,
    ) -> None:
        updates: dict = {"next_run_at": next_run_at}
        if last_run_at is not None:
            updates["last_run_at"] = last_run_at
        async with self._session_factory() as session:
            await session.execute(
                scheduled_jobs_table.update()
                .where(scheduled_jobs_table.c.job_id == job_id)
                .values(**updates)
            )
            await session.commit()

    @staticmethod
    def _resolve_tz(tz_name: str):
        try:
            import zoneinfo
            return zoneinfo.ZoneInfo(tz_name)
        except Exception:
            return timezone.utc
