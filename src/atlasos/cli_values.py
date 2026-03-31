"""Atlas OS values CLI sub-app — `atlas values` commands."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

values_app = typer.Typer(
    name="values",
    help="Manage and inspect your personal value system.",
    no_args_is_help=True,
)
console = Console()

_DEFAULT_CONFIG = "config/atlas.yaml"
_DEFAULT_VALUE_PROFILE = "config/value_profile.yaml"
_DEFAULT_DATA_DIR = "./data"


def _load_value_profile(profile_path: str = _DEFAULT_VALUE_PROFILE):
    from atlasos.values.profile import ValueProfile
    return ValueProfile.from_yaml(profile_path)


def _resolve_data_dir(config_path: str = _DEFAULT_CONFIG) -> str:
    try:
        import yaml
        p = Path(config_path)
        if p.exists():
            cfg = yaml.safe_load(p.read_text()) or {}
            return cfg.get("atlas", {}).get("data_dir", _DEFAULT_DATA_DIR)
    except Exception:
        pass
    return _DEFAULT_DATA_DIR


# ── show ──────────────────────────────────────────────────────────────────────

@values_app.command("show")
def show_values(
    profile: str = typer.Option(_DEFAULT_VALUE_PROFILE, "--profile", "-p", help="Value profile YAML path"),
) -> None:
    """Show your personal values — priority, name, description, stance."""
    vp = _load_value_profile(profile)

    table = Table(title="Your Personal Values", show_lines=False)
    table.add_column("#", style="dim", width=4)
    table.add_column("Name", style="cyan")
    table.add_column("Description")
    table.add_column("Stance", style="green")

    for v in vp.values:
        table.add_row(
            str(v.priority),
            v.name,
            v.description,
            v.default_stance,
        )

    console.print(table)


# ── conflicts ─────────────────────────────────────────────────────────────────

@values_app.command("conflicts")
def show_conflicts(
    days: int = typer.Option(30, "--days", help="Look back N days"),
    config: str = typer.Option(_DEFAULT_CONFIG, "--config", "-c"),
) -> None:
    """Show recent value conflict events from value_events.jsonl."""
    from atlasos.values.history import ValueHistoryStore

    data_dir = _resolve_data_dir(config)
    store = ValueHistoryStore(data_dir=data_dir)
    cutoff = datetime.utcnow() - timedelta(days=days)
    events = store.load_since(cutoff)

    if not events:
        console.print(f"[yellow]No conflict events in the last {days} days.[/yellow]")
        return

    table = Table(title=f"Value Conflicts (last {days} days)", show_lines=False)
    table.add_column("Time", style="dim")
    table.add_column("Value", style="cyan")
    table.add_column("Severity", style="yellow")
    table.add_column("Tool", style="white")
    table.add_column("Command Preview")
    table.add_column("Explanation")

    for event in events:
        severity_style = "red" if event.severity == "block" else "yellow"
        table.add_row(
            event.ts[:16],
            event.value_name,
            f"[{severity_style}]{event.severity}[/{severity_style}]",
            event.tool_name,
            event.command_preview[:40] + ("…" if len(event.command_preview) > 40 else ""),
            event.explanation[:60] + ("…" if len(event.explanation) > 60 else ""),
        )

    console.print(table)


# ── drift ─────────────────────────────────────────────────────────────────────

@values_app.command("drift")
def show_drift(
    days: int = typer.Option(30, "--days", help="Look back N days"),
    config: str = typer.Option(_DEFAULT_CONFIG, "--config", "-c"),
) -> None:
    """Show per-value drift report with alignment bars."""
    from atlasos.values.drift import compute_drift
    from atlasos.values.history import ValueHistoryStore

    data_dir = _resolve_data_dir(config)
    store = ValueHistoryStore(data_dir=data_dir)
    events = store.load_all()
    reports = compute_drift(events, days=days)

    if not reports:
        console.print(f"[yellow]No drift data for the last {days} days.[/yellow]")
        return

    table = Table(title=f"Value Drift Report (last {days} days)", show_lines=False)
    table.add_column("Value", style="cyan")
    table.add_column("Alignment", style="green")
    table.add_column("Drift Score", style="yellow")
    table.add_column("Warned", style="yellow")
    table.add_column("Blocked", style="green")

    for r in reports:
        table.add_row(
            r.value_name,
            r.alignment_bar,
            f"{r.drift_score:.2f}",
            str(r.warned_count),
            str(r.blocked_count),
        )

    console.print(table)


# ── journal ───────────────────────────────────────────────────────────────────

journal_app = typer.Typer(name="journal", help="Decision journal commands.", no_args_is_help=True)
values_app.add_typer(journal_app, name="journal")


@journal_app.command("add")
def journal_add(
    description: str = typer.Argument(..., help="Decision description"),
    honored: Optional[str] = typer.Option(None, "--honored", help="Comma-separated values honored"),
    violated: Optional[str] = typer.Option(None, "--violated", help="Comma-separated values violated"),
    outcome: str = typer.Option("", "--outcome", help="Decision outcome"),
    config: str = typer.Option(_DEFAULT_CONFIG, "--config", "-c"),
) -> None:
    """Log a major decision and its value alignment."""
    from atlasos.values.journal import DecisionJournal

    data_dir = _resolve_data_dir(config)
    journal = DecisionJournal(data_dir=data_dir)

    honored_list = [v.strip() for v in honored.split(",")] if honored else []
    violated_list = [v.strip() for v in violated.split(",")] if violated else []

    entry = journal.append(
        description=description,
        honored=honored_list,
        violated=violated_list,
        outcome=outcome,
    )
    console.print(f"[green]Decision logged at {entry.ts}[/green]")
    if honored_list:
        console.print(f"  Honored: {', '.join(honored_list)}")
    if violated_list:
        console.print(f"  Violated: {', '.join(violated_list)}")


@journal_app.command("list")
def journal_list(
    limit: int = typer.Option(20, "--limit", help="Number of recent entries to show"),
    config: str = typer.Option(_DEFAULT_CONFIG, "--config", "-c"),
) -> None:
    """List recent decision journal entries."""
    from atlasos.values.journal import DecisionJournal

    data_dir = _resolve_data_dir(config)
    journal = DecisionJournal(data_dir=data_dir)
    entries = journal.load_recent(limit=limit)

    if not entries:
        console.print("[yellow]No decision journal entries found.[/yellow]")
        return

    table = Table(title=f"Decision Journal (last {limit})", show_lines=True)
    table.add_column("Time", style="dim")
    table.add_column("Description")
    table.add_column("Honored", style="green")
    table.add_column("Violated", style="red")
    table.add_column("Outcome")

    for entry in reversed(entries):
        table.add_row(
            entry.ts[:16],
            entry.description[:50] + ("…" if len(entry.description) > 50 else ""),
            ", ".join(entry.values_honored) or "—",
            ", ".join(entry.values_violated) or "—",
            entry.outcome[:40] + ("…" if len(entry.outcome) > 40 else "") or "—",
        )

    console.print(table)


# ── prioritize ────────────────────────────────────────────────────────────────

@values_app.command("prioritize")
def prioritize_tasks(
    tasks_file: str = typer.Option("./data/tasks/tasks.md", "--tasks-file", help="Path to tasks.md"),
    profile: str = typer.Option(_DEFAULT_VALUE_PROFILE, "--profile", "-p"),
    config: str = typer.Option(_DEFAULT_CONFIG, "--config", "-c"),
) -> None:
    """Load tasks, re-sort by value weight, show Rich table."""
    from atlasos.data.tasks import TaskParser
    from atlasos.values.task_sorter import ValueWeightedTaskSorter

    # Resolve tasks file — try given path first, fall back to data dir
    tasks_path = Path(tasks_file)
    if not tasks_path.exists():
        data_dir = _resolve_data_dir(config)
        tasks_path = Path(data_dir) / "tasks.md"

    if not tasks_path.exists():
        console.print(f"[yellow]Tasks file not found at {tasks_file}[/yellow]")
        return

    parser = TaskParser(data_dir=str(tasks_path.parent))
    tasks = parser.load_tasks()

    if not tasks:
        console.print("[yellow]No tasks found.[/yellow]")
        return

    vp = _load_value_profile(profile)
    sorter = ValueWeightedTaskSorter(value_profile=vp)
    sorted_tasks = sorter.sort(tasks)

    table = Table(title="Value-Prioritized Tasks", show_lines=False)
    table.add_column("Priority", style="dim", width=8)
    table.add_column("Task", style="white")
    table.add_column("Section", style="cyan")
    table.add_column("Value Match", style="green")

    for task in sorted_tasks:
        matches = sorter._matches_values(task.text)
        table.add_row(
            str(task.priority),
            task.text[:70] + ("…" if len(task.text) > 70 else ""),
            task.section,
            "[green]yes[/green]" if matches else "[dim]—[/dim]",
        )

    console.print(table)
