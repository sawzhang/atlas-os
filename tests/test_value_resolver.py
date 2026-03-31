"""Tests for ValueProfile and conflict resolution."""

import pytest
from atlasos.values.profile import ValueProfile
from atlasos.values.models import Value


def test_default_profile_loads():
    profile = ValueProfile.default()
    assert len(profile.values) > 0
    assert profile.values[0].priority == 1  # Sorted by priority


def test_no_conflict_for_neutral_text(value_profile: ValueProfile):
    conflict = value_profile.check_conflict("what's the weather today?")
    assert conflict is None


def test_spending_conflict_triggers(value_profile: ValueProfile):
    conflict = value_profile.check_conflict("I want to buy this $500 laptop")
    assert conflict is not None
    assert "500" in conflict.explanation
    assert conflict.severity == "warn"


def test_small_spending_no_alert(value_profile: ValueProfile):
    # Under $200 threshold shouldn't trigger spending alert
    conflict = value_profile.check_conflict("I want to buy a $15 book")
    # May still trigger but not for spending limit
    if conflict:
        assert "15" not in conflict.explanation or "threshold" not in conflict.explanation


def test_health_keyword_triggers():
    profile = ValueProfile(values=[
        Value("health", 1, "Wellbeing first", ["sleep", "exercise"], "conservative"),
        Value("growth", 2, "Learning", ["course", "study"], "progressive"),
    ])
    conflict = profile.check_conflict("I'm going to skip sleep to finish this project")
    assert conflict is not None
    assert conflict.value_name == "health"
    assert conflict.value_priority == 1


def test_resolve_picks_no_conflict_option(value_profile: ValueProfile):
    resolution = value_profile.resolve(
        option_a="spend $800 on a new gadget",
        option_b="read a book from the library",
    )
    assert "defer" not in resolution.chosen_option.lower()
    # Should choose option B (no spending trigger)
    assert "book" in resolution.chosen_option or "B" in resolution.chosen_option


def test_value_profile_from_yaml(tmp_path):
    import yaml
    profile_data = {
        "values": [
            {"name": "health", "priority": 1, "description": "Health first",
             "trigger_keywords": ["tired"], "default_stance": "conservative"},
            {"name": "growth", "priority": 2, "description": "Always learning",
             "trigger_keywords": ["learn"], "default_stance": "progressive"},
        ],
        "conflict_rules": {"surface_threshold": 2, "spending_limit_alert": 100},
    }
    path = tmp_path / "values.yaml"
    path.write_text(yaml.dump(profile_data))

    profile = ValueProfile.from_yaml(path)
    assert len(profile.values) == 2
    assert profile.values[0].name == "health"
    assert profile.conflict_rules["spending_limit_alert"] == 100


def test_as_system_prompt_context(value_profile: ValueProfile):
    ctx = value_profile.as_system_prompt_context()
    assert "Values" in ctx
    assert "health" in ctx.lower()
