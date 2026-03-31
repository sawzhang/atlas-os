"""Shared dependencies for FastAPI routes."""
from pathlib import Path
from functools import lru_cache
import yaml


@lru_cache(maxsize=1)
def get_config(config_path: str = "config/atlas.yaml") -> dict:
    p = Path(config_path)
    return yaml.safe_load(p.read_text()) if p.exists() else {}


def get_data_dir(config: dict | None = None) -> Path:
    cfg = config or {}
    return Path(cfg.get("atlas", {}).get("data_dir", "./data"))


def get_db_path(config: dict | None = None) -> Path:
    return get_data_dir(config) / "atlas.db"


def get_skills_dir(config: dict | None = None) -> Path:
    cfg = config or {}
    return Path(cfg.get("skills_dir", "./skills"))
