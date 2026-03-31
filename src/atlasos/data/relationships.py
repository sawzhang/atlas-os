"""Relationship data parser — reads contacts.md and interactions.md.

The relationship-manager skill uses this to:
- Identify who needs a follow-up
- Surface context before reaching out
- Track relationship health over time
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)


@dataclass
class Contact:
    """A person in the relationship graph."""

    name: str
    relationship_type: str = "other"    # friend | family | colleague | mentor | other
    last_contact: date | None = None
    notes: str = ""
    priority: str = "medium"            # high | medium | low
    pending_followup: str = ""

    @property
    def days_since_contact(self) -> int | None:
        if self.last_contact is None:
            return None
        return (date.today() - self.last_contact).days

    def needs_followup(self, frequency_days: int | None = None) -> bool:
        """Check if it's time to reach out based on relationship type."""
        if frequency_days is None:
            frequency_days = self._default_frequency()
        days = self.days_since_contact
        return days is not None and days >= frequency_days

    def health_status(self) -> str:
        """Return 'green' | 'yellow' | 'red' based on contact recency."""
        days = self.days_since_contact
        if days is None:
            return "yellow"
        freq = self._default_frequency()
        if days < freq * 0.5:
            return "green"
        elif days < freq:
            return "yellow"
        else:
            return "red"

    def _default_frequency(self) -> int:
        return {
            "family": 14,
            "friend": 30,
            "mentor": 60,
            "colleague": 90,
            "other": 90,
        }.get(self.relationship_type.lower(), 60)


@dataclass
class Interaction:
    """A recorded interaction with a contact."""

    contact_name: str
    date: date
    channel: str = "unknown"       # call | message | email | in-person
    notes: str = ""
    follow_up: str = ""


