"""Atlas OS — Personal Agent Operating System.

Run 50+ specialized AI agents coordinating your work, learning,
health, relationships, and finances.

Quick start::

    from atlasos import AtlasOS

    atlas = AtlasOS.from_config("config/atlas.yaml")
    await atlas.run()
"""

__version__ = "0.1.0"

# Lazy imports — skillengine is an optional runtime dependency
# (tests for knowledge/values/persona work without it)
def __getattr__(name: str):
    if name == "AtlasOS":
        from atlasos.os import AtlasOS
        return AtlasOS
    if name == "PersistentCoordinatorAgent":
        from atlasos.coordinator.agent import PersistentCoordinatorAgent
        return PersistentCoordinatorAgent
    if name == "RoutingRecord":
        from atlasos.coordinator.models import RoutingRecord
        return RoutingRecord
    if name == "KnowledgeGraph":
        from atlasos.knowledge.graph import KnowledgeGraph
        return KnowledgeGraph
    if name == "KnowledgeFact":
        from atlasos.knowledge.schema import KnowledgeFact
        return KnowledgeFact
    if name == "ValueProfile":
        from atlasos.values.profile import ValueProfile
        return ValueProfile
    raise AttributeError(f"module 'atlasos' has no attribute {name!r}")

__all__ = [
    "AtlasOS",
    "PersistentCoordinatorAgent",
    "RoutingRecord",
    "KnowledgeGraph",
    "KnowledgeFact",
    "ValueProfile",
]
