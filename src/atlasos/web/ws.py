"""WebSocket broadcaster — polls DB for new tasks and pushes to clients."""
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
import asyncio
import json

router = APIRouter()


class ConnectionManager:
    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, data: dict) -> None:
        disconnected = []
        for ws in list(self.active):
            try:
                await ws.send_text(json.dumps(data))
            except Exception:
                disconnected.append(ws)
        for ws in disconnected:
            self.disconnect(ws)


manager = ConnectionManager()


@router.websocket("/ws/events")
async def websocket_endpoint(websocket: WebSocket):
    """Accept WebSocket connections and push task updates."""
    await manager.connect(websocket)
    config_path = getattr(websocket.app.state, "config_path", "config/atlas.yaml")

    last_count = 0
    try:
        while True:
            # Poll for new tasks every 5 seconds
            await asyncio.sleep(5)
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
                        current_count = len(tasks)
                        if current_count != last_count:
                            last_count = current_count
                            await manager.broadcast({
                                "type": "tasks_update",
                                "tasks_today": current_count,
                                "recent_tasks": [
                                    {
                                        "task_id": t.task_id[:8],
                                        "skill": t.skill_name,
                                        "status": t.status,
                                        "ts": t.created_at.isoformat() if t.created_at else None,
                                    }
                                    for t in tasks[:10]
                                ],
                            })
                    finally:
                        await store.close()
            except Exception:
                pass
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)
