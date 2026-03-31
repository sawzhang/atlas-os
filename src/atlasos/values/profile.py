"""ValueProfile — ranked personal value system for conflict resolution.

When agents recommend competing actions (spend money vs save, push harder vs rest),
the ValueProfile resolves the conflict based on the user's stated priorities.

Usage::

    profile = ValueProfile.from_yaml("config/value_profile.yaml")

    # Check if a task description triggers a value concern
    conflict = profile.check_conflict("I want to buy this $500 course on machine learning")
    if conflict:
        print(conflict.explanation)  # "This involves spending. Your top value is financial_security..."
"""

from __future__ import annotations

import logging
from pathlib import Path

import yaml

from atlasos.values.models import Resolution, Value, ValueConflict

logger = logging.getLogger(__name__)


class ValueProfile:
    """Ranked personal value system."""

    def __init__(self, values: list[Value], conflict_rules: dict | None = None):
        # Sort by priority (1 = highest)
        self.values = sorted(values, key=lambda v: v.priority)
        self.conflict_rules = conflict_rules or {
            "surface_threshold": 2,
            "auto_resolve_threshold": 3,
            "spending_limit_alert": 200,
        }

    @classmethod
    def from_yaml(cls, path: Path | str) -> ValueProfile:
        path = Path(path)
        if not path.exists():
            logger.warning("Value profile not found at %s — using defaults", path)
            return cls.default()

        data = yaml.safe_load(path.read_text())
        values = [
            Value(
                name=v["name"],
                priority=v["priority"],
                description=v.get("description", ""),
                trigger_keywords=v.get("trigger_keywords", []),
                default_stance=v.get("default_stance", "balanced"),
            )
            for v in data.get("values", [])
        ]
        return cls(values=values, conflict_rules=data.get("conflict_rules"))

    @classmethod
    def default(cls) -> ValueProfile:
        """Sensible defaults for a general user."""
        return cls(
            values=[
                Value("health", 1, "Physical and mental wellbeing", ["sleep", "exercise", "stress"]),
                Value("relationships", 2, "Deep connections", ["family", "friend", "partner"]),
                Value("growth", 3, "Continuous learning", ["learn", "course", "study"]),
                Value("financial_security", 4, "Financial stability", ["spend", "buy", "invest"]),
                Value("impact", 5, "Meaningful work", ["project", "ship", "launch"]),
            ]
        )

    def check_conflict(self, text: str) -> ValueConflict | None:
        """Detect if a text triggers a value tension.

        Returns a ValueConflict if a high-priority value is implicated,
        None if no significant conflict detected.
        """
        text_lower = text.lower()
        triggered: list[tuple[Value, list[str]]] = []

        for value in self.values:
            matched = [kw for kw in value.trigger_keywords if kw in text_lower]
            if matched:
                triggered.append((value, matched))

        if not triggered:
            return None

        # Surface the highest-priority (lowest priority number) triggered value
        top_value, keywords = triggered[0]

        # Check spending threshold
        spending_limit = self.conflict_rules.get("spending_limit_alert", 200)
        amount = self._extract_amount(text)
        if amount and amount > spending_limit:
            return ValueConflict(
                value_name=top_value.name,
                value_priority=top_value.priority,
                explanation=(
                    f"This involves spending ${amount:.0f}, which exceeds your alert threshold "
                    f"(${spending_limit}). Your #{top_value.priority} value is '{top_value.name}'."
                ),
                severity="warn",
                suggested_action="Review your budget before proceeding.",
            )

        # General value tension
        if top_value.priority <= 2 and top_value.default_stance == "conservative":
            return ValueConflict(
                value_name=top_value.name,
                value_priority=top_value.priority,
                explanation=(
                    f"This touches your '{top_value.name}' value (priority #{top_value.priority}). "
                    f"Triggered by: {', '.join(keywords)}."
                ),
                severity="info",
            )

        return None

    def resolve(self, option_a: str, option_b: str, context: str = "") -> Resolution:
        """Given two competing actions, pick one based on value priorities."""
        conflict_a = self.check_conflict(option_a)
        conflict_b = self.check_conflict(option_b)

        # If only one triggers a conflict, choose the other
        if conflict_a and not conflict_b:
            return Resolution(
                chosen_option=option_b,
                reasoning=(
                    f"Option A conflicts with your '{conflict_a.value_name}' value. "
                    f"Option B has no value conflict."
                ),
                value_applied=conflict_a.value_name,
            )

        if conflict_b and not conflict_a:
            return Resolution(
                chosen_option=option_a,
                reasoning=(
                    f"Option B conflicts with your '{conflict_b.value_name}' value. "
                    f"Option A has no value conflict."
                ),
                value_applied=conflict_b.value_name,
            )

        # Both or neither trigger conflicts — defer to user
        return Resolution(
            chosen_option="defer_to_user",
            reasoning="Both options are consistent with your values. Choose based on context.",
            value_applied="none",
            confidence=0.5,
        )

    def as_system_prompt_context(self) -> str:
        """Format values for injection into LLM system prompts."""
        lines = ["## Your Personal Values (in priority order)"]
        for v in self.values:
            lines.append(f"{v.priority}. **{v.name}**: {v.description}")
        lines.append(
            "\nWhen making recommendations, prioritize these values. "
            "If a recommendation conflicts with a high-priority value, flag it explicitly."
        )
        return "\n".join(lines)

    @staticmethod
    def _extract_amount(text: str) -> float | None:
        """Try to extract a dollar amount from text."""
        import re
        patterns = [r"\$(\d+(?:,\d{3})*(?:\.\d{2})?)", r"(\d+(?:,\d{3})*)\s*(?:dollars|USD)"]
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    return float(match.group(1).replace(",", ""))
                except ValueError:
                    pass
        return None
