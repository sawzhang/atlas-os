"""Value drift detection — are you living by your values?"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any


@dataclass
class ValueDriftReport:
    value_name: str
    warned_count: int    # value guard warned but didn't block = potential violation
    blocked_count: int   # value guard blocked = value was honored
    drift_score: float   # warned / (warned + blocked); 0.0 = full alignment, 1.0 = full drift

    @property
    def alignment_bar(self) -> str:
        """Return a unicode bar for CLI display like '████████░░ 0.80'"""
        filled = round(10 * (1 - self.drift_score))
        return "█" * filled + "░" * (10 - filled)


def compute_drift(events: list, days: int = 30) -> list[ValueDriftReport]:
    """Compute per-value drift from recent conflict events.

    events should be a list of ConflictEvent (or duck-typed objects with
    .ts, .value_name, .severity attributes).
    """
    if not events:
        return []

    cutoff = datetime.utcnow() - timedelta(days=days)

    # Filter to recent events
    recent = []
    for event in events:
        try:
            event_dt = datetime.fromisoformat(event.ts)
            # Normalize to naive UTC for comparison
            if event_dt.tzinfo is not None:
                event_dt = event_dt.replace(tzinfo=None)
            if event_dt >= cutoff:
                recent.append(event)
        except ValueError:
            pass

    if not recent:
        return []

    # Accumulate per-value counts
    warned: dict[str, int] = {}
    blocked: dict[str, int] = {}

    for event in recent:
        name = event.value_name
        if event.severity == "warn":
            warned[name] = warned.get(name, 0) + 1
        elif event.severity == "block":
            blocked[name] = blocked.get(name, 0) + 1

    # Build reports for all values that appear in either bucket
    all_names = set(warned) | set(blocked)
    reports = []
    for name in sorted(all_names):
        w = warned.get(name, 0)
        b = blocked.get(name, 0)
        total = w + b
        drift_score = w / total if total > 0 else 0.0
        reports.append(ValueDriftReport(
            value_name=name,
            warned_count=w,
            blocked_count=b,
            drift_score=drift_score,
        ))

    # Sort by drift_score descending (most drifted first)
    reports.sort(key=lambda r: r.drift_score, reverse=True)
    return reports
