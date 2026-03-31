"""Atlas OS CLI — `atlas` command."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from atlasos.cli_knowledge import knowledge_app
from atlasos.cli_values import values_app

app = typer.Typer(
    name="atlas",
    help="Atlas OS — Personal Agent Operating System",
    no_args_is_help=True,
)
app.add_typer(knowledge_app, name="knowledge")
app.add_typer(values_app, name="values")
console = Console()


def _setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
        datefmt="%H:%M:%S",
    )


def _load_config(config_path: str) -> dict:
    try:
        import yaml
        p = Path(config_path)
        return yaml.safe_load(p.read_text()) if p.exists() else {}
    except Exception:
        return {}


def _db_path(config_path: str) -> Path:
    cfg = _load_config(config_path)
    data_dir = Path(cfg.get("atlas", {}).get("data_dir", "./data"))
    return data_dir / "atlas.db"


# ── Main Commands ──────────────────────────────────────────────────────────────

@app.command()
def run(
    config: str = typer.Option("config/atlas.yaml", "--config", "-c", help="Config file path"),
    log_level: str = typer.Option("INFO", "--log", "-l", help="Log level"),
) -> None:
    """Start Atlas OS — coordinator + scheduler."""
    _setup_logging(log_level)
    from atlasos.os import AtlasOS

    console.print("[bold green]Starting Atlas OS...[/bold green]")
    os_instance = AtlasOS.from_config(config)
    asyncio.run(os_instance.run())


@app.command()
def ask(
    query: str = typer.Argument(..., help="What to ask"),
    skill: Optional[str] = typer.Option(None, "--skill", "-s", help="Target skill name"),
    config: str = typer.Option("config/atlas.yaml", "--config", "-c"),
) -> None:
    """Send a one-shot query through the coordinator."""
    _setup_logging("WARNING")
    from atlasos.os import AtlasOS

    async def _ask():
        os_instance = AtlasOS.from_config(config)
        await os_instance.startup()
        result = await os_instance.ask(query, skill=skill)
        console.print(result)
        await os_instance.shutdown()

    asyncio.run(_ask())


@app.command()
def status(
    config: str = typer.Option("config/atlas.yaml", "--config", "-c"),
) -> None:
    """Show Atlas OS status: recent tasks and agent health."""
    _setup_logging("WARNING")

    async def _status():
        from atlasos.coordinator.store import CoordinatorStore

        db_path = _db_path(config)
        if not db_path.exists():
            console.print("[yellow]Atlas OS has not been run yet. No data found.[/yellow]")
            console.print("Run [cyan]atlas init[/cyan] to set up your data directory.")
            return

        store = CoordinatorStore(db_path=db_path)
        await store.initialize()
        tasks = await store.get_recent_tasks(hours=24, limit=10)
        health = await store.load_latest_agent_health()

        table = Table(title="Recent Tasks (last 24h)", show_lines=False)
        table.add_column("Task ID", style="dim", max_width=10)
        table.add_column("Skill", style="cyan")
        table.add_column("Status")
        table.add_column("Agent", style="white")
        table.add_column("Time", style="dim")

        for task in tasks:
            style = "green" if task.status == "completed" else "red"
            ts = task.created_at.strftime("%H:%M") if task.created_at else "—"
            table.add_row(
                task.task_id[:8],
                task.skill_name,
                f"[{style}]{task.status}[/{style}]",
                task.routed_to or "—",
                ts,
            )
        console.print(table)

        if health:
            h_table = Table(title="Agent Health")
            h_table.add_column("Agent", style="cyan")
            h_table.add_column("Success Rate", style="green")
            h_table.add_column("Avg Latency")
            h_table.add_column("Total Calls")
            for name, snap in health.items():
                h_table.add_row(
                    name,
                    f"{snap.success_rate:.0%}",
                    f"{snap.avg_latency_ms:.0f}ms",
                    str(snap.total_calls),
                )
            console.print(h_table)

        await store.close()

        # Cost tracking summary
        _show_cost_summary(db_path.parent)

    asyncio.run(_status())


def _show_cost_summary(data_dir: Path) -> None:
    """Show LLM cost summary from cost_log.jsonl."""
    from atlasos.extensions.cost_tracker import CostTrackerExtension

    tracker = CostTrackerExtension(data_dir=str(data_dir))
    daily = tracker.daily_summary(days=7)
    if not daily:
        return

    cost_table = Table(title="LLM Cost (last 7 days)")
    cost_table.add_column("Date", style="dim")
    cost_table.add_column("Calls", style="cyan")
    cost_table.add_column("Cost (USD)", style="yellow")
    cost_table.add_column("Top Skills", style="white")

    for row in daily:
        top_skills = ", ".join(
            f"{k}×{v}"
            for k, v in sorted(row["skills"].items(), key=lambda x: -x[1])[:3]
        )
        cost_table.add_row(
            row["date"],
            str(row["calls"]),
            f"${row['total_cost']:.4f}",
            top_skills or "—",
        )
    console.print(cost_table)


@app.command()
def init(
    config: str = typer.Option("config/atlas.yaml", "--config", "-c"),
    force: bool = typer.Option(False, "--force", help="Overwrite existing files"),
) -> None:
    """Initialize Atlas OS data directory with template files."""
    cfg = _load_config(config)
    data_dir = Path(cfg.get("atlas", {}).get("data_dir", "./data"))
    _init_data_dir(data_dir, force=force)



# ── Serve Command ─────────────────────────────────────────────────────────────

@app.command("serve")
def serve(
    host: str = typer.Option("127.0.0.1", "--host", "-H"),
    port: int = typer.Option(4242, "--port", "-p"),
    config: str = typer.Option("config/atlas.yaml", "--config", "-c"),
    reload: bool = typer.Option(False, "--reload", help="Auto-reload on code changes"),
) -> None:
    """Start the Atlas OS web dashboard."""
    try:
        import uvicorn
    except ImportError:
        console.print("[red]Web dependencies not installed.[/red]")
        console.print("Run: [cyan]uv pip install 'atlas-os[web]'[/cyan]")
        raise typer.Exit(1)

    try:
        from atlasos.web.app import create_app
    except ImportError as e:
        console.print(f"[red]Failed to load web module: {e}[/red]")
        raise typer.Exit(1)

    console.print(f"[green]Atlas OS Dashboard[/green] → http://{host}:{port}")

    if reload:
        uvicorn.run(
            "atlasos.web.app:create_app",
            factory=True, host=host, port=port, reload=True,
        )
    else:
        app_instance = create_app(config_path=config)
        uvicorn.run(app_instance, host=host, port=port)


# ── Skill Subcommands ──────────────────────────────────────────────────────────

@app.command("skill")
def skill_command(
    action: str = typer.Argument(..., help="Action: new | list"),
    name: Optional[str] = typer.Argument(None, help="Skill name (for 'new')"),
    skills_dir: str = typer.Option("./skills", "--dir", "-d", help="Skills directory"),
) -> None:
    """Manage skills. Use 'atlas skill new' to create a skill interactively."""
    if action == "list":
        _list_skills(skills_dir)
    elif action == "new":
        _create_skill_interactive(skills_dir, name)
    else:
        console.print(f"[red]Unknown action: {action}. Use 'new' or 'list'.[/red]")
        raise typer.Exit(1)


# ── Jobs Subcommands ───────────────────────────────────────────────────────────

@app.command("jobs")
def jobs_command(
    action: str = typer.Argument("list", help="Action: list | enable | disable | trigger | history"),
    job_id: Optional[str] = typer.Argument(None, help="Job ID"),
    config: str = typer.Option("config/atlas.yaml", "--config", "-c"),
) -> None:
    """Manage scheduled jobs.

    \b
    Examples:
      atlas jobs list
      atlas jobs enable builtin-health-checkin
      atlas jobs disable builtin-health-checkin
      atlas jobs trigger builtin-daily-brief
      atlas jobs history builtin-daily-brief
    """
    _setup_logging("WARNING")
    db_path = _db_path(config)

    if action == "list":
        asyncio.run(_jobs_list(db_path))
    elif action == "enable":
        if not job_id:
            console.print("[red]Provide a job ID: atlas jobs enable <job-id>[/red]")
            raise typer.Exit(1)
        asyncio.run(_jobs_set_enabled(db_path, job_id, True))
    elif action == "disable":
        if not job_id:
            console.print("[red]Provide a job ID: atlas jobs disable <job-id>[/red]")
            raise typer.Exit(1)
        asyncio.run(_jobs_set_enabled(db_path, job_id, False))
    elif action == "trigger":
        if not job_id:
            console.print("[red]Provide a job ID: atlas jobs trigger <job-id>[/red]")
            raise typer.Exit(1)
        asyncio.run(_jobs_trigger(db_path, job_id))
    elif action == "history":
        asyncio.run(_jobs_history(db_path, job_id))
    else:
        console.print(f"[red]Unknown action: {action}[/red]")
        raise typer.Exit(1)


# ── Jobs Helpers ───────────────────────────────────────────────────────────────

async def _jobs_list(db_path: Path) -> None:
    from atlasos.scheduler.cron_runner import CronRunner

    runner = CronRunner(db_path=db_path)
    await runner.initialize(seed_defaults=True)

    table = Table(title="Scheduled Jobs", show_lines=False)
    table.add_column("ID", style="dim")
    table.add_column("Skill", style="cyan")
    table.add_column("Schedule", style="white")
    table.add_column("Enabled")
    table.add_column("Last Run", style="dim")
    table.add_column("Next Run", style="dim")
    table.add_column("Description")

    for job in sorted(runner.list_jobs(), key=lambda j: j.job_id):
        enabled_str = "[green]✓[/green]" if job.enabled else "[dim]✗[/dim]"
        last = job.last_run_at.strftime("%m-%d %H:%M") if job.last_run_at else "never"
        nxt = job.next_run_at.strftime("%m-%d %H:%M") if job.next_run_at else "—"
        table.add_row(
            job.job_id,
            job.skill_name,
            job.cron_expr,
            enabled_str,
            last,
            nxt,
            job.description[:50] + ("…" if len(job.description) > 50 else ""),
        )

    console.print(table)
    await runner.stop()


async def _jobs_set_enabled(db_path: Path, job_id: str, enabled: bool) -> None:
    from atlasos.scheduler.cron_runner import CronRunner

    runner = CronRunner(db_path=db_path)
    await runner.initialize(seed_defaults=False)

    if job_id not in {j.job_id for j in runner.list_jobs()}:
        console.print(f"[red]Job not found: {job_id}[/red]")
        await runner.stop()
        return

    if enabled:
        await runner.enable_job(job_id)
        console.print(f"[green]✓ Enabled:[/green] {job_id}")
    else:
        await runner.disable_job(job_id)
        console.print(f"[dim]✗ Disabled:[/dim] {job_id}")

    await runner.stop()


async def _jobs_trigger(db_path: Path, job_id: str) -> None:
    """Manually fire a job now (without waiting for its schedule).

    Note: without SkillEngine running, this routes through a stub.
    For full execution, use `atlas run` and the coordinator.
    """
    from atlasos.scheduler.cron_runner import CronRunner

    runner = CronRunner(db_path=db_path)
    await runner.initialize(seed_defaults=False)

    if job_id not in {j.job_id for j in runner.list_jobs()}:
        console.print(f"[red]Job not found: {job_id}[/red]")
        await runner.stop()
        return

    console.print(f"[cyan]Triggering:[/cyan] {job_id}…")

    # Stub callback when coordinator is not running
    async def _stub_callback(req):
        skill = getattr(req, "skill_name", "?")
        prompt = getattr(req, "input_text", "")
        console.print(f"\n[dim]Would invoke skill '[cyan]{skill}[/cyan]' with:[/dim]")
        console.print(f"[white]{prompt[:300]}[/white]")
        return type("Resp", (), {"status": type("S", (), {"value": "completed"})(), "output": "(stub)"})()

    runner._task_callback = _stub_callback
    result = await runner.trigger_now(job_id)

    if result:
        style = "green" if result.success else "red"
        console.print(f"\n[{style}]{'✓ Success' if result.success else '✗ Failed'}[/{style}] "
                      f"({result.duration_ms:.0f}ms)")

    await runner.stop()


async def _jobs_history(db_path: Path, job_id: str | None) -> None:
    from atlasos.scheduler.job_store import JobStore

    store = JobStore(db_path=db_path)
    await store.initialize()
    results = await store.get_history(job_id=job_id, limit=20)

    if not results:
        console.print("[yellow]No job history found.[/yellow]")
        return

    table = Table(title=f"Job History{f': {job_id}' if job_id else ''}")
    table.add_column("Job ID", style="dim")
    table.add_column("Run At", style="dim")
    table.add_column("Status")
    table.add_column("Duration")
    table.add_column("Output / Error")

    for r in results:
        style = "green" if r.success else "red"
        ts = r.run_at.strftime("%m-%d %H:%M") if r.run_at else "—"
        detail = (r.output or r.error or "—")[:60]
        table.add_row(
            r.job_id,
            ts,
            f"[{style}]{'ok' if r.success else 'fail'}[/{style}]",
            f"{r.duration_ms:.0f}ms",
            detail,
        )
    console.print(table)


# ── Skill Helpers ──────────────────────────────────────────────────────────────

def _list_skills(skills_dir: str) -> None:
    skills_path = Path(skills_dir)
    if not skills_path.exists():
        console.print(f"[yellow]No skills directory at {skills_dir}[/yellow]")
        return

    table = Table(title="Atlas OS Skills", show_lines=False)
    table.add_column("Name", style="cyan")
    table.add_column("Description")
    table.add_column("Persona", style="green")

    for skill_dir in sorted(skills_path.iterdir()):
        if not skill_dir.is_dir():
            continue
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            continue

        description = "—"
        has_persona = (skill_dir / "persona.md").exists()
        try:
            for line in skill_md.read_text().splitlines():
                if line.startswith("description:"):
                    description = line.split(":", 1)[1].strip().strip('"')
                    break
        except Exception:
            pass

        table.add_row(skill_dir.name, description, "✓" if has_persona else "—")

    console.print(table)


def _create_skill_interactive(skills_dir: str, name: str | None) -> None:
    from atlasos.persona.generator import ColleagueProfile, ColleagueSkillGenerator, WorkflowItem
    from atlasos.persona.templates import INTERVIEW_QUESTIONS

    console.print("\n[bold cyan]Atlas OS — New Skill Generator[/bold cyan]")
    console.print("Answer a few questions to create your new agent skill.\n")

    skill_name = name or typer.prompt(INTERVIEW_QUESTIONS["name"])
    description = typer.prompt(INTERVIEW_QUESTIONS["description"])
    emoji = typer.prompt(INTERVIEW_QUESTIONS["emoji"], default="🤖")
    domain_expertise = typer.prompt(INTERVIEW_QUESTIONS["domain_expertise"])
    communication_style = typer.prompt(INTERVIEW_QUESTIONS["communication_style"])
    tags_raw = typer.prompt("Tags (comma-separated)", default=skill_name)

    console.print("\n[dim]Describe the 3 main workflows for this agent.[/dim]")
    workflows = []
    for i in range(1, 4):
        wf_name = typer.prompt(f"  Workflow {i} name", default=f"workflow-{i}")
        wf_desc = typer.prompt(f"  Workflow {i} description (brief)")
        workflows.append(WorkflowItem(name=wf_name, description=wf_desc))

    profile = ColleagueProfile(
        name=skill_name,
        description=description,
        emoji=emoji,
        domain_expertise=domain_expertise,
        workflows=workflows,
        communication_style=communication_style,
        tags=[t.strip() for t in tags_raw.split(",")],
    )

    async def _write():
        generator = ColleagueSkillGenerator(output_dir=skills_dir)
        skill_path = await generator.write_skill(profile)
        console.print(f"\n[bold green]✓ Skill created:[/bold green] {skill_path}")
        console.print(f"  Invoke with: [cyan]/{profile.name}[/cyan]")

    asyncio.run(_write())


# ── Init Helper ────────────────────────────────────────────────────────────────

def _init_data_dir(data_dir: Path, force: bool = False) -> None:
    """Create the data directory structure with template files."""
    data_dir.mkdir(parents=True, exist_ok=True)

    subdirs = ["health", "finance", "learning", "learning/notes", "relationships"]
    for sub in subdirs:
        (data_dir / sub).mkdir(parents=True, exist_ok=True)

    templates = {
        "tasks.md": _TASKS_TEMPLATE,
        "projects.md": _PROJECTS_TEMPLATE,
        "goals.md": _GOALS_TEMPLATE,
        "daily-context.md": _DAILY_CONTEXT_TEMPLATE,
        "relationships/contacts.md": _CONTACTS_TEMPLATE,
        "learning/goals.md": _LEARNING_GOALS_TEMPLATE,
        "learning/review-schedule.md": _REVIEW_SCHEDULE_TEMPLATE,
        "finance/budget.yaml": _BUDGET_TEMPLATE,
    }

    created, skipped = 0, 0
    for filename, content in templates.items():
        path = data_dir / filename
        if path.exists() and not force:
            skipped += 1
            continue
        path.write_text(content)
        created += 1

    console.print(f"[green]✓ Data directory:[/green] {data_dir}")
    console.print(f"  Created: {created} files, Skipped (already exist): {skipped}")
    if skipped > 0:
        console.print(f"  Use [cyan]--force[/cyan] to overwrite existing files.")
    console.print(f"\n[dim]Next: fill in your data and run [cyan]atlas run[/cyan][/dim]")


# ── File Templates ─────────────────────────────────────────────────────────────

_TASKS_TEMPLATE = """\
# Tasks

