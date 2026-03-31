"""GET /api/skills, /api/skills/{name}/readme."""
from fastapi import APIRouter, Request, HTTPException

router = APIRouter()


def _get_skills_dir(request: Request):
    from atlasos.web.deps import get_config, get_skills_dir
    config_path = getattr(request.app.state, "config_path", "config/atlas.yaml")
    config = get_config(config_path)
    return get_skills_dir(config)


@router.get("")
async def list_skills(request: Request):
    """Return a list of all installed skills with metadata."""
    try:
        skills_dir = _get_skills_dir(request)
        if not skills_dir.exists():
            return []

        skills = []
        for skill_dir in sorted(skills_dir.iterdir()):
            if not skill_dir.is_dir():
                continue
            skill_md = skill_dir / "SKILL.md"
            if not skill_md.exists():
                continue

            description = ""
            tags: list[str] = []
            try:
                for line in skill_md.read_text().splitlines():
                    line = line.strip()
                    if line.startswith("description:"):
                        description = line.split(":", 1)[1].strip().strip('"')
                    elif line.startswith("tags:"):
                        raw = line.split(":", 1)[1].strip()
                        tags = [t.strip() for t in raw.strip("[]").split(",") if t.strip()]
            except Exception:
                pass

            skills.append({
                "name": skill_dir.name,
                "description": description,
                "tags": tags,
                "has_persona": (skill_dir / "persona.md").exists(),
                "has_readme": skill_md.exists(),
            })

        return skills
    except Exception:
        return []


@router.get("/{name}/readme")
async def get_skill_readme(request: Request, name: str):
    """Return the SKILL.md content for a named skill."""
    try:
        skills_dir = _get_skills_dir(request)
        skill_dir = skills_dir / name
        skill_md = skill_dir / "SKILL.md"

        if not skill_dir.exists() or not skill_md.exists():
            raise HTTPException(status_code=404, detail=f"Skill '{name}' not found")

        return {"name": name, "content": skill_md.read_text()}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))
