"""Tests for PersonaLibrary."""

import pytest
from pathlib import Path

from atlasos.persona.library import PersonaLibrary, _slugify


def test_load_catalog_returns_8_plus_entries():
    lib = PersonaLibrary()
    assert len(lib.list_all()) >= 8


def test_get_by_name_fitness_coach():
    lib = PersonaLibrary()
    result = lib.get_by_name("fitness-coach")
    assert result is not None
    assert result["name"] == "fitness-coach"


def test_get_by_partial_name():
    lib = PersonaLibrary()
    result = lib.get_by_name("fitness")
    assert result is not None
    assert "fitness" in result["name"]


def test_from_yaml_loads_custom_library(tmp_path):
    yaml_content = """\
- slug: test-persona-one
  name: test-persona-one
  description: "First test persona"
  expertise:
    - Testing
    - QA
- slug: test-persona-two
  name: test-persona-two
  description: "Second test persona"
  expertise:
    - Development
"""
    custom_yaml = tmp_path / "custom_library.yaml"
    custom_yaml.write_text(yaml_content)

    lib = PersonaLibrary.from_yaml(custom_yaml)
    entries = lib.list_all()
    assert len(entries) == 2


def test_slug_is_lowercase_hyphenated():
    slug = _slugify("Fitness Coach")
    assert slug == "fitness-coach"
