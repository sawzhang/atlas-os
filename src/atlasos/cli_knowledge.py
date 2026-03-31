"""Knowledge graph CLI sub-app — `atlas knowledge ...`"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

knowledge_app = typer.Typer(
    name="knowledge",
    help="Query and inspect the Atlas knowledge graph.",
    no_args_is_help=True,
)
console = Console()

_DEFAULT_KG_PATH = "./data/knowledge_graph.json"


def _get_kg(kg_path: str):
    from atlasos.knowledge.graph import KnowledgeGraph
    return KnowledgeGraph(local_path=Path(kg_path))


@knowledge_app.command("query")
def kg_query(
    query: str = typer.Argument(..., help="Search query"),
    domain: Optional[str] = typer.Option(None, "--domain", "-d", help="Filter by domain"),
    weighted: bool = typer.Option(False, "--weighted", "-w", help="Show age-based weights"),
    kg_path: str = typer.Option(_DEFAULT_KG_PATH, "--kg-path", help="Knowledge graph JSON path"),
) -> None:
    """Show facts matching a query, optionally with age weights."""

    async def _run():
        kg = _get_kg(kg_path)
        await kg.initialize()

        if weighted and domain:
            pairs = await kg.get_weighted_facts(domain, query)
            table = Table(title=f"Facts (weighted) — domain={domain}, query={query!r}")
            table.add_column("Domain", style="cyan")
            table.add_column("Predicate", style="white")
            table.add_column("Value")
            table.add_column("Weight", style="yellow")
            table.add_column("Asserted At", style="dim")
            for fact, weight in pairs:
                table.add_row(
                    fact.domain,
                    fact.predicate,
                    str(fact.value),
                    f"{weight:.4f}",
                    fact.asserted_at.strftime("%Y-%m-%d %H:%M"),
                )
            console.print(table)
        else:
            facts = await kg.query_facts(query, domain=domain)
            table = Table(title=f"Facts — query={query!r}" + (f", domain={domain}" if domain else ""))
            table.add_column("Domain", style="cyan")
            table.add_column("Entity", style="dim")
            table.add_column("Predicate", style="white")
            table.add_column("Value")
            table.add_column("Asserted At", style="dim")
            for fact in facts:
                table.add_row(
                    fact.domain,
                    fact.entity_id,
                    fact.predicate,
                    str(fact.value),
                    fact.asserted_at.strftime("%Y-%m-%d %H:%M"),
                )
            console.print(table)
            if not facts:
                console.print("[yellow]No matching facts found.[/yellow]")

    asyncio.run(_run())


@knowledge_app.command("list")
def kg_list(
    domain: Optional[str] = typer.Option(None, "--domain", "-d", help="Filter by domain"),
    limit: int = typer.Option(20, "--limit", "-n", help="Max facts to show"),
    kg_path: str = typer.Option(_DEFAULT_KG_PATH, "--kg-path", help="Knowledge graph JSON path"),
) -> None:
    """List all facts in the knowledge graph."""

    async def _run():
        kg = _get_kg(kg_path)
        await kg.initialize()
        facts = await kg.query_facts("", domain=domain, limit=limit)

        table = Table(title="Knowledge Graph Facts" + (f" — {domain}" if domain else ""))
        table.add_column("Domain", style="cyan")
        table.add_column("Entity", style="dim")
        table.add_column("Predicate", style="white")
        table.add_column("Value")
        table.add_column("Source", style="dim")
        table.add_column("Asserted At", style="dim")

        for fact in facts:
            table.add_row(
                fact.domain,
                fact.entity_id,
                fact.predicate,
                str(fact.value),
                fact.source_agent,
                fact.asserted_at.strftime("%Y-%m-%d %H:%M"),
            )

        console.print(table)
        console.print(f"[dim]Showing {len(facts)} fact(s)[/dim]")

    asyncio.run(_run())


@knowledge_app.command("diff")
def kg_diff(
    days: int = typer.Option(7, "--days", "-d", help="Look back N days"),
    kg_path: str = typer.Option(_DEFAULT_KG_PATH, "--kg-path", help="Knowledge graph JSON path"),
) -> None:
    """Show what facts changed in the last N days."""

    async def _run():
        kg = _get_kg(kg_path)
        await kg.initialize()
        cutoff = datetime.utcnow() - timedelta(days=days)
        diff = await kg.diff_since(cutoff)

        console.print(f"\n[bold]KG diff — last {days} day(s)[/bold]")
        console.print(f"Cutoff: [dim]{cutoff.strftime('%Y-%m-%d %H:%M')} UTC[/dim]\n")

        if diff.new_facts:
            table = Table(title=f"New Facts ({len(diff.new_facts)})", style="green")
            table.add_column("Domain", style="cyan")
            table.add_column("Predicate")
            table.add_column("Value")
            table.add_column("Asserted At", style="dim")
            for fd in diff.new_facts:
                table.add_row(
                    fd.get("domain", ""),
                    fd.get("predicate", ""),
                    str(fd.get("value", "")),
                    str(fd.get("asserted_at", ""))[:16],
                )
            console.print(table)
        else:
            console.print("[dim]No new facts.[/dim]")

        if diff.changed_facts:
            table = Table(title=f"Changed Facts ({len(diff.changed_facts)})", style="yellow")
            table.add_column("Domain", style="cyan")
            table.add_column("Predicate")
            table.add_column("Old Value", style="dim")
            table.add_column("New Value")
            for pair in diff.changed_facts:
                old, new = pair["old"], pair["new"]
                table.add_row(
                    new.get("domain", ""),
                    new.get("predicate", ""),
                    str(old.get("value", "")),
                    str(new.get("value", "")),
                )
            console.print(table)
        else:
            console.print("[dim]No changed facts.[/dim]")

        console.print(f"\n[bold]Total added:[/bold] {diff.total_added}")

    asyncio.run(_run())


@knowledge_app.command("stats")
def kg_stats(
    kg_path: str = typer.Option(_DEFAULT_KG_PATH, "--kg-path", help="Knowledge graph JSON path"),
) -> None:
    """Show fact count per domain, total facts, and newest fact date."""

    async def _run():
        kg = _get_kg(kg_path)
        await kg.initialize()

        domain_counts: dict[str, int] = {}
        newest_dt: datetime | None = None
        total = 0

        for key, versions in kg._local_cache.items():
            if not versions:
                continue
            fd = versions[0]
            domain = fd.get("domain", "unknown")
            domain_counts[domain] = domain_counts.get(domain, 0) + 1
            total += 1
            ts = fd.get("asserted_at")
            if isinstance(ts, str):
                try:
                    ts = datetime.fromisoformat(ts)
                except ValueError:
                    ts = None
            if isinstance(ts, datetime):
                if newest_dt is None or ts > newest_dt:
                    newest_dt = ts

        table = Table(title="Knowledge Graph Stats")
        table.add_column("Domain", style="cyan")
        table.add_column("Facts", style="white")

        for domain in sorted(domain_counts):
            table.add_row(domain, str(domain_counts[domain]))

        table.add_row("─" * 12, "─" * 6, end_section=True)
        table.add_row("[bold]Total[/bold]", f"[bold]{total}[/bold]")
        console.print(table)

        if newest_dt:
            console.print(f"Newest fact: [dim]{newest_dt.strftime('%Y-%m-%d %H:%M')} UTC[/dim]")
        else:
            console.print("[yellow]No facts stored yet.[/yellow]")

    asyncio.run(_run())
