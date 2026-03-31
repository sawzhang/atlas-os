"""Typed knowledge fact schemas for the cross-agent knowledge graph.

Every fact shared between agents must conform to one of these schemas.
This prevents ambiguity when health-tracker pushes data that chief-of-staff reads.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class KnowledgeFact(BaseModel):
    """Base class for all cross-agent facts."""

    fact_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    domain: str                     # "health" | "finance" | "work" | "learning" | "relationships"
    entity_id: str                  # What this fact is about (e.g., "self", "project:atlas", "person:alice")
    predicate: str                  # What aspect (e.g., "sleep_hours", "balance", "status")
    value: str | int | float | bool | None
    confidence: float = 1.0
    source_agent: str               # Which agent asserted this
    asserted_at: datetime = Field(default_factory=datetime.utcnow)
    expires_at: datetime | None = None  # None = permanent

    def to_text(self) -> str:
        """Human-readable representation for LLM context injection."""
        expiry = f" (expires {self.expires_at.date()})" if self.expires_at else ""
        return f"[{self.domain}/{self.entity_id}] {self.predicate}: {self.value}{expiry}"

    @property
    def storage_key(self) -> str:
        """Unique key for OpenViking storage."""
        return f"atlas://{self.domain}/{self.entity_id}/{self.predicate}"


class HealthFact(KnowledgeFact):
    domain: Literal["health"] = "health"
    entity_id: str = "self"
    metric: Literal[
        "sleep_hours", "sleep_quality", "steps", "weight_kg",
        "heart_rate_avg", "heart_rate_resting", "mood_score",
        "energy_level", "exercise_minutes", "recovery_score"
    ]
    predicate: str = ""             # Auto-set from metric

    def model_post_init(self, __context: Any) -> None:
        if not self.predicate:
            self.predicate = self.metric


class FinanceFact(KnowledgeFact):
    domain: Literal["finance"] = "finance"
    entity_id: str = "self"
    metric: Literal[
        "monthly_income", "monthly_expenses", "savings_rate",
        "account_balance", "investment_value", "debt_total",
        "budget_remaining", "net_worth"
    ]
    currency: str = "USD"
    predicate: str = ""

    def model_post_init(self, __context: Any) -> None:
        if not self.predicate:
            self.predicate = self.metric


class WorkFact(KnowledgeFact):
    domain: Literal["work"] = "work"
    metric: Literal[
        "project_status", "deadline", "blocker", "deliverable",
        "focus_hours_today", "tasks_completed", "pr_open_count"
    ]
    predicate: str = ""

    def model_post_init(self, __context: Any) -> None:
        if not self.predicate:
            self.predicate = self.metric


class LearningFact(KnowledgeFact):
    domain: Literal["learning"] = "learning"
    metric: Literal[
        "skill_level", "study_streak_days", "topic_in_progress",
        "last_review_at", "retention_score", "goal_completion_pct"
    ]
    predicate: str = ""

    def model_post_init(self, __context: Any) -> None:
        if not self.predicate:
            self.predicate = self.metric


class RelationshipFact(KnowledgeFact):
    domain: Literal["relationships"] = "relationships"
    metric: Literal[
        "last_contact_at", "relationship_health", "pending_followup",
        "shared_context", "contact_frequency_days"
    ]
    predicate: str = ""

    def model_post_init(self, __context: Any) -> None:
        if not self.predicate:
            self.predicate = self.metric


class GoalFact(KnowledgeFact):
    domain: Literal["goals"] = "goals"
    metric: Literal[
        "goal_status", "progress_pct", "target_date",
        "milestone_reached", "blocker"
    ]
    status: Literal["active", "blocked", "completed", "abandoned"] = "active"
    predicate: str = ""

    def model_post_init(self, __context: Any) -> None:
        if not self.predicate:
            self.predicate = self.metric


# Registry for type-safe deserialization
DOMAIN_FACT_TYPES: dict[str, type[KnowledgeFact]] = {
    "health": HealthFact,
    "finance": FinanceFact,
    "work": WorkFact,
    "learning": LearningFact,
    "relationships": RelationshipFact,
    "goals": GoalFact,
}


def fact_from_dict(data: dict) -> KnowledgeFact:
    """Deserialize a fact dict into the correct typed subclass."""
    domain = data.get("domain", "")
    cls = DOMAIN_FACT_TYPES.get(domain, KnowledgeFact)
    return cls.model_validate(data)
