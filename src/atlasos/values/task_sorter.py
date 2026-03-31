"""Value-weighted task prioritization."""
from typing import Any


class ValueWeightedTaskSorter:
    """Re-ranks tasks so those matching top-value keywords bubble up."""

    def __init__(self, value_profile: Any):
        self.profile = value_profile

    def sort(self, tasks: list) -> list:
        """Return tasks sorted by effective_priority = task.priority - value_boost.

        value_boost is 1 if any text/tag in the task matches a keyword from the
        top 3 values (by priority). Lower effective_priority = higher ranking.
        Tasks with done=True are excluded from output.
        """
        active = [t for t in tasks if not t.done]

        def effective_priority(task: Any) -> int:
            boost = 1 if self._matches_values(task.text) else 0
            return task.priority - boost

        return sorted(active, key=effective_priority)

    def _matches_values(self, task_text: str) -> bool:
        """Check if task text matches any keyword from top-3 values."""
        top3 = self.profile.values[:3]
        text_lower = task_text.lower()
        for value in top3:
            keywords = getattr(value, "trigger_keywords", getattr(value, "keywords", []))
            for kw in keywords:
                if kw.lower() in text_lower:
                    return True
        return False
