"""Task and project parser — reads tasks.md and projects.md.

Parses the markdown-based task tracking files that the work-focus
skill reads and updates. Supports:
- GitHub Markdown checkbox syntax: - [ ] task / - [x] done
- Project table format from projects.md
- Priority detection from task text (#urgent, #p1, !!, etc.)
"""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)


@dataclass
class Task:
    """A single task item from tasks.md."""

    text: str
    done: bool = False
    section: str = ""           # "Today", "This Week", "Backlog"
    priority: int = 3           # 1=urgent, 2=high, 3=normal, 4=low
    due_date: date | None = None
    tags: list[str] = field(default_factory=list)

    @property
    def is_urgent(self) -> bool:
        return self.priority == 1 or self.due_date == date.today()

    @property
    def is_overdue(self) -> bool:
        return self.due_date is not None and self.due_date < date.today() and not self.done


@dataclass
class Project:
    """A project row from projects.md."""

    name: str
    status: str = "unknown"     # "In Progress" | "Blocked" | "Done" | "Paused"
    next_action: str = ""
    deadline: date | None = None
    blockers: str = ""

    @property
    def is_blocked(self) -> bool:
        return "block" in self.status.lower() or bool(self.blockers.strip())

    @property
    def is_overdue(self) -> bool:
        return self.deadline is not None and self.deadline < date.today()

    @property
    def is_active(self) -> bool:
        return self.status.lower() in ("in progress", "active", "wip")


