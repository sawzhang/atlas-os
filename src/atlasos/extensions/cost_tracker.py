"""CostTrackerExtension — track LLM token usage and cost per skill per day.

Hooks into AGENT_END to record token counts. Writes to data/cost_log.jsonl.
Used by `atlas status` to show daily LLM spend.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Approximate costs per 1M tokens (USD) — update as pricing changes
MODEL_COSTS: dict[str, tuple[float, float]] = {
    # model: (input_cost_per_1m, output_cost_per_1m)
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-haiku-4-5-20251001": (0.25, 1.25),
    "claude-opus-4-6": (15.0, 75.0),
    "gpt-4o": (2.5, 10.0),
    "default": (3.0, 15.0),
}


class CostTrackerExtension:
    """Records LLM token usage after each agent session."""

    def __init__(self, data_dir: str = "./data"):
        self.log_path = Path(data_dir) / "cost_log.jsonl"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def activate(self, api: Any) -> None:
        try:
            from skillengine.events import AGENT_END
            api.on(AGENT_END, self._on_agent_end, priority=95)
            logger.info("CostTrackerExtension activated")
        except ImportError:
            logger.warning("SkillEngine not available — CostTrackerExtension disabled")

    async def _on_agent_end(self, event: Any) -> None:
        try:
            usage = getattr(event, "token_usage", None)
            if usage is None:
                return

            skill_name = getattr(event, "skill_name", "unknown") or "unknown"
            model = getattr(event, "model", "default") or "default"

            input_tokens = getattr(usage, "input_tokens", 0) or 0
            output_tokens = getattr(usage, "output_tokens", 0) or 0

            cost = self._estimate_cost(model, input_tokens, output_tokens)

            entry = {
                "ts": datetime.utcnow().isoformat(),
                "skill": skill_name,
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": round(cost, 6),
            }

            with open(self.log_path, "a") as f:
                f.write(json.dumps(entry) + "\n")

        except Exception as e:
            logger.debug("CostTracker record failed: %s", e)

    def daily_summary(self, days: int = 7) -> list[dict]:
        """Return daily cost summaries."""
        if not self.log_path.exists():
            return []

        from datetime import timedelta
        cutoff = datetime.utcnow() - timedelta(days=days)
        by_day: dict[str, dict] = {}

        try:
            with open(self.log_path) as f:
                for line in f:
                    entry = json.loads(line.strip())
                    ts = datetime.fromisoformat(entry["ts"])
                    if ts < cutoff:
                        continue
                    day = ts.strftime("%Y-%m-%d")
                    if day not in by_day:
                        by_day[day] = {"date": day, "total_cost": 0.0, "calls": 0, "skills": {}}
                    by_day[day]["total_cost"] += entry.get("cost_usd", 0)
                    by_day[day]["calls"] += 1
                    skill = entry.get("skill", "unknown")
                    by_day[day]["skills"][skill] = by_day[day]["skills"].get(skill, 0) + 1
        except Exception as e:
            logger.warning("Could not read cost log: %s", e)

        return sorted(by_day.values(), key=lambda d: d["date"], reverse=True)

    @staticmethod
    def _estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
        # Match model name prefix
        costs = MODEL_COSTS.get("default")
        for key in MODEL_COSTS:
            if key in model.lower():
                costs = MODEL_COSTS[key]
                break
        if costs is None:
            return 0.0
        input_cost, output_cost = costs
        return (input_tokens * input_cost + output_tokens * output_cost) / 1_000_000
