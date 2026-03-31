"""GET /api/values/conflicts, /api/values/drift."""
from fastapi import APIRouter, Request
from datetime import datetime, timedelta

router = APIRouter()


def _get_data_dir(request: Request):
    from atlasos.web.deps import get_config, get_data_dir
    config_path = getattr(request.app.state, "config_path", "config/atlas.yaml")
    config = get_config(config_path)
    return get_data_dir(config)


@router.get("/conflicts")
async def get_conflicts(request: Request, days: int = 30):
    """Return recent value conflict events."""
    try:
        data_dir = _get_data_dir(request)
        from atlasos.values.history import ValueHistoryStore
        store = ValueHistoryStore(data_dir=str(data_dir))
        cutoff = datetime.utcnow() - timedelta(days=days)
        events = store.load_since(cutoff)
        return [
            {
                "ts": e.ts,
                "value_name": e.value_name,
                "severity": e.severity,
                "tool_name": e.tool_name,
                "command_preview": e.command_preview,
                "explanation": e.explanation,
            }
            for e in events
        ]
    except Exception:
        return []


@router.get("/drift")
async def get_drift(request: Request, days: int = 30):
    """Return per-value drift scores."""
    try:
        data_dir = _get_data_dir(request)
        from atlasos.values.history import ValueHistoryStore
        from atlasos.values.drift import compute_drift
        store = ValueHistoryStore(data_dir=str(data_dir))
        events = store.load_all()
        reports = compute_drift(events, days=days)
        return [
            {
                "value_name": r.value_name,
                "warned_count": r.warned_count,
                "blocked_count": r.blocked_count,
                "drift_score": r.drift_score,
                "alignment_pct": round((1 - r.drift_score) * 100, 1),
            }
            for r in reports
        ]
    except Exception:
        return []
