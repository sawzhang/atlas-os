"""Scheduler data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class TriggerType(str, Enum):
    CRON = "cron"
    INTERVAL = "interval"
    ONE_SHOT = "one_shot"


@dataclass
class ScheduledJob:
    """A persistent scheduled job that survives restarts."""

    job_id: str
    skill_name: str
    cron_expr: str                  # e.g. "0 7 * * 1-5"
    description: str = ""
    default_prompt: str = ""        # Passed as input to the skill
    enabled: bool = True
    trigger_type: TriggerType = TriggerType.CRON
    last_run_at: datetime | None = None
    next_run_at: datetime | None = None
    created_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class JobResult:
    """Result of a single job execution."""

    job_id: str
    run_at: datetime
    success: bool
    output: str | None = None
    error: str | None = None
    duration_ms: float = 0.0
