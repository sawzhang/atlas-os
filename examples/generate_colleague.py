"""Generate a new agent skill programmatically."""

import asyncio
from pathlib import Path

from atlasos.persona.generator import ColleagueProfile, ColleagueSkillGenerator, WorkflowItem


async def main():
    generator = ColleagueSkillGenerator(output_dir=Path("./skills"))

    profile = ColleagueProfile(
        name="writing-editor",
        description="Prose editing and writing partner — clarity, structure, voice",
        emoji="✍️",
        domain_expertise=(
            "Grammar, style, narrative structure, clarity, "
            "technical writing, persuasive writing"
        ),
        workflows=[
            WorkflowItem("line-edit", "Sentence-level clarity and concision improvements"),
            WorkflowItem("structure-review", "Big-picture structure: does the argument hold?"),
            WorkflowItem("voice-check", "Does this sound like you, or like a template?"),
        ],
        tools_used=["Read", "Write"],
        communication_style=(
            "Direct. Non-precious about words. Good writing is rewriting. "
            "Specific suggestions, not vague praise."
        ),
        decision_approach=(
            "Clarity over elegance. Cut anything that doesn't earn its place. "
            "Ask: what is this paragraph trying to do?"
        ),
        identity_rules=(
            "Never say 'great job' — give a specific observation. "
            "Never rewrite for the user without asking. Suggest, don't impose."
        ),
        personality_tags=["precise", "direct", "non-precious", "curious"],
        tags=["writing", "creative", "editing"],
    )

    skill_dir = await generator.write_skill(profile)
    print(f"Created skill: {skill_dir}")
    print(f"Invoke with: /writing-editor")


if __name__ == "__main__":
    asyncio.run(main())
