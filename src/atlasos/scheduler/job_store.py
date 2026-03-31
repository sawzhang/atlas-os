"""JobStore — SQLite persistence for job execution history.

Tracks every job run: when it fired, success/failure, output, duration.
Used by `atlas jobs history` and the weekly review to surface "what ran this week".
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from atlasos.scheduler.models import JobResult

logger = logging.getLogger(__name__)

_metadata = sa.MetaData()

job_results_table = sa.Table(
    "job_results",
    _metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("job_id", sa.String(64), nullable=False, index=True),
    sa.Column("run_at", sa.DateTime, nullable=False),
    sa.Column("success", sa.Boolean, nullable=False),
    sa.Column("output", sa.Text, nullable=True),
    sa.Column("error", sa.Text, nullable=True),
    sa.Column("duration_ms", sa.Float, nullable=False, default=0.0),
)


class JobStore:
    """Persists job execution history to SQLite."""

    def __init__(self, db_path: Path | str = "./data/atlas.db"):
        db_path = Path(db_path)
        self._engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", echo=False)
        self._session_factory = async_sessionmaker(self._engine, expire_on_commit=False)

    async def initialize(self) -> None:
        async with self._engine.begin() as conn:
            await conn.run_sync(_metadata.create_all, checkfirst=True)

    async def save_result(self, result: JobResult) -> None:
        async with self._session_factory() as session:
            await session.execute(
                job_results_table.insert().values(
                    job_id=result.job_id,
                    run_at=result.run_at,
                    success=result.success,
                    output=result.output[:4000] if result.output else None,
                    error=result.error[:500] if result.error else None,
                    duration_ms=result.duration_ms,
                )
            )
            await session.commit()

    async def get_history(
        self,
        job_id: str | None = None,
        hours: int = 168,  # 7 days default
        limit: int = 50,
    ) -> list[JobResult]:
        cutoff = datetime.utcnow() - timedelta(hours=hours)
        async with self._session_factory() as session:
            q = job_results_table.select().where(
                job_results_table.c.run_at >= cutoff
            )
            if job_id:
                q = q.where(job_results_table.c.job_id == job_id)
            q = q.order_by(job_results_table.c.run_at.desc()).limit(limit)
            result = await session.execute(q)
            rows = result.fetchall()

        return [
            JobResult(
                job_id=row.job_id,
                run_at=row.run_at,
                success=row.success,
                output=row.output,
                error=row.error,
                duration_ms=row.duration_ms,
            )
            for row in rows
        ]

    async def get_last_output(self, job_id: str) -> str | None:
        """Get the most recent successful output for a job."""
        results = await self.get_history(job_id=job_id, limit=1)
        for r in results:
            if r.success and r.output:
                return r.output
        return None
