"""Tests for ColleagueSkillGenerator."""

import pytest
from pathlib import Path

from atlasos.persona.generator import ColleagueProfile, ColleagueSkillGenerator, WorkflowItem


@pytest.fixture
def sample_profile():
    return ColleagueProfile(
        name="fitness-coach",
        description="Personalized fitness planning and recovery optimization",
        emoji="💪",
        domain_expertise="Exercise science, nutrition timing, recovery protocols, habit formation",
        workflows=[
            WorkflowItem("training-plan", "Design progressive overload plans based on goals"),
            WorkflowItem("recovery-check", "Analyze HRV and sleep to recommend training intensity"),
            WorkflowItem("nutrition-timing", "Optimize pre/post workout nutrition"),
        ],
        tools_used=["Read", "Write"],
        communication_style="Evidence-based, enthusiastic about mechanisms, practical protocols",
        personality_tags=["analytical", "encouraging", "protocol-driven"],
        tags=["health", "fitness", "coaching"],
    )


def test_generate_skill_md_has_frontmatter(sample_profile):
    gen = ColleagueSkillGenerator()
    skill_md = gen.generate_skill_md(sample_profile)
    assert "name: fitness-coach" in skill_md
    assert "context: fork" in skill_md
    assert "user-invocable: true" in skill_md
    assert "💪" in skill_md


def test_generate_work_md_includes_workflows(sample_profile):
    gen = ColleagueSkillGenerator()
    work_md = gen.generate_work_md(sample_profile)
    assert "training-plan" in work_md
    assert "recovery-check" in work_md
    assert "Exercise science" in work_md


def test_generate_persona_md_includes_style(sample_profile):
    gen = ColleagueSkillGenerator()
    persona_md = gen.generate_persona_md(sample_profile)
    assert "Evidence-based" in persona_md
    assert "analytical" in persona_md


@pytest.mark.asyncio
async def test_write_skill_creates_files(sample_profile, tmp_path):
    gen = ColleagueSkillGenerator(output_dir=tmp_path)
    skill_dir = await gen.write_skill(sample_profile)

    assert (skill_dir / "SKILL.md").exists()
    assert (skill_dir / "work.md").exists()
    assert (skill_dir / "persona.md").exists()

    skill_content = (skill_dir / "SKILL.md").read_text()
    assert "fitness-coach" in skill_content


def test_slug_normalization():
    gen = ColleagueSkillGenerator()
    assert gen._to_slug("Fitness Coach") == "fitness-coach"
    assert gen._to_slug("My Agent!") == "my-agent"
    assert gen._to_slug("ai-assistant-v2") == "ai-assistant-v2"


def test_from_dict():
    data = {
        "name": "writing-editor",
        "description": "Prose editing and writing partner",
        "emoji": "✍️",
        "domain_expertise": "Grammar, style, clarity, structure",
        "workflows": [
            {"name": "line-edit", "description": "Sentence-level clarity improvements"},
        ],
        "communication_style": "Direct, non-precious about words",
        "tags": ["writing", "creative"],
    }
    profile = ColleagueSkillGenerator.from_dict(data)
    assert profile.name == "writing-editor"
    assert len(profile.workflows) == 1
    assert profile.workflows[0].name == "line-edit"
