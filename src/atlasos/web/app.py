"""FastAPI app factory for Atlas OS web dashboard."""
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path

TEMPLATES_DIR = Path(__file__).parent / "templates"
STATIC_DIR = Path(__file__).parent / "static"


def create_app(config_path: str = "config/atlas.yaml") -> FastAPI:
    app = FastAPI(title="Atlas OS Dashboard", version="0.1.0")

    # Static files (create the dir even if empty)
    STATIC_DIR.mkdir(exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    # Store config path in app state
    app.state.config_path = config_path
    app.state.templates = templates

    # Register API routers
    from atlasos.web.api.overview import router as overview_router
    from atlasos.web.api.knowledge import router as knowledge_router
    from atlasos.web.api.values import router as values_router
    from atlasos.web.api.costs import router as costs_router
    from atlasos.web.api.skills import router as skills_router

    app.include_router(overview_router, prefix="/api")
    app.include_router(knowledge_router, prefix="/api/knowledge")
    app.include_router(values_router, prefix="/api/values")
    app.include_router(costs_router, prefix="/api/costs")
    app.include_router(skills_router, prefix="/api/skills")

    # HTML page routes
    _register_page_routes(app, templates)

    # WebSocket
    from atlasos.web.ws import router as ws_router
    app.include_router(ws_router)

    return app


def _register_page_routes(app: FastAPI, templates) -> None:
    from fastapi import Request
    from fastapi.responses import HTMLResponse

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request):
        return templates.TemplateResponse(request, "overview.html")

    @app.get("/knowledge", response_class=HTMLResponse)
    async def knowledge_page(request: Request):
        return templates.TemplateResponse(request, "knowledge.html")

    @app.get("/values", response_class=HTMLResponse)
    async def values_page(request: Request):
        return templates.TemplateResponse(request, "values.html")

    @app.get("/costs", response_class=HTMLResponse)
    async def costs_page(request: Request):
        return templates.TemplateResponse(request, "costs.html")

    @app.get("/skills", response_class=HTMLResponse)
    async def skills_page(request: Request):
        return templates.TemplateResponse(request, "skills.html")
