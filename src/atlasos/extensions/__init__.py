"""Atlas OS SkillEngine extensions.

These plug into SkillEngine's EventBus via the ExtensionAPI.
They activate automatically when AtlasOS starts.
"""

from atlasos.extensions.knowledge_sync import KnowledgeSyncExtension
from atlasos.extensions.value_guard import ValueGuardExtension
from atlasos.extensions.cost_tracker import CostTrackerExtension

__all__ = ["KnowledgeSyncExtension", "ValueGuardExtension", "CostTrackerExtension"]
