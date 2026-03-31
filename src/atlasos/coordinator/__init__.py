from atlasos.coordinator.models import AgentHealthSnapshot, CoordinatorTask, RoutingRecord
from atlasos.coordinator.store import CoordinatorStore

__all__ = [
    "PersistentCoordinatorAgent",
    "CoordinatorStore",
    "RoutingRecord",
    "AgentHealthSnapshot",
    "CoordinatorTask",
]

def __getattr__(name: str):
    if name == "PersistentCoordinatorAgent":
        from atlasos.coordinator.agent import PersistentCoordinatorAgent
        return PersistentCoordinatorAgent
    raise AttributeError(f"module 'atlasos.coordinator' has no attribute {name!r}")
