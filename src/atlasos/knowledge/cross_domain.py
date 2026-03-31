"""Cross-domain fact correlation — rule-based observations."""
from dataclasses import dataclass, field
from typing import Any


CORRELATION_RULES = [
    # (domain_a, predicate_a, domain_b, predicate_b, threshold_fn, observation_template)
    (
        "health", "sleep_hours", "work", "focus_hours_today",
        lambda s, f: s < 7.0 and f < 4.0,
        "Low sleep ({sleep_hours:.1f}h) may be reducing focus ({focus_hours_today:.1f}h today)",
    ),
    (
        "health", "recovery_score", "work", "tasks_completed",
        lambda r, t: r < 70 and t < 3,
        "Low recovery score ({recovery_score}) correlates with low task completion ({tasks_completed})",
    ),
    (
        "finance", "savings_rate", "goals", "goal_status",
        lambda s, g: s < 0.1,
        "Savings rate ({savings_rate:.0%}) is below 10% — may be blocking goal progress",
    ),
    (
        "health", "steps", "health", "sleep_hours",
        lambda steps, sleep: steps > 10000 and sleep > 7.5,
        "High activity ({steps} steps) and good sleep ({sleep_hours:.1f}h) — strong recovery pattern",
    ),
]


@dataclass
class CrossDomainResult:
    domains_queried: list[str]
    facts_by_domain: dict[str, list[dict]]
    correlations: list[str] = field(default_factory=list)
