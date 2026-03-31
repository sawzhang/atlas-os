"""Atlas OS CLI — `atlas` command."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(
    name="atlas",
    help="Atlas OS — Personal Agent Operating System",
    no_args_is_help=True,
)
console = Console()


def _setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
        datefmt="%H:%M:%S",
    )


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


def _list_skills(skills_dir: str) -> None:
    skills_path = Path(skills_dir)
    if not skills_path.exists():
        console.print(f"[yellow]No skills directory at {skills_dir}[/yellow]")
        return

    table = Table(title="Atlas OS Skills", show_header=True)
    table.add_column("Name", style="cyan")
    table.add_column("Description", style="white")
    table.add_column("Has Persona", style="green")

    for skill_dir in sorted(skills_path.iterdir()):
        if not skill_dir.is_dir():
            continue
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            continue

        description = "—"
        has_persona = (skill_dir / "persona.md").exists()

        # Extract description from frontmatter
        try:
            content = skill_md.read_text()
            for line in content.splitlines():
                if line.startswith("description:"):
                    description = line.split(":", 1)[1].strip().strip('"')
                    break
        except Exception:
            pass

        table.add_row(skill_dir.name, description, "✓" if has_persona else "—")

    console.print(table)


def _create_skill_interactive(skills_dir: str, name: str | None) -> None:
    """Interactive skill creation via ColleagueSkillGenerator."""
    from atlasos.persona.generator import ColleagueProfile, ColleagueSkillGenerator, WorkflowItem
    from atlasos.persona.templates import INTERVIEW_QUESTIONS

    console.print("\n[bold cyan]Atlas OS — New Skill Generator[/bold cyan]")
    console.print("Answer a few questions to create your new agent skill.\n")

    # Collect profile via prompts
    skill_name = name or typer.prompt(INTERVIEW_QUESTIONS["name"])
    description = typer.prompt(INTERVIEW_QUESTIONS["description"])
    emoji = typer.prompt(INTERVIEW_QUESTIONS["emoji"], default="🤖")
    domain_expertise = typer.prompt(INTERVIEW_QUESTIONS["domain_expertise"])
    communication_style = typer.prompt(INTERVIEW_QUESTIONS["communication_style"])
    tags_raw = typer.prompt("Tags (comma-separated, e.g. work,productivity)", default=skill_name)

    # Collect 3 core workflows
    console.print("\n[dim]Now describe the 3 main workflows for this agent.[/dim]")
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


@app.command()
def status(
    config: str = typer.Option("config/atlas.yaml", "--config", "-c"),
) -> None:
    """Show Atlas OS status: jobs, recent tasks, agent health."""
    _setup_logging("WARNING")

    async def _status():
        from atlasos.coordinator.store import CoordinatorStore

        config_data = {}
        try:
            import yaml
            config_data = yaml.safe_load(Path(config).read_text()) if Path(config).exists() else {}
        except Exception:
            pass

        data_dir = Path(config_data.get("atlas", {}).get("data_dir", "./data"))
        db_path = data_dir / "atlas.db"

        if not db_path.exists():
            console.print("[yellow]Atlas OS has not been run yet. No data found.[/yellow]")
            return

        store = CoordinatorStore(db_path=db_path)
        await store.initialize()

        tasks = await store.get_recent_tasks(hours=24, limit=10)
        health = await store.load_latest_agent_health()

        # Tasks table
        table = Table(title="Recent Tasks (last 24h)")
        table.add_column("Task ID", style="dim", max_width=12)
        table.add_column("Skill", style="cyan")
        table.add_column("Status", style="green")
        table.add_column("Agent", style="white")

        for task in tasks:
            status_style = "green" if task.status == "completed" else "red"
            table.add_row(
                task.task_id[:8],
                task.skill_name,
                f"[{status_style}]{task.status}[/{status_style}]",
                task.routed_to or "—",
            )
        console.print(table)

        # Agent health
        if health:
            h_table = Table(title="Agent Health")
            h_table.add_column("Agent", style="cyan")
            h_table.add_column("Success Rate", style="green")
            h_table.add_column("Avg Latency", style="white")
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

    asyncio.run(_status())


if __name__ == "__main__":
    app()
