"""ValueGuardExtension — enforce personal values before tool execution.

Hooks into SkillEngine's BEFORE_TOOL_CALL event. When a tool call
involves spending, health risks, or other value-sensitive actions,
the guard checks the ValueProfile and either:
- blocks outright (severity=block)
- warns in the response (severity=warn)
- logs info (severity=info)

This is the bridge between the abstract ValueProfile and concrete agent actions.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)

# Patterns that trigger spending checks in bash commands
SPENDING_PATTERNS = [
    r"curl.*(?:payment|checkout|purchase|buy)",
    r"stripe|paypal|alipay|wechat.*pay",
    r"npm install.*--save(?! -D)",  # production dependency (has cost: maintenance)
    r"pip install(?!.*--dry)",
]

# Commands that need health/safety awareness
HEALTH_RISK_PATTERNS = [
    r"rm\s+-rf",
    r"DROP\s+TABLE",
    r"git\s+push.*--force",
    r"kubectl\s+delete",
]


class ValueGuardExtension:
    """Intercepts tool calls that may conflict with personal values."""

    def __init__(self, value_profile: Any, history_store: Any = None):
        self.profile = value_profile
        self._warn_log: list[dict] = []   # in-memory log for reporting
        self._history = history_store  # optional ValueHistoryStore

    def activate(self, api: Any) -> None:
        try:
            from skillengine.events import BEFORE_TOOL_CALL
            api.on(BEFORE_TOOL_CALL, self._check, priority=10)
            logger.info("ValueGuardExtension activated")
        except ImportError:
            logger.warning("SkillEngine not available — ValueGuardExtension disabled")

    async def _check(self, event: Any) -> Any:
        """Check tool call against value profile. Return block/warn/pass."""
        try:
            from skillengine.events import ToolCallEventResult
        except ImportError:
            return None

        tool_name = getattr(event, "tool_name", "") or ""
        args = getattr(event, "args", {}) or {}

        # Only check Bash and Write tools (the actionable ones)
        if tool_name not in ("Bash", "Write", "bash"):
            return None

        command = args.get("command", "") or args.get("content", "") or ""
        if not command:
            return None

        # Check spending patterns
        conflict = self.profile.check_conflict(command)
        if conflict:
            self._warn_log.append({
                "tool": tool_name,
                "command_preview": command[:100],
                "value": conflict.value_name,
                "severity": conflict.severity,
            })

            if self._history is not None:
                from atlasos.values.history import ConflictEvent
                self._history.append(ConflictEvent(
                    ts=datetime.utcnow().isoformat(),
                    value_name=conflict.value_name,
                    severity=conflict.severity,
                    tool_name=tool_name,
                    command_preview=command[:100],
                    explanation=conflict.explanation,
                ))

            if conflict.severity == "block":
                return ToolCallEventResult(
                    block=True,
                    reason=(
                        f"ValueGuard: blocked by '{conflict.value_name}' value "
                        f"(priority #{conflict.value_priority}). "
                        f"{conflict.explanation}"
                    ),
                )
            elif conflict.severity == "warn":
                # Append warning to command output via metadata
                logger.warning(
                    "ValueGuard warn: %s — %s", conflict.value_name, conflict.explanation
                )
                # Don't block, but inject context into args
                return ToolCallEventResult(
                    modified_args={
                        **args,
                        "_value_warning": (
                            f"⚠️ Value check: {conflict.explanation} "
                            f"({conflict.suggested_action})"
                        ),
                    }
                )

        return None

    def get_warnings(self) -> list[dict]:
        """Return recent value guard warnings for reporting."""
        return list(self._warn_log[-50:])

    def clear_warnings(self) -> None:
        self._warn_log.clear()
