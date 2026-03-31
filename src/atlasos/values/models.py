"""Value system data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass
class Value:
    """A personal value with routing influence."""

    name: str                           # e.g. "health", "financial_security"
    priority: int                       # 1 = highest
    description: str = ""
    trigger_keywords: list[str] = field(default_factory=list)
    default_stance: Literal["conservative", "progressive", "balanced"] = "balanced"


@dataclass
class ValueConflict:
    """A detected tension between an action and a value."""

    value_name: str
    value_priority: int
    explanation: str
    severity: Literal["info", "warn", "block"] = "warn"
    suggested_action: str = ""

    def apply_to_request(self, request: Any) -> Any:  # type: ignore[name-defined]
        """Optionally annotate the request with conflict context."""
        return request


@dataclass
class Resolution:
    """Result of resolving a conflict between two competing options."""

    chosen_option: str
    reasoning: str
    value_applied: str
    confidence: float = 1.0
