"""Test fixtures for Atlas OS."""

import asyncio
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def tmp_dir(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture
async def store(tmp_dir: Path):
    from atlasos.coordinator.store import CoordinatorStore
    s = CoordinatorStore(db_path=tmp_dir / "test.db")
    await s.initialize()
    yield s
    await s.close()


@pytest.fixture
def value_profile():
    from atlasos.values.profile import ValueProfile
    return ValueProfile.default()


@pytest.fixture
async def knowledge_graph(tmp_dir: Path):
    from atlasos.knowledge.graph import KnowledgeGraph
    kg = KnowledgeGraph(local_path=tmp_dir / "kg.json")
    await kg.initialize()
    return kg
