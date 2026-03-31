"""Learning data — spaced repetition scheduler and study progress tracker.

Implements a simplified SM-2 spaced repetition algorithm.
The learning-coach skill uses this to:
- Surface topics due for review today
- Update ease factors after a review session
- Track study streaks and goal progress
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)


@dataclass
class ReviewItem:
    """A single topic in the spaced repetition system."""

    topic: str
    domain: str = "general"
    last_reviewed: date | None = None
    next_review: date | None = None
    ease_factor: float = 2.5        # SM-2: starts at 2.5, min 1.3
    interval_days: int = 1          # Current review interval
    repetitions: int = 0            # Number of successful reviews
    notes: str = ""

    @property
    def is_due(self) -> bool:
        if self.next_review is None:
            return True
        return self.next_review <= date.today()

    @property
    def days_until_due(self) -> int:
        if self.next_review is None:
            return 0
        return max(0, (self.next_review - date.today()).days)

    def review(self, quality: int) -> None:
        """Update schedule after a review. quality: 0-5 (SM-2 scale).

        0-2: failed — reset interval
        3: passed but hard — small interval increase
        4: good — normal increase
        5: perfect — larger increase
        """
        if quality < 3:
            self.repetitions = 0
            self.interval_days = 1
        else:
            if self.repetitions == 0:
                self.interval_days = 1
            elif self.repetitions == 1:
                self.interval_days = 6
            else:
                self.interval_days = round(self.interval_days * self.ease_factor)
            self.repetitions += 1

        # Update ease factor (SM-2 formula)
        self.ease_factor = max(
            1.3,
            self.ease_factor + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02),
        )

        self.last_reviewed = date.today()
        self.next_review = date.today() + timedelta(days=self.interval_days)


@dataclass
class LearningGoal:
    """An active learning goal from learning/goals.md."""

    topic: str
    resources: list[str] = field(default_factory=list)
    hours_per_week: float = 0.0
    target_description: str = ""
    status: str = "active"          # active | paused | completed


class LearningParser:
    """Reads and updates learning data files."""

    def __init__(self, data_dir: Path | str = "./data/learning"):
        self.data_dir = Path(data_dir)

    def load_review_items(self) -> list[ReviewItem]:
        path = self.data_dir / "review-schedule.md"
        if not path.exists():
            return []
        try:
            return list(self._parse_review_schedule(path.read_text()))
        except Exception as e:
            logger.warning("Could not parse review-schedule.md: %s", e)
            return []

    def load_goals(self) -> list[LearningGoal]:
        path = self.data_dir / "goals.md"
        if not path.exists():
            return []
        try:
            return list(self._parse_goals(path.read_text()))
        except Exception as e:
            logger.warning("Could not parse goals.md: %s", e)
            return []

    # ── Analysis ──────────────────────────────────────────────────────────────

    def due_today(self) -> list[ReviewItem]:
        return [item for item in self.load_review_items() if item.is_due]

    def upcoming(self, days: int = 7) -> list[ReviewItem]:
        cutoff = date.today() + timedelta(days=days)
        return [
            item for item in self.load_review_items()
            if item.next_review is not None and item.next_review <= cutoff
        ]

    def study_streak(self) -> int:
        """Count consecutive days with at least one review."""
        items = self.load_review_items()
        reviewed_dates = {
            item.last_reviewed for item in items
            if item.last_reviewed is not None
        }
        streak = 0
        today = date.today()
        for i in range(60):
            check = today - timedelta(days=i)
            if check in reviewed_dates:
                streak += 1
            else:
                break
        return streak

    def summary_for_llm(self) -> str:
        """Generate a compact learning context block."""
        due = self.due_today()
        goals = [g for g in self.load_goals() if g.status == "active"]
        streak = self.study_streak()

        lines = ["## Learning Context"]
        lines.append(f"- Study streak: {streak} days")

        if due:
            lines.append(f"- Due for review today ({len(due)}):")
            for item in due[:5]:
                lines.append(f"  • {item.topic} ({item.domain})")

        if goals:
            lines.append(f"- Active learning goals ({len(goals)}):")
            for g in goals[:3]:
                lines.append(f"  • {g.topic}: {g.target_description[:60]}")

        return "\n".join(lines)

    def update_review(self, topic: str, quality: int) -> bool:
        """Update a review item after a study session. Returns True if found."""
        path = self.data_dir / "review-schedule.md"
        if not path.exists():
            return False

        items = self.load_review_items()
        found = False
        for item in items:
            if topic.lower() in item.topic.lower():
                item.review(quality)
                found = True
                break

        if found:
            self._write_review_schedule(items)
        return found

    def add_review_item(self, topic: str, domain: str = "general") -> None:
        """Add a new topic to the spaced repetition schedule."""
        item = ReviewItem(
            topic=topic,
            domain=domain,
            next_review=date.today(),
        )
        items = self.load_review_items()
        items.append(item)
        self._write_review_schedule(items)

    # ── Writers ───────────────────────────────────────────────────────────────

    def _write_review_schedule(self, items: list[ReviewItem]) -> None:
        path = self.data_dir / "review-schedule.md"
        lines = [
            "# Spaced Repetition Review Schedule",
            "",
            "| Topic | Domain | Last Reviewed | Next Review | Ease (1-5) |",
            "|-------|--------|--------------|-------------|------------|",
        ]
        for item in sorted(items, key=lambda i: i.next_review or date.today()):
            last = item.last_reviewed.isoformat() if item.last_reviewed else "never"
            nxt = item.next_review.isoformat() if item.next_review else "today"
            ease = round(item.ease_factor * 2, 0)  # Scale 1.3-2.5 → ~3-5
            lines.append(f"| {item.topic} | {item.domain} | {last} | {nxt} | {ease:.0f} |")
        path.write_text("\n".join(lines) + "\n")

    # ── Parsers ───────────────────────────────────────────────────────────────

    def _parse_review_schedule(self, content: str) -> Iterator[ReviewItem]:
        for line in content.splitlines():
            if not line.startswith("|") or "---" in line or "Topic" in line:
                continue
            parts = [p.strip() for p in line.strip("|").split("|")]
            if len(parts) < 2 or not parts[0]:
                continue

            topic = parts[0]
            domain = parts[1] if len(parts) > 1 else "general"
            last_str = parts[2] if len(parts) > 2 else ""
            next_str = parts[3] if len(parts) > 3 else ""
            ease_str = parts[4] if len(parts) > 4 else "3"

            last = self._parse_date(last_str)
            nxt = self._parse_date(next_str)

            try:
                ease_raw = float(ease_str)
                # Re-scale from display 1-5 to SM-2 1.3-2.5
                ease_factor = max(1.3, min(2.5, ease_raw / 2.0))
            except ValueError:
                ease_factor = 2.5

            yield ReviewItem(
                topic=topic,
                domain=domain,
                last_reviewed=last,
                next_review=nxt,
                ease_factor=ease_factor,
            )

    def _parse_goals(self, content: str) -> Iterator[LearningGoal]:
        """Parse goals from simple markdown with **Topic**: pattern."""
        current_topic = None
        resources = []
        hours = 0.0
        target = ""

        for line in content.splitlines():
            topic_match = re.match(r"^\*\*Topic\*\*[:\s]+(.+)", line, re.IGNORECASE)
            if not topic_match:
                # Also try "- **Topic**: X" or "### Topic"
                topic_match = re.match(r"^[-*#\s]*\*?\*?(.+?)\*?\*?$", line)
                if topic_match and line.startswith("- **"):
                    pass
                else:
                    topic_match = None

            # Simpler: parse "- **Name**: value" patterns
            resource_match = re.match(r"[-*]\s+Resources?[:\s]+(.+)", line, re.IGNORECASE)
            hours_match = re.match(r"[-*]\s+Time[:\s]+(\d+\.?\d*)", line, re.IGNORECASE)
            target_match = re.match(r"[-*]\s+Target[:\s]+(.+)", line, re.IGNORECASE)
            heading_match = re.match(r"^### (.+)", line)

            if heading_match:
                if current_topic:
                    yield LearningGoal(
                        topic=current_topic,
                        resources=resources,
                        hours_per_week=hours,
                        target_description=target,
                    )
                current_topic = heading_match.group(1).strip(" :*")
                resources, hours, target = [], 0.0, ""
            elif resource_match:
                resources = [r.strip() for r in resource_match.group(1).split(",")]
            elif hours_match:
                hours = float(hours_match.group(1))
            elif target_match:
                target = target_match.group(1).strip()

        if current_topic:
            yield LearningGoal(
                topic=current_topic,
                resources=resources,
                hours_per_week=hours,
                target_description=target,
            )

    @staticmethod
    def _parse_date(s: str) -> date | None:
        if not s or s in ("never", "today", "-", "—"):
            if s == "today":
                return date.today()
            return None
        for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
            try:
                return datetime.strptime(s.strip()[:10], fmt).date()
            except ValueError:
                continue
        return None
