"""GET /api/overview — recent tasks and agent health summary."""
from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/overview")
async def get_overview(request: Request):
    """Return recent tasks, agent health summary."""
    config_path = getattr(request.app.state, "config_path", "config/atlas.yaml")

    tasks = []
    health_summary = {}

    try:
        from atlasos.web.deps import get_config, get_db_path
        config = get_config(config_path)
        db_path = get_db_path(config)

        if db_path.exists():
            from atlasos.coordinator.store import CoordinatorStore
            store = CoordinatorStore(db_path=db_path)
            await store.initialize()
            try:
                tasks = await store.get_recent_tasks(hours=24, limit=50)
                health = await store.load_latest_agent_health()
                health_summary = {
                    name: {
                        "total_calls": snap.total_calls,
                        "success_count": snap.success_count,
                        "success_rate": snap.success_rate if hasattr(snap, "success_rate") else (
                            snap.success_count / snap.total_calls if snap.total_calls else 0.0
                        ),
                        "avg_latency_ms": snap.avg_latency_ms,
                    }
                    for name, snap in health.items()
                }
            finally:
                await store.close()
    except Exception:
        pass

    return {
        "tasks_today": len(tasks),
        "agent_health": health_summary,
        "recent_tasks": [
            {
                "task_id": t.task_id[:8],
                "skill": t.skill_name,
                "status": t.status,
                "ts": t.created_at.isoformat() if t.created_at else None,
            }
            for t in tasks
        ],
    }
