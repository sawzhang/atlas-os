"""Tests for copy-on-write versioning."""

import json
import pytest
from pathlib import Path

from atlasos.persona.versioning import save_version, get_version_info, METADATA_FILE


def test_first_write_no_backup(tmp_path):
    """On first save_version with no SKILL.md, no backup file should be created."""
    skill_dir = tmp_path / "my-skill"
    skill_dir.mkdir()

    version = save_version(skill_dir)

    assert version == 1
    # No SKILL.md.v1 backup should exist (there was nothing to back up)
    assert not (skill_dir / "SKILL.md.v1").exists()


def test_second_write_creates_backup(tmp_path):
    """After writing SKILL.md, calling save_version should create SKILL.md.v1."""
    skill_dir = tmp_path / "my-skill"
    skill_dir.mkdir()

    original_content = "# Original SKILL.md content"
    (skill_dir / "SKILL.md").write_text(original_content)

    # First call with existing SKILL.md
    save_version(skill_dir)

    backup = skill_dir / "SKILL.md.v1"
    assert backup.exists()
    assert backup.read_text() == original_content


def test_version_increments(tmp_path):
    """Version number in metadata should increment from 1 to 2 on second write."""
    skill_dir = tmp_path / "my-skill"
    skill_dir.mkdir()

    # Write initial SKILL.md and call save_version
    (skill_dir / "SKILL.md").write_text("# v1 content")
    version = save_version(skill_dir)
    assert version == 2

    meta = get_version_info(skill_dir)
    assert meta["version"] == 2


def test_metadata_has_created_at(tmp_path):
    """version_metadata.json should contain a 'created_at' key."""
    skill_dir = tmp_path / "my-skill"
    skill_dir.mkdir()

    save_version(skill_dir)

    meta_path = skill_dir / METADATA_FILE
    assert meta_path.exists()
    meta = json.loads(meta_path.read_text())
    assert "created_at" in meta