## Today
- [ ] Example task 1
- [ ] Example task 2

## This Week
- [ ] Example project task

## Backlog
- [ ] Future idea
"""

_PROJECTS_TEMPLATE = """\
# Projects

| Project | Status | Next Action | Deadline | Blockers |
|---------|--------|-------------|----------|----------|
| Example Project | In Progress | Write first draft | 2025-04-15 | None |
"""

_GOALS_TEMPLATE = """\
# Goals

## Active Goals

### Goal 1: [Your goal here]
- **Why**: [Motivation]
- **Target date**: YYYY-MM-DD
- **Progress**: 0%
- **Next milestone**: [First step]

## Completed Goals
(move goals here when done)
"""

_DAILY_CONTEXT_TEMPLATE = """\
# Daily Context

*Updated by chief-of-staff. Provides persistent context across conversations.*

## Current Focus
(What matters most right now)

## Active Projects
(2-3 key projects in flight)

## Watch Out For
(Known risks or blockers)

## Energy / Health Notes
(Any relevant health context affecting capacity)
"""

_CONTACTS_TEMPLATE = """\
# Relationships

| Name | Type | Last Contact | Notes | Priority |
|------|------|-------------|-------|----------|
| Example Person | Friend | 2025-01-01 | Met at conference | High |
"""

_LEARNING_GOALS_TEMPLATE = """\
# Learning Goals

## Active
- **Topic**: [What you're learning]
  - Resources: [Book/course/resource]
  - Time commitment: X hours/week
  - Target: [What "done" looks like]

## Completed
(move here when done)
"""

_REVIEW_SCHEDULE_TEMPLATE = """\
# Spaced Repetition Review Schedule

| Topic | Domain | Last Reviewed | Next Review | Ease (1-5) |
|-------|--------|--------------|-------------|------------|
| Example concept | learning | 2025-01-01 | 2025-01-08 | 3 |
"""

_BUDGET_TEMPLATE = """\
# Monthly Budget

currency: USD

categories:
  housing: 0          # rent/mortgage
  food: 0             # groceries + dining
  transport: 0        # transit/fuel/car
  health: 0           # gym/insurance/medical
  learning: 0         # courses/books
  entertainment: 0    # subscriptions/fun
  savings: 0          # target monthly savings
  misc: 0             # everything else

monthly_income: 0     # fill in your income
"""


from atlasos.cli_persona import persona_app
app.add_typer(persona_app, name="persona")


if __name__ == "__main__":
    app()
