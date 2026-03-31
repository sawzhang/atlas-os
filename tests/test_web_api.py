"""Tests for Atlas OS Web API (Phase 7)."""
import pytest
import httpx
from httpx import ASGITransport
import yaml


@pytest.fixture
def web_app(tmp_path):
    """Create a test web app with a temp data directory."""
    config_file = tmp_path / "atlas.yaml"
    config_file.write_text(yaml.dump({"atlas": {"data_dir": str(tmp_path)}}))

    # Clear lru_cache so each test gets a fresh config
    from atlasos.web.deps import get_config
    get_config.cache_clear()

    from atlasos.web.app import create_app
    return create_app(config_path=str(config_file))


@pytest.mark.asyncio
async def test_overview_returns_200(web_app):
    async with httpx.AsyncClient(transport=ASGITransport(app=web_app), base_url="http://test") as client:
        resp = await client.get("/api/overview")
    assert resp.status_code == 200
    data = resp.json()
    assert "tasks_today" in data
    assert "recent_tasks" in data


@pytest.mark.asyncio
async def test_overview_empty_when_no_db(web_app):
    """Overview should return zeros, not 500, when DB doesn't exist."""
    async with httpx.AsyncClient(transport=ASGITransport(app=web_app), base_url="http://test") as client:
        resp = await client.get("/api/overview")
    assert resp.status_code == 200
    data = resp.json()
    assert data["tasks_today"] == 0
    assert data["recent_tasks"] == []


@pytest.mark.asyncio
async def test_knowledge_facts_returns_200(web_app):
    async with httpx.AsyncClient(transport=ASGITransport(app=web_app), base_url="http://test") as client:
        resp = await client.get("/api/knowledge/facts?domain=health")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_knowledge_domains_returns_200(web_app):
    async with httpx.AsyncClient(transport=ASGITransport(app=web_app), base_url="http://test") as client:
        resp = await client.get("/api/knowledge/domains")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_values_conflicts_returns_200(web_app):
    async with httpx.AsyncClient(transport=ASGITransport(app=web_app), base_url="http://test") as client:
        resp = await client.get("/api/values/conflicts")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_values_drift_returns_200(web_app):
    async with httpx.AsyncClient(transport=ASGITransport(app=web_app), base_url="http://test") as client:
        resp = await client.get("/api/values/drift")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_costs_daily_returns_200(web_app):
    async with httpx.AsyncClient(transport=ASGITransport(app=web_app), base_url="http://test") as client:
        resp = await client.get("/api/costs/daily")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_costs_by_skill_returns_200(web_app):
    async with httpx.AsyncClient(transport=ASGITransport(app=web_app), base_url="http://test") as client:
        resp = await client.get("/api/costs/by_skill")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_skills_list_returns_200(web_app):
    async with httpx.AsyncClient(transport=ASGITransport(app=web_app), base_url="http://test") as client:
        resp = await client.get("/api/skills")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_skill_readme_404_for_nonexistent(web_app):
    async with httpx.AsyncClient(transport=ASGITransport(app=web_app), base_url="http://test") as client:
        resp = await client.get("/api/skills/nonexistent-skill/readme")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_html_pages_return_200(web_app):
    pages = ["/", "/knowledge", "/values", "/costs", "/skills"]
    async with httpx.AsyncClient(transport=ASGITransport(app=web_app), base_url="http://test") as client:
        for page in pages:
            resp = await client.get(page)
            assert resp.status_code == 200, f"Page {page} returned {resp.status_code}"


@pytest.mark.asyncio
async def test_skills_with_actual_skill(web_app, tmp_path):
    """Skills endpoint returns skill data when skills dir has a valid skill."""
    # Create a dummy skill
    skills_dir = tmp_path / "skills" / "test-skill"
    skills_dir.mkdir(parents=True)
    skill_md = skills_dir / "SKILL.md"
    skill_md.write_text("description: A test skill\ntags: [test, demo]\n")

    # Override config to point skills_dir to our tmp location
    from atlasos.web.deps import get_config
    get_config.cache_clear()

    config_file = tmp_path / "atlas2.yaml"
    config_file.write_text(yaml.dump({
        "atlas": {"data_dir": str(tmp_path)},
        "skills_dir": str(tmp_path / "skills"),
    }))
    from atlasos.web.app import create_app
    app = create_app(config_path=str(config_file))

    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/skills")
    assert resp.status_code == 200
    skills = resp.json()
    assert any(s["name"] == "test-skill" for s in skills)


@pytest.mark.asyncio
async def test_skill_readme_returns_content(web_app, tmp_path):
    """Skill readme endpoint returns SKILL.md content for existing skill."""
    skills_dir = tmp_path / "skills2" / "my-skill"
    skills_dir.mkdir(parents=True)
    (skills_dir / "SKILL.md").write_text("description: My skill\n# My Skill\nDoes stuff.")

    from atlasos.web.deps import get_config
    get_config.cache_clear()

    config_file = tmp_path / "atlas3.yaml"
    config_file.write_text(yaml.dump({
        "atlas": {"data_dir": str(tmp_path)},
        "skills_dir": str(tmp_path / "skills2"),
    }))
    from atlasos.web.app import create_app
    app = create_app(config_path=str(config_file))

    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/skills/my-skill/readme")
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "my-skill"
    assert "Does stuff." in data["content"]
