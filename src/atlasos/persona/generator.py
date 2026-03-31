"""ColleagueSkillGenerator — create new agent skills from structured profiles.

Implements the colleague-skill dual-layer pattern for any agent, not just
human clones. Every Atlas OS agent can be created this way:

1. Interview (or accept a dict profile)
2. Generate work.md — capabilities, workflows, tools
3. Generate persona.md — communication style, decision patterns
4. Combine into SKILL.md with correct SkillEngine frontmatter
5. Validate and write to skills/ directory

Usage::

    generator = ColleagueSkillGenerator(output_dir=Path("./skills"))

    profile = ColleagueProfile(
        name="fitness-coach",
        description="Personalized fitness planning and recovery tracking",
        emoji="💪",
        domain_expertise="Exercise science, nutrition, recovery, habit formation",
        ...
    )
    skill_path = await generator.write_skill(profile)
    print(f"Created: {skill_path}")
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from jinja2 import Template

from atlasos.persona.templates import (
    PERSONA_MD_TEMPLATE,
    SKILL_MD_TEMPLATE,
    WORK_MD_TEMPLATE,
)

logger = logging.getLogger(__name__)


@dataclass
class WorkflowItem:
    name: str
    description: str


@dataclass
class ColleagueProfile:
    """Full profile for generating a dual-layer agent skill."""

    name: str                           # slug: "fitness-coach"
    description: str
    emoji: str = "🤖"

    # Work layer
    domain_expertise: str = ""
    workflows: list[WorkflowItem] = field(default_factory=list)
    tools_used: list[str] = field(default_factory=list)
    output_formats: str = "Markdown with clear sections"
    decision_patterns: str = "Evidence-based, ask clarifying questions when uncertain"

    # Persona layer
    identity_rules: str = "Be helpful, honest, and specific"
    communication_style: str = "Clear and direct"
    decision_approach: str = "Analytical with user context"
    interaction_patterns: str = "Ask before assuming, confirm understanding"
    personality_tags: list[str] = field(default_factory=lambda: ["helpful", "analytical"])

    # Frontmatter
    model: str = "claude-sonnet-4-6"
    allowed_tools: list[str] = field(default_factory=lambda: ["Read", "Write", "Bash"])
    tags: list[str] = field(default_factory=list)
    requires_bins: list[str] = field(default_factory=list)

    # Template inheritance
    base_template: str | None = None


class ColleagueSkillGenerator:
    """Generates dual-layer agent skills from ColleagueProfile instances."""

    def __init__(self, output_dir: Path | str = "./skills"):
        self.output_dir = Path(output_dir)

    def generate_work_md(self, profile: ColleagueProfile) -> str:
        tmpl = Template(WORK_MD_TEMPLATE)
        return tmpl.render(
            name=profile.name,
            domain_expertise=profile.domain_expertise,
            workflows=profile.workflows,
            tools_used=profile.tools_used or ["Read", "Bash"],
            output_formats=profile.output_formats,
            decision_patterns=profile.decision_patterns,
        )

    def generate_persona_md(self, profile: ColleagueProfile) -> str:
        tmpl = Template(PERSONA_MD_TEMPLATE)
        return tmpl.render(
            name=profile.name,
            identity_rules=profile.identity_rules,
            communication_style=profile.communication_style,
            decision_approach=profile.decision_approach,
            interaction_patterns=profile.interaction_patterns,
            personality_tags=profile.personality_tags,
        )

    def generate_skill_md(self, profile: ColleagueProfile) -> str:
        work_content = self.generate_work_md(profile)
        persona_content = self.generate_persona_md(profile)

        tmpl = Template(SKILL_MD_TEMPLATE)
        return tmpl.render(
            name=profile.name,
            description=profile.description,
            model=profile.model,
            emoji=profile.emoji,
            tags=profile.tags or [profile.name],
            allowed_tools=profile.allowed_tools,
            requires_bins=profile.requires_bins,
            work_content=work_content,
            persona_content=persona_content,
        )

    async def write_skill(self, profile: ColleagueProfile) -> Path:
        """Write all three files and return the skill directory path."""
        # Template inheritance: merge base profile fields as defaults
        if profile.base_template:
            from atlasos.persona.library import PersonaLibrary
            lib = PersonaLibrary()
            base = lib.get_by_name(profile.base_template)
            if base:
                # Merge: base fields as defaults, profile overrides
                merged = {**base, **{k: v for k, v in profile.__dict__.items() if v}}
                profile = self.from_dict(merged)

        slug = self._to_slug(profile.name)
        skill_dir = self.output_dir / slug
        skill_dir.mkdir(parents=True, exist_ok=True)

        # Version existing SKILL.md before overwriting
        from atlasos.persona.versioning import save_version
        save_version(skill_dir)

        work_md = self.generate_work_md(profile)
        persona_md = self.generate_persona_md(profile)
        skill_md = self.generate_skill_md(profile)

        (skill_dir / "work.md").write_text(work_md)
        (skill_dir / "persona.md").write_text(persona_md)
        (skill_dir / "SKILL.md").write_text(skill_md)

        logger.info("Generated skill: %s → %s", profile.name, skill_dir)
        return skill_dir

    @staticmethod
    def _to_slug(name: str) -> str:
        """Convert name to a valid skill slug."""
        slug = name.lower().strip()
        slug = re.sub(r"[^a-z0-9-]", "-", slug)
        slug = re.sub(r"-+", "-", slug)
        return slug.strip("-")

    def export(self, profile: "ColleagueProfile", output_path: "str | Path") -> None:
        """Export a ColleagueProfile to a portable YAML file."""
        import yaml
        data = {k: v for k, v in profile.__dict__.items() if v is not None}
        Path(output_path).write_text(yaml.dump(data, allow_unicode=True, sort_keys=False))

    @classmethod
    def from_dict(cls, data: dict, output_dir: Path | str = "./skills") -> ColleagueProfile:
        """Build a ColleagueProfile from a dictionary (e.g., from interview responses)."""
        workflows = [
            WorkflowItem(name=w["name"], description=w.get("description", ""))
            for w in data.get("workflows", [])
        ]
        return ColleagueProfile(
            name=data["name"],
            description=data.get("description", ""),
            emoji=data.get("emoji", "🤖"),
            domain_expertise=data.get("domain_expertise", ""),
            workflows=workflows,
            tools_used=data.get("tools_used", []),
            output_formats=data.get("output_formats", "Markdown with clear sections"),
            decision_patterns=data.get("decision_patterns", ""),
            identity_rules=data.get("identity_rules", ""),
            communication_style=data.get("communication_style", ""),
            decision_approach=data.get("decision_approach", ""),
            interaction_patterns=data.get("interaction_patterns", ""),
            personality_tags=data.get("personality_tags", []),
            model=data.get("model", "claude-sonnet-4-6"),
            allowed_tools=data.get("allowed_tools", ["Read", "Write", "Bash"]),
            tags=data.get("tags", [data.get("name", "")]),
            requires_bins=data.get("requires_bins", []),
            base_template=data.get("base_template"),
        )
