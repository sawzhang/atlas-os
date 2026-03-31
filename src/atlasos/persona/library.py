"""PersonaLibrary — catalog of pre-built persona profiles."""
from pathlib import Path
from typing import Any
import yaml

LIBRARY_PATH = Path(__file__).parent / "library.yaml"


class PersonaLibrary:
    def __init__(self, extra_path: Path | None = None):
        self._catalog: dict[str, dict] = {}
        self._load(LIBRARY_PATH)
        if extra_path and extra_path.exists():
            self._load(extra_path)

    def _load(self, path: Path) -> None:
        """Load personas from a YAML file."""
        data = yaml.safe_load(path.read_text()) or []
        for profile in data:
            slug = profile.get("slug") or _slugify(profile["name"])
            self._catalog[slug] = profile

    def list_all(self) -> list[dict]:
        """Return all catalog entries sorted by slug."""
        return sorted(self._catalog.values(), key=lambda p: p.get("slug", p["name"]))

    def get_by_name(self, name_or_slug: str) -> dict | None:
        """Look up by slug or partial name match."""
        slug = _slugify(name_or_slug)
        if slug in self._catalog:
            return self._catalog[slug]
        # Partial match
        for k, v in self._catalog.items():
            if name_or_slug.lower() in k or name_or_slug.lower() in v["name"].lower():
                return v
        return None

    @classmethod
    def from_yaml(cls, path: Path) -> "PersonaLibrary":
        """Load a custom library YAML (no built-in profiles)."""
        lib = cls.__new__(cls)
        lib._catalog = {}
        lib._load(path)
        return lib


def _slugify(name: str) -> str:
    import re
    return re.sub(r"[^a-z0-9-]", "-", name.lower()).strip("-")
