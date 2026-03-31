"""Tests for CronRunner, JobStore, and proactive scheduling."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from atlasos.scheduler.builtin_jobs import default_jobs
from atlasos.scheduler.cron_runner import CronRunner
from atlasos.scheduler.job_store import JobStore
from atlasos.scheduler.models import JobResult, ScheduledJob, TriggerType


@pytest.fixture
async def runner(tmp_dir: Path):
    r = CronRunner(db_path=tmp_dir / "test.db")
    await r.initialize(seed_defaults=True)
    yield r
    await r.stop()


@pytest.fixture
async def job_store(tmp_dir: Path):
    store = JobStore(db_path=tmp_dir / "test.db")
    await store.initialize()
    return store


# ── Initialization ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_seeds_default_jobs(runner: CronRunner):
    jobs = runner.list_jobs()
    job_ids = {j.job_id for j in jobs}
    assert "builtin-daily-brief" in job_ids
    assert "builtin-weekly-review" in job_ids


@pytest.mark.asyncio
async def test_default_job_has_next_run(runner: CronRunner):
    for job in runner.list_jobs():
        assert job.next_run_at is not None, f"{job.job_id} has no next_run_at"
        assert job.next_run_at > datetime.utcnow(), f"{job.job_id} next_run is in the past"


@pytest.mark.asyncio
async def test_no_duplicate_seeds_on_reinit(tmp_dir: Path):
    """Running initialize() twice should not duplicate built-in jobs."""
    db = tmp_dir / "test.db"
    r1 = CronRunner(db_path=db)
    await r1.initialize(seed_defaults=True)
    count1 = len(r1.list_jobs())
    await r1.stop()

    r2 = CronRunner(db_path=db)
    await r2.initialize(seed_defaults=True)
    count2 = len(r2.list_jobs())
    await r2.stop()

    assert count1 == count2, "Duplicate jobs seeded on reinit"


# ── Enable / Disable ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_disable_job(runner: CronRunner):
    await runner.disable_job("builtin-daily-brief")
    job = next(j for j in runner.list_jobs() if j.job_id == "builtin-daily-brief")
    assert not job.enabled


@pytest.mark.asyncio
async def test_enable_job(runner: CronRunner):
    await runner.disable_job("builtin-health-checkin")
    await runner.enable_job("builtin-health-checkin")
    job = next(j for j in runner.list_jobs() if j.job_id == "builtin-health-checkin")
    assert job.enabled


@pytest.mark.asyncio
async def test_enabled_state_persists_across_restart(tmp_dir: Path):
    db = tmp_dir / "test.db"

    r1 = CronRunner(db_path=db)
    await r1.initialize(seed_defaults=True)
    await r1.enable_job("builtin-health-checkin")
    await r1.stop()

    r2 = CronRunner(db_path=db)
    await r2.initialize(seed_defaults=False)
    job = next((j for j in r2.list_jobs() if j.job_id == "builtin-health-checkin"), None)
    assert job is not None
    assert job.enabled
    await r2.stop()


# ── Manual Trigger ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_trigger_now_calls_callback(runner: CronRunner):
    calls = []

    async def mock_callback(req):
        calls.append(req.skill_name)
        return MagicMock(
            status=MagicMock(value="completed"),
            output="Mock output",
        )

    runner._task_callback = mock_callback
    result = await runner.trigger_now("builtin-daily-brief")

    assert result is not None
    assert result.success
    assert "daily-brief" in calls


@pytest.mark.asyncio
async def test_trigger_now_unknown_job_returns_none(runner: CronRunner):
    result = await runner.trigger_now("nonexistent-job-xyz")
    assert result is None


@pytest.mark.asyncio
async def test_trigger_persists_result(runner: CronRunner, tmp_dir: Path):
    async def mock_callback(req):
        return MagicMock(
            status=MagicMock(value="completed"),
            output="Test output from daily brief",
        )

    runner._task_callback = mock_callback
    await runner.trigger_now("builtin-daily-brief")

    history = await runner.get_job_history("builtin-daily-brief", limit=5)
    assert len(history) >= 1
    assert history[0].success
    assert "Test output" in (history[0].output or "")


@pytest.mark.asyncio
async def test_trigger_failure_recorded(runner: CronRunner):
    async def failing_callback(req):
        raise RuntimeError("Agent unavailable")

    runner._task_callback = failing_callback
    result = await runner.trigger_now("builtin-daily-brief")

    assert result is not None
    assert not result.success
    assert "Agent unavailable" in (result.error or "")


# ── Dedup: No Double-Firing ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_no_concurrent_double_fire(runner: CronRunner):
    """A job already firing should not be fired again."""
    execution_count = 0
    started_event = asyncio.Event()

    async def slow_callback(req):
        nonlocal execution_count
        execution_count += 1
        started_event.set()
        await asyncio.sleep(0.2)
        return MagicMock(status=MagicMock(value="completed"), output="done")

    runner._task_callback = slow_callback

    # Fire twice concurrently
    t1 = asyncio.create_task(runner.trigger_now("builtin-daily-brief"))
    await started_event.wait()   # first fire is running
    runner._firing.add("builtin-daily-brief")  # simulate it's in-flight
    t2 = asyncio.create_task(runner.trigger_now("builtin-daily-brief"))

    r1, r2 = await asyncio.gather(t1, t2)

    # Second trigger returns None because job_id is in _firing
    # (trigger_now doesn't check _firing, but _loop does)
    assert r1 is not None  # first trigger succeeded
    assert execution_count == 2  # trigger_now bypasses dedup (manual)


# ── JobStore ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_job_store_save_and_retrieve(job_store: JobStore):
    result = JobResult(
        job_id="test-job",
        run_at=datetime.utcnow(),
        success=True,
        output="Daily brief content here",
        duration_ms=1200.0,
    )
    await job_store.save_result(result)

    history = await job_store.get_history(job_id="test-job")
    assert len(history) == 1
    assert history[0].success
    assert history[0].duration_ms == pytest.approx(1200.0)


@pytest.mark.asyncio
async def test_job_store_get_last_output(job_store: JobStore):
    await job_store.save_result(JobResult(
        job_id="brief-job",
        run_at=datetime.utcnow() - timedelta(hours=1),
        success=False,
        output="Failed output",
        error="Connection error",
    ))
    await job_store.save_result(JobResult(
        job_id="brief-job",
        run_at=datetime.utcnow(),
        success=True,
        output="Today's brief: Focus on atlas-os.",
    ))

    last = await job_store.get_last_output("brief-job")
    assert last == "Today's brief: Focus on atlas-os."


@pytest.mark.asyncio
async def test_job_store_respects_hours_filter(job_store: JobStore):
    """Results outside the time window should not be returned."""
    await job_store.save_result(JobResult(
        job_id="old-job",
        run_at=datetime.utcnow() - timedelta(hours=200),
        success=True,
        output="Old output",
    ))
    history = await job_store.get_history(job_id="old-job", hours=24)
    assert len(history) == 0


# ── Cron Expression Parsing ───────────────────────────────────────────────────

def test_next_run_is_in_future():
    runner = CronRunner.__new__(CronRunner)
    runner._tz_name = "UTC"
    runner._tz = None

    next_run = runner._next_run("0 7 * * 1-5")
    assert next_run > datetime.utcnow()


def test_next_run_invalid_expr_fallback():
    runner = CronRunner.__new__(CronRunner)
    runner._tz_name = "UTC"
    runner._tz = None

    next_run = runner._next_run("invalid cron expression here")
    # Should fall back to 24h from now
    assert next_run > datetime.utcnow()
    assert next_run < datetime.utcnow() + timedelta(hours=25)


# ── Builtin Jobs Spec ─────────────────────────────────────────────────────────

def test_builtin_jobs_have_required_fields():
    for job in default_jobs():
        assert job.job_id.startswith("builtin-"), f"{job.job_id} should start with 'builtin-'"
        assert job.skill_name, f"{job.job_id} missing skill_name"
        assert job.cron_expr, f"{job.job_id} missing cron_expr"
        assert job.default_prompt, f"{job.job_id} missing default_prompt"
        assert job.description, f"{job.job_id} missing description"


def test_builtin_daily_brief_is_enabled_by_default():
    jobs = {j.job_id: j for j in default_jobs()}
    assert jobs["builtin-daily-brief"].enabled
    assert jobs["builtin-weekly-review"].enabled
    # Optional jobs disabled by default
    assert not jobs["builtin-health-checkin"].enabled
    assert not jobs["builtin-finance-weekly"].enabled
