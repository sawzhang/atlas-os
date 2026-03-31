"""Atlas OS Persona CLI — `atlas persona` subcommands."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

persona_app = typer.Typer(
    name="persona",
    help="Manage persona profiles and pre-built library.",
    no_args_is_help=True,
)
console = Console()


@persona_app.command("list")
def persona_list(
    all_: bool = typer.Option(False, "--all", "-a", help="Show library catalog entries too"),
    skills_dir: str = typer.Option("./skills", "--dir", "-d", help="Skills directory"),
) -> None:
    """Show installed personas and (optionally) the built-in library catalog."""
    from atlasos.persona.library import PersonaLibrary
    from atlasos.persona.versioning import get_version_info

    # ── Installed personas ──────────────────────────────────────────────────
    skills_path = Path(skills_dir)
    installed_table = Table(title="Installed Personas", show_lines=False)
    installed_table.add_column("Name", style="cyan")
    installed_table.add_column("Type")
    installed_table.add_column("Version", style="yellow")

    if skills_path.exists():
        for skill_dir in sorted(skills_path.iterdir()):
            if not skill_dir.is_dir():
                continue
            if not (skill_dir / "SKILL.md").exists():
                continue
            has_persona = (skill_dir / "persona.md").exists()
            skill_type = "persona" if has_persona else "skill"
            version_info = get_version_info(skill_dir)
            version = str(version_info.get("version", 1))
            installed_table.add_row(skill_dir.name, skill_type, version)

    console.print(installed_table)

    if all_:
        # ── Library catalog ─────────────────────────────────────────────────
        lib = PersonaLibrary()
        catalog_table = Table(title="Library Catalog", show_lines=False)
        catalog_table.add_column("Name", style="cyan")
        catalog_table.add_column("Expertise")

        for entry in lib.list_all():
            expertise = entry.get("expertise", [])
            expertise_str = ", ".join(expertise) if isinstance(expertise, list) else str(expertise)
            catalog_table.add_row(entry.get("slug") or entry["name"], expertise_str)

        console.print(catalog_table)


@persona_app.command("create")
def persona_create(
    name: Optional[str] = typer.Argument(None, help="Persona name/slug"),
    skills_dir: str = typer.Option("./skills", "--dir", "-d", help="Skills directory"),
) -> None:
    """Interactively create a new persona skill."""
    from atlasos.persona.generator import ColleagueProfile, ColleagueSkillGenerator, WorkflowItem
    from atlasos.persona.templates import INTERVIEW_QUESTIONS

    console.print("\n[bold cyan]Atlas OS — New Persona Generator[/bold cyan]")
    console.print("Answer a few questions to create your new persona.\n")

    skill_name = name or typer.prompt(INTERVIEW_QUESTIONS["name"])
    description = typer.prompt(INTERVIEW_QUESTIONS["description"])
    emoji = typer.prompt(INTERVIEW_QUESTIONS["emoji"], default="🤖")
    domain_expertise = typer.prompt(INTERVIEW_QUESTIONS["domain_expertise"])
    communication_style = typer.prompt(INTERVIEW_QUESTIONS["communication_style"])
    tags_raw = typer.prompt("Tags (comma-separated)", default=skill_name)

    console.print("\n[dim]Describe the 3 main workflows for this persona.[/dim]")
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
        console.print(f"\n[bold green]✓ Persona created:[/bold green] {skill_path}")
        console.print(f"  Invoke with: [cyan]/{profile.name}[/cyan]")

    asyncio.run(_write())


@persona_app.command("clone")
def persona_clone(
    name: str = typer.Argument(..., help="Name of the existing skill to clone"),
    new_name: str = typer.Option(..., "--as", help="Name for the cloned persona"),
    skills_dir: str = typer.Option("./skills", "--dir", "-d", help="Skills directory"),
) -> None:
    """Clone an existing skill directory under a new name."""
    from atlasos.persona.generator import ColleagueSkillGenerator
    from atlasos.persona.versioning import save_version

    gen = ColleagueSkillGenerator(output_dir=skills_dir)
    src_slug = gen._to_slug(name)
    dst_slug = gen._to_slug(new_name)

    src_dir = Path(skills_dir) / src_slug
    dst_dir = Path(skills_dir) / dst_slug

    if not src_dir.exists():
        console.print(f"[red]Skill not found: {src_slug}[/red]")
        raise typer.Exit(1)

    if dst_dir.exists():
        console.print(f"[yellow]Destination already exists: {dst_slug}[/yellow]")
        raise typer.Exit(1)

    # Copy directory
    shutil.copytree(src_dir, dst_dir)

    # Rewrite name references in SKILL.md
    skill_md_path = dst_dir / "SKILL.md"
    if skill_md_path.exists():
        content = skill_md_path.read_text()
        content = content.replace(f"name: {src_slug}", f"name: {dst_slug}", 1)
        skill_md_path.write_text(content)

    console.print(f"[bold green]✓ Cloned:[/bold green] {src_slug} → {dst_slug}")
    console.print(f"  Location: {dst_dir}")


@persona_app.command("export")
def persona_export(
    name: str = typer.Argument(..., help="Name/slug of the persona to export"),
    out: Optional[str] = typer.Option(None, "--out", "-o", help="Output file path"),
    skills_dir: str = typer.Option("./skills", "--dir", "-d", help="Skills directory"),
) -> None:
    """Export a persona skill to a portable YAML file."""
    from atlasos.persona.generator import ColleagueSkillGenerator

    gen = ColleagueSkillGenerator(output_dir=skills_dir)
    slug = gen._to_slug(name)
    skill_dir = Path(skills_dir) / slug
    skill_md_path = skill_dir / "SKILL.md"

    if not skill_md_path.exists():
        console.print(f"[red]Skill not found: {slug}[/red]")
        raise typer.Exit(1)

    # Build a profile dict from SKILL.md frontmatter and files
    profile_dict: dict = {"name": slug, "description": ""}
    try:
        for line in skill_md_path.read_text().splitlines():
            if line.startswith("description:"):
                profile_dict["description"] = line.split(":", 1)[1].strip().strip('"')
                break
    except Exception:
        pass

    profile = gen.from_dict(profile_dict)
    output_path = out or f"{slug}.yaml"
    gen.export(profile, output_path)
    console.print(f"[bold green]✓ Exported:[/bold green] {slug} → {output_path}")


@persona_app.command("import")
def persona_import(
    file: str = typer.Argument(..., help="Path to persona YAML file"),
    skills_dir: str = typer.Option("./skills", "--dir", "-d", help="Skills directory"),
) -> None:
    """Import a YAML persona file and generate the skill."""
    import yaml
    from atlasos.persona.generator import ColleagueSkillGenerator

    yaml_path = Path(file)
    if not yaml_path.exists():
        console.print(f"[red]File not found: {file}[/red]")
        raise typer.Exit(1)

    data = yaml.safe_load(yaml_path.read_text())
    if not data or not data.get("name"):
        console.print("[red]Invalid persona YAML: missing 'name' field.[/red]")
        raise typer.Exit(1)

    gen = ColleagueSkillGenerator(output_dir=skills_dir)
    profile = gen.from_dict(data)

    async def _write():
        skill_path = await gen.write_skill(profile)
        console.print(f"[bold green]✓ Imported:[/bold green] {profile.name} → {skill_path}")

    asyncio.run(_write())
