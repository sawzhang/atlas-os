"""Copy-on-write versioning for generated skills."""
import json
from datetime import datetime
from pathlib import Path

METADATA_FILE = "version_metadata.json"


def save_version(skill_dir: Path) -> int:
    """If SKILL.md exists, back it up as SKILL.md.v{N} before overwriting.
    Returns the new version number."""
    skill_md = skill_dir / "SKILL.md"
    meta_path = skill_dir / METADATA_FILE

    if not skill_md.exists():
        # First write — initialize metadata
        _write_metadata(meta_path, version=1)
        return 1

    # Read current version
    meta = _read_metadata(meta_path)
    current_version = meta.get("version", 1)

    # Back up current SKILL.md
    backup_path = skill_dir / f"SKILL.md.v{current_version}"
    backup_path.write_text(skill_md.read_text())

    new_version = current_version + 1
    _write_metadata(meta_path, version=new_version, updated_at=datetime.utcnow().isoformat())
    return new_version


def get_version_info(skill_dir: Path) -> dict:
    meta_path = skill_dir / METADATA_FILE
    return _read_metadata(meta_path)


def _read_metadata(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text())
    return {"version": 1}


def _write_metadata(path: Path, version: int, updated_at: str | None = None) -> None:
    meta = _read_metadata(path)
    meta["version"] = version
    if "created_at" not in meta:
        meta["created_at"] = datetime.utcnow().isoformat()
    if updated_at:
        meta["updated_at"] = updated_at
    path.write_text(json.dumps(meta, indent=2))
