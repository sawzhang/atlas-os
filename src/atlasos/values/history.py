"""Persistent conflict event log — mirrors cost_log.jsonl pattern."""
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)


@dataclass
class ConflictEvent:
    ts: str          # ISO datetime
    value_name: str
    severity: str    # "block" | "warn"
    tool_name: str
    command_preview: str  # first 100 chars
    explanation: str


class ValueHistoryStore:
    """Appends ConflictEvent to value_events.jsonl, reads them back."""

    def __init__(self, data_dir: str = "./data"):
        self.log_path = Path(data_dir) / "value_events.jsonl"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, event: ConflictEvent) -> None:
        """Append a single ConflictEvent to the JSONL log."""
        record = {
            "ts": event.ts,
            "value_name": event.value_name,
            "severity": event.severity,
            "tool_name": event.tool_name,
            "command_preview": event.command_preview,
            "explanation": event.explanation,
        }
        try:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
        except Exception as e:
            logger.warning("Failed to write conflict event: %s", e)

    def load_all(self) -> list[ConflictEvent]:
        """Load all ConflictEvents from the JSONL log."""
        if not self.log_path.exists():
            return []
        events = []
        try:
            for line in self.log_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    events.append(ConflictEvent(
                        ts=data["ts"],
                        value_name=data["value_name"],
                        severity=data["severity"],
                        tool_name=data["tool_name"],
                        command_preview=data["command_preview"],
                        explanation=data["explanation"],
                    ))
                except (json.JSONDecodeError, KeyError) as e:
                    logger.warning("Skipping malformed event line: %s", e)
        except Exception as e:
            logger.warning("Failed to read conflict events: %s", e)
        return events

    def load_since(self, cutoff: datetime) -> list[ConflictEvent]:
        """Load ConflictEvents with ts >= cutoff."""
        all_events = self.load_all()
        result = []
        for event in all_events:
            try:
                event_dt = datetime.fromisoformat(event.ts)
                # Strip tzinfo for comparison if cutoff is naive
                if cutoff.tzinfo is None and event_dt.tzinfo is not None:
                    event_dt = event_dt.replace(tzinfo=None)
                elif cutoff.tzinfo is not None and event_dt.tzinfo is None:
                    event_dt = event_dt.replace(tzinfo=cutoff.tzinfo)
                if event_dt >= cutoff:
                    result.append(event)
            except ValueError:
                logger.warning("Could not parse timestamp: %s", event.ts)
        return result
