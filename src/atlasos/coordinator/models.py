"""Data models for the persistent coordinator."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class RoutingRecord:
    """A single task routing event, persisted for future learning."""

    task_id: str
    query_pattern: str          # First 200 chars of the input, for pattern matching
    agent_name: str             # Which agent handled it
    skill_name: str             # Which skill was invoked
    success: bool
    latency_ms: float
    created_at: datetime = field(default_factory=datetime.utcnow)
    error_message: str | None = None


@dataclass
class AgentHealthSnapshot:
    """Periodic health snapshot for an agent, persisted for startup warm-up."""

    agent_name: str
    total_calls: int
    success_count: int
    avg_latency_ms: float
    snapshot_at: datetime = field(default_factory=datetime.utcnow)

    @property
    def success_rate(self) -> float:
        if self.total_calls == 0:
            return 1.0
        return self.success_count / self.total_calls


@dataclass
class CoordinatorTask:
    """A task tracked by the coordinator, with status lifecycle."""

    task_id: str
    skill_name: str
    input_text: str
    status: str = "pending"     # pending | routing | running | completed | failed
    routed_to: str | None = None
    output: str | None = None
    error: str | None = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: datetime | None = None
