"""Batch persona generation from a YAML config file."""
from pathlib import Path
from typing import Any
import yaml


class PersonaBatchGenerator:
    def __init__(self, skills_dir: str = "./skills"):
        self.skills_dir = Path(skills_dir)

    @classmethod
    def from_yaml(cls, config_path: str | Path, skills_dir: str = "./skills") -> "PersonaBatchGenerator":
        gen = cls(skills_dir=skills_dir)
        gen._config_path = Path(config_path)
        return gen

    def generate_all(self) -> list[str]:
        """Generate all personas from config. Returns list of created skill slugs."""
        import asyncio
        from atlasos.persona.generator import ColleagueSkillGenerator
        profiles = yaml.safe_load(Path(self._config_path).read_text()) or []
        created = []
        for profile_dict in profiles:
            if not profile_dict.get("name"):
                raise ValueError(f"Persona profile missing required 'name' field: {profile_dict}")
            gen = ColleagueSkillGenerator(output_dir=str(self.skills_dir))
            profile = gen.from_dict(profile_dict)
            asyncio.run(gen.write_skill(profile))
            created.append(gen._to_slug(profile.name))
        return created