class RelationshipParser:
    """Reads relationship data from data/relationships/."""

    def __init__(self, data_dir: Path | str = "./data/relationships"):
        self.data_dir = Path(data_dir)

    def load_contacts(self) -> list[Contact]:
        path = self.data_dir / "contacts.md"
        if not path.exists():
            return []
        try:
            return list(self._parse_contacts(path.read_text()))
        except Exception as e:
            logger.warning("Could not parse contacts.md: %s", e)
            return []

    def load_interactions(self, days: int = 90) -> list[Interaction]:
        path = self.data_dir / "interactions.md"
        if not path.exists():
            return []
        try:
            cutoff = date.today() - timedelta(days=days)
            return [i for i in self._parse_interactions(path.read_text())
                    if i.date >= cutoff]
        except Exception as e:
            logger.warning("Could not parse interactions.md: %s", e)
            return []

    # ── Analysis ──────────────────────────────────────────────────────────────

    def overdue_followups(self) -> list[Contact]:
        """Contacts with pending follow-up or overdue check-in."""
        overdue = []
        for contact in self.load_contacts():
            if contact.pending_followup:
                overdue.append(contact)
            elif contact.needs_followup():
                overdue.append(contact)
        return sorted(overdue, key=lambda c: c.days_since_contact or 999, reverse=True)

    def high_priority_needing_attention(self, limit: int = 3) -> list[Contact]:
        """High-priority contacts that need a check-in."""
        return [
            c for c in self.load_contacts()
            if c.priority == "high" and c.needs_followup()
        ][:limit]

    def relationship_health_summary(self) -> dict[str, int]:
        """Count contacts by health status."""
        counts = {"green": 0, "yellow": 0, "red": 0}
        for c in self.load_contacts():
            counts[c.health_status()] += 1
        return counts

    def summary_for_llm(self) -> str:
        """Generate a compact relationships context block."""
        contacts = self.load_contacts()
        if not contacts:
            return "## Relationships\nNo contacts loaded yet."

        overdue = self.overdue_followups()
        health = self.relationship_health_summary()

        lines = ["## Relationship Health"]
        lines.append(
            f"- {health['green']} healthy, {health['yellow']} due soon, "
            f"{health['red']} overdue"
        )

        if overdue:
            lines.append(f"- Needs attention ({len(overdue)}):")
            for c in overdue[:5]:
                days = c.days_since_contact
                followup = f" — {c.pending_followup[:60]}" if c.pending_followup else ""
                days_str = f"{days}d ago" if days is not None else "never"
                lines.append(f"  • {c.name} ({c.relationship_type}, {days_str}){followup}")

        return "\n".join(lines)

    def add_interaction(
        self,
        contact_name: str,
        notes: str = "",
        channel: str = "message",
        follow_up: str = "",
    ) -> None:
        """Log an interaction and update last_contact in contacts.md."""
        # Append to interactions.md
        interactions_path = self.data_dir / "interactions.md"
        today = date.today().isoformat()
        entry = f"- {today} | {contact_name} | {channel} | {notes}"
        if follow_up:
            entry += f" | follow-up: {follow_up}"
        entry += "\n"

        if not interactions_path.exists():
            interactions_path.write_text("# Interactions\n\n" + entry)
        else:
            with open(interactions_path, "a") as f:
                f.write(entry)

        # Update last_contact in contacts.md
        contacts_path = self.data_dir / "contacts.md"
        if contacts_path.exists():
            content = contacts_path.read_text()
            # Update the last_contact date for the matching row
            pattern = re.compile(
                r"(\|\s*" + re.escape(contact_name) + r"\s*\|[^|]*\|)\s*[\d-]+\s*(\|)",
                re.IGNORECASE,
            )
            new_content = pattern.sub(r"\g<1> " + today + r" \2", content)
            if new_content != content:
                contacts_path.write_text(new_content)

    # ── Parsers ───────────────────────────────────────────────────────────────

    def _parse_contacts(self, content: str) -> Iterator[Contact]:
        for line in content.splitlines():
            if not line.startswith("|") or "---" in line or "Name" in line:
                continue
            parts = [p.strip() for p in line.strip("|").split("|")]
            if len(parts) < 2 or not parts[0]:
                continue

            name = parts[0]
            rel_type = parts[1].lower() if len(parts) > 1 else "other"
            last_contact_str = parts[2] if len(parts) > 2 else ""
            notes = parts[3] if len(parts) > 3 else ""
            priority = parts[4].lower() if len(parts) > 4 else "medium"

            last_contact = self._parse_date(last_contact_str)

            # Check for pending follow-up marker in notes
            followup = ""
            followup_match = re.search(r"follow.?up[:\s]+(.+?)(?:$|\|)", notes, re.IGNORECASE)
            if followup_match:
                followup = followup_match.group(1).strip()

            yield Contact(
                name=name,
                relationship_type=rel_type,
                last_contact=last_contact,
                notes=notes,
                priority=priority if priority in ("high", "medium", "low") else "medium",
                pending_followup=followup,
            )

    def _parse_interactions(self, content: str) -> Iterator[Interaction]:
        for line in content.splitlines():
            if not line.startswith("- "):
                continue
            # Format: - YYYY-MM-DD | name | channel | notes [| follow-up: ...]
            parts = [p.strip() for p in line[2:].split("|")]
            if len(parts) < 2:
                continue

            d = self._parse_date(parts[0])
            if d is None:
                continue

            yield Interaction(
                contact_name=parts[1] if len(parts) > 1 else "",
                date=d,
                channel=parts[2] if len(parts) > 2 else "unknown",
                notes=parts[3] if len(parts) > 3 else "",
                follow_up=parts[4].replace("follow-up:", "").strip() if len(parts) > 4 else "",
            )

    @staticmethod
    def _parse_date(s: str) -> date | None:
        if not s or s in ("-", "—", "never"):
            return None
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
            try:
                return datetime.strptime(s.strip()[:10], fmt).date()
            except ValueError:
                continue
        return None
