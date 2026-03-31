"""Tests for PersonaBatchGenerator."""

import pytest
from pathlib import Path

from atlasos.persona.batch import PersonaBatchGenerator


MINIMAL_PROFILES_YAML = """\
- name: batch-test-alpha
  description: "First batch test persona"
  emoji: "🅰️"
  domain_expertise: "Alpha domain expertise"
  communication_style: "Direct"
- name: batch-test-beta
  description: "Second batch test persona"
  emoji: "🅱️"
  domain_expertise: "Beta domain expertise"
  communication_style: "Warm"
"""

MISSING_NAME_YAML = """\
- description: "A persona without a name"
  domain_expertise: "Something"
"""


def test_batch_generates_all_skills(tmp_path):
    config_path = tmp_path / "profiles.yaml"
    config_path.write_text(MINIMAL_PROFILES_YAML)

    gen = PersonaBatchGenerator.from_yaml(config_path, skills_dir=str(tmp_path / "skills"))
    created = gen.generate_all()

    assert len(created) == 2
    assert "batch-test-alpha" in created
    assert "batch-test-beta" in created


def test_missing_name_raises_value_error(tmp_path):
    config_path = tmp_path / "bad_profiles.yaml"
    config_path.write_text(MISSING_NAME_YAML)

    gen = PersonaBatchGenerator.from_yaml(config_path, skills_dir=str(tmp_path / "skills"))
    with pytest.raises(ValueError, match="missing required 'name' field"):
        gen.generate_all()


def test_generated_skill_has_skill_md(tmp_path):
    config_path = tmp_path / "profiles.yaml"
    config_path.write_text(MINIMAL_PROFILES_YAML)

    skills_dir = tmp_path / "skills"
    gen = PersonaBatchGenerator.from_yaml(config_path, skills_dir=str(skills_dir))
    created = gen.generate_all()

    for slug in created:
        skill_md = skills_dir / slug / "SKILL.md"
        assert skill_md.exists(), f"SKILL.md missing for {slug}"