class TaskParser:
    """Reads and writes task/project markdown files."""

    def __init__(self, data_dir: Path | str = "./data"):
        self.data_dir = Path(data_dir)

    # ── Reading ───────────────────────────────────────────────────────────────

    def load_tasks(self) -> list[Task]:
        """Load all tasks from tasks.md."""
        path = self.data_dir / "tasks.md"
        if not path.exists():
            return []
        try:
            return list(self._parse_tasks(path.read_text()))
        except Exception as e:
            logger.warning("Could not parse tasks.md: %s", e)
            return []

    def load_projects(self) -> list[Project]:
        """Load all projects from projects.md."""
        path = self.data_dir / "projects.md"
        if not path.exists():
            return []
        try:
            return list(self._parse_projects(path.read_text()))
        except Exception as e:
            logger.warning("Could not parse projects.md: %s", e)
            return []

    def active_tasks(self) -> list[Task]:
        return [t for t in self.load_tasks() if not t.done]

    def today_tasks(self) -> list[Task]:
        return [t for t in self.load_tasks()
                if not t.done and t.section.lower() in ("today", "")]

    def urgent_tasks(self) -> list[Task]:
        return sorted(
            [t for t in self.active_tasks() if t.is_urgent],
            key=lambda t: t.priority,
        )

    def blocked_projects(self) -> list[Project]:
        return [p for p in self.load_projects() if p.is_blocked]

    def overdue_tasks(self) -> list[Task]:
        return [t for t in self.load_tasks() if t.is_overdue]

    # ── GitHub Integration ────────────────────────────────────────────────────

    def fetch_github_items(self) -> list[Task]:
        """Fetch open PRs and assigned issues via `gh` CLI."""
        tasks = []
        try:
            result = subprocess.run(
                ["gh", "pr", "list", "--author", "@me", "--json",
                 "title,url,isDraft,reviewDecision,updatedAt"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                import json
                prs = json.loads(result.stdout or "[]")
                for pr in prs:
                    tasks.append(Task(
                        text=f"[PR] {pr['title']} {pr['url']}",
                        section="GitHub",
                        priority=2 if pr.get("reviewDecision") == "CHANGES_REQUESTED" else 3,
                        tags=["github", "pr"],
                    ))
        except (subprocess.TimeoutExpired, FileNotFoundError, Exception) as e:
            logger.debug("gh PR fetch failed: %s", e)

        try:
            result = subprocess.run(
                ["gh", "issue", "list", "--assignee", "@me", "--json",
                 "title,url,number,labels"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                import json
                issues = json.loads(result.stdout or "[]")
                for issue in issues:
                    labels = [l["name"] for l in issue.get("labels", [])]
                    priority = 1 if "urgent" in labels or "p1" in labels else 3
                    tasks.append(Task(
                        text=f"[#{issue['number']}] {issue['title']} {issue['url']}",
                        section="GitHub",
                        priority=priority,
                        tags=["github", "issue"] + labels,
                    ))
        except (subprocess.TimeoutExpired, FileNotFoundError, Exception) as e:
            logger.debug("gh issue fetch failed: %s", e)

        return tasks

    # ── Summary ───────────────────────────────────────────────────────────────

    def summary_for_llm(self) -> str:
        """Generate a compact work context block for LLM prompts."""
        today = self.today_tasks()
        overdue = self.overdue_tasks()
        blocked = self.blocked_projects()
        projects = [p for p in self.load_projects() if p.is_active]

        lines = ["## Work Context"]

        if overdue:
            lines.append(f"⚠️  {len(overdue)} OVERDUE task(s):")
            for t in overdue[:3]:
                lines.append(f"  • {t.text[:80]} (due {t.due_date})")

        if today:
            lines.append(f"- Today's tasks ({len(today)}):")
            for t in sorted(today, key=lambda x: x.priority)[:5]:
                lines.append(f"  • {'!!' if t.priority <= 2 else '  '} {t.text[:80]}")

        if projects:
            lines.append(f"- Active projects ({len(projects)}):")
            for p in projects[:4]:
                line = f"  • {p.name}: {p.next_action[:60]}"
                if p.deadline:
                    line += f" (due {p.deadline})"
                lines.append(line)

        if blocked:
            lines.append(f"- Blocked projects ({len(blocked)}):")
            for p in blocked[:2]:
                lines.append(f"  • {p.name}: {p.blockers[:60]}")

        if not today and not projects:
            lines.append("  (no tasks loaded — run `atlas init` to set up tasks.md)")

        return "\n".join(lines)

    # ── Markdown Writers ──────────────────────────────────────────────────────

    def mark_done(self, task_text_fragment: str) -> bool:
        """Mark a task as done by text fragment match. Returns True if found."""
        path = self.data_dir / "tasks.md"
        if not path.exists():
            return False
        content = path.read_text()
        pattern = re.compile(
            r"^(- \[ \] )(.*" + re.escape(task_text_fragment) + r".*)",
            re.MULTILINE | re.IGNORECASE,
        )
        new_content, count = pattern.subn(r"- [x] \2", content)
        if count:
            path.write_text(new_content)
        return count > 0

    def add_task(self, text: str, section: str = "Today") -> None:
        """Append a new task to the specified section."""
        path = self.data_dir / "tasks.md"
        content = path.read_text() if path.exists() else f"# Tasks\n\n## {section}\n"
        section_header = f"## {section}"
        if section_header in content:
            # Insert after the section header
            content = content.replace(
                section_header + "\n",
                section_header + f"\n- [ ] {text}\n",
            )
        else:
            content += f"\n## {section}\n- [ ] {text}\n"
        path.write_text(content)

    # ── Parsers ───────────────────────────────────────────────────────────────

    def _parse_tasks(self, content: str) -> Iterator[Task]:
        current_section = ""
        for line in content.splitlines():
            # Detect section headers
            h2 = re.match(r"^## (.+)", line)
            if h2:
                current_section = h2.group(1).strip()
                continue

            # Parse task lines
            task_match = re.match(r"^- \[([ xX])\] (.+)", line)
            if not task_match:
                continue

            done = task_match.group(1).lower() == "x"
            text = task_match.group(2).strip()

            # Extract metadata from text
            priority = self._detect_priority(text)
            due_date = self._detect_date(text)
            tags = re.findall(r"#(\w+)", text)

            # Clean text (remove metadata markers)
            clean_text = re.sub(r"\s*(#\w+|due:\d{4}-\d{2}-\d{2}|!!+|\(p[1-4]\))\s*", " ", text).strip()

            yield Task(
                text=clean_text,
                done=done,
                section=current_section,
                priority=priority,
                due_date=due_date,
                tags=tags,
            )

    def _parse_projects(self, content: str) -> Iterator[Project]:
        """Parse markdown table rows from projects.md."""
        for line in content.splitlines():
            # Skip header and separator rows
            if not line.startswith("|") or "---" in line or "Project" in line:
                continue
            parts = [p.strip() for p in line.strip("|").split("|")]
            if len(parts) < 2:
                continue

            name = parts[0] if len(parts) > 0 else ""
            status = parts[1] if len(parts) > 1 else ""
            next_action = parts[2] if len(parts) > 2 else ""
            deadline_str = parts[3] if len(parts) > 3 else ""
            blockers = parts[4] if len(parts) > 4 else ""

            if not name or name.lower() in ("", "project"):
                continue

            deadline = None
            if deadline_str and deadline_str not in ("-", "—", "None"):
                for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
                    try:
                        deadline = datetime.strptime(deadline_str[:10], fmt).date()
                        break
                    except ValueError:
                        pass

            yield Project(
                name=name,
                status=status,
                next_action=next_action,
                deadline=deadline,
                blockers=blockers if blockers not in ("-", "None", "—") else "",
            )

    @staticmethod
    def _detect_priority(text: str) -> int:
        text_lower = text.lower()
        if "!!" in text or "#urgent" in text_lower or "(p1)" in text_lower:
            return 1
        if "#high" in text_lower or "(p2)" in text_lower or "!" in text:
            return 2
        if "#low" in text_lower or "(p4)" in text_lower:
            return 4
        return 3

    @staticmethod
    def _detect_date(text: str) -> date | None:
        m = re.search(r"due:(\d{4}-\d{2}-\d{2})", text, re.IGNORECASE)
        if m:
            try:
                return datetime.strptime(m.group(1), "%Y-%m-%d").date()
            except ValueError:
                pass
        return None
