"""GET /api/costs/daily, /api/costs/by_skill."""
from fastapi import APIRouter, Request

router = APIRouter()


def _get_data_dir(request: Request):
    from atlasos.web.deps import get_config, get_data_dir
    config_path = getattr(request.app.state, "config_path", "config/atlas.yaml")
    config = get_config(config_path)
    return get_data_dir(config)


@router.get("/daily")
async def get_daily_costs(request: Request, days: int = 30):
    """Return daily cost summary for the last N days."""
    try:
        data_dir = _get_data_dir(request)
        from atlasos.extensions.cost_tracker import CostTrackerExtension
        tracker = CostTrackerExtension(data_dir=str(data_dir))
        daily = tracker.daily_summary(days=days)
        # Convert skills dict to list for JSON serialization
        result = []
        for row in daily:
            result.append({
                "date": row["date"],
                "total_cost": round(row["total_cost"], 6),
                "calls": row["calls"],
                "skills": row["skills"],
            })
        return result
    except Exception:
        return []


@router.get("/by_skill")
async def get_costs_by_skill(request: Request, days: int = 30):
    """Return aggregated cost per skill over the last N days."""
    try:
        data_dir = _get_data_dir(request)
        from atlasos.extensions.cost_tracker import CostTrackerExtension
        import json
        from datetime import datetime, timedelta

        tracker = CostTrackerExtension(data_dir=str(data_dir))
        log_path = tracker.log_path

        if not log_path.exists():
            return []

        cutoff = datetime.utcnow() - timedelta(days=days)
        by_skill: dict[str, dict] = {}

        with open(log_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    ts = datetime.fromisoformat(entry["ts"])
                    if ts < cutoff:
                        continue
                    skill = entry.get("skill", "unknown")
                    if skill not in by_skill:
                        by_skill[skill] = {"skill": skill, "total_cost": 0.0, "calls": 0,
                                           "input_tokens": 0, "output_tokens": 0}
                    by_skill[skill]["total_cost"] += entry.get("cost_usd", 0)
                    by_skill[skill]["calls"] += 1
                    by_skill[skill]["input_tokens"] += entry.get("input_tokens", 0)
                    by_skill[skill]["output_tokens"] += entry.get("output_tokens", 0)
                except Exception:
                    continue

        result = sorted(by_skill.values(), key=lambda x: -x["total_cost"])
        for row in result:
            row["total_cost"] = round(row["total_cost"], 6)
        return result
    except Exception:
        return []
