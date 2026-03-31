"""Tests for ValueWeightedTaskSorter."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from atlasos.values.task_sorter import ValueWeightedTaskSorter


# ── Minimal mock data structures ───────────────────────────────────────────────

@dataclass
class _MockValue:
    name: str
    priority: int
    trigger_keywords: list[str] = field(default_factory=list)


@dataclass
class _MockTask:
    text: str
    priority: int = 3
    done: bool = False


class _MockValueProfile:
    """Minimal ValueProfile mock with health as top value."""

    def __init__(self):
        self.values = [
            _MockValue("health", 1, ["sleep", "exercise", "stress", "burnout", "tired", "energy"]),
            _MockValue("relationships", 2, ["family", "friend", "partner", "social"]),
            _MockValue("growth", 3, ["learn", "course", "book", "study", "skill"]),
            _MockValue("financial_security", 4, ["spend", "buy", "invest", "cost"]),
            _MockValue("impact", 5, ["project", "ship", "launch", "users"]),
        ]


# ── Tests ──────────────────────────────────────────────────────────────────────

def test_health_task_boosted() -> None:
    """A task mentioning 'sleep' (health keyword) should rank above a neutral task at same priority."""
    profile = _MockValueProfile()
    sorter = ValueWeightedTaskSorter(value_profile=profile)

    neutral_task = _MockTask(text="Write quarterly report", priority=3)
    health_task = _MockTask(text="Fix sleep schedule and get 8 hours", priority=3)

    sorted_tasks = sorter.sort([neutral_task, health_task])

    assert len(sorted_tasks) == 2
    # health_task should come first (lower effective_priority = 3 - 1 = 2 vs neutral = 3)
    assert sorted_tasks[0].text == health_task.text
    assert sorted_tasks[1].text == neutral_task.text


def test_done_tasks_excluded() -> None:
    """Tasks with done=True should not appear in output."""
    profile = _MockValueProfile()
    sorter = ValueWeightedTaskSorter(value_profile=profile)

    active_task = _MockTask(text="Active task", priority=2)
    done_task = _MockTask(text="Completed task", priority=1, done=True)

    sorted_tasks = sorter.sort([active_task, done_task])

    assert len(sorted_tasks) == 1
    assert sorted_tasks[0].text == "Active task"


def test_order_preserved_when_no_match() -> None:
    """Tasks with no value keywords should maintain relative priority order."""
    profile = _MockValueProfile()
    sorter = ValueWeightedTaskSorter(value_profile=profile)

    t1 = _MockTask(text="Send email to client", priority=1)
    t2 = _MockTask(text="Update spreadsheet", priority=2)
    t3 = _MockTask(text="Review pull request", priority=3)

    sorted_tasks = sorter.sort([t3, t1, t2])  # shuffle input order

    assert len(sorted_tasks) == 3
    # Should be sorted by priority ascending (no value boost)
    assert sorted_tasks[0].priority == 1
    assert sorted_tasks[1].priority == 2
    assert sorted_tasks[2].priority == 3
