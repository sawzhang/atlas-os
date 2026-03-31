"""Decision journal — log major decisions and value alignment."""
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class DecisionEntry:
    ts: str
    description: str
    values_honored: list[str] = field(default_factory=list)
    values_violated: list[str] = field(default_factory=list)
    outcome: str = ""

    def to_dict(self) -> dict:
        return {
            "ts": self.ts,
            "description": self.description,
            "values_honored": self.values_honored,
            "values_violated": self.values_violated,
            "outcome": self.outcome,
        }


class DecisionJournal:
    def __init__(self, data_dir: str = "./data"):
        self.log_path = Path(data_dir) / "decisions.jsonl"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def append(
        self,
        description: str,
        honored: list[str],
        violated: list[str],
        outcome: str = "",
    ) -> DecisionEntry:
        """Append a new decision entry and return it."""
        entry = DecisionEntry(
            ts=datetime.utcnow().isoformat(),
            description=description,
            values_honored=honored,
            values_violated=violated,
            outcome=outcome,
        )
        try:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry.to_dict()) + "\n")
        except Exception as e:
            logger.warning("Failed to write decision entry: %s", e)
        return entry

    def load_recent(self, limit: int = 20) -> list[DecisionEntry]:
        """Load the most recent decision entries."""
        if not self.log_path.exists():
            return []
        entries = []
        try:
            for line in self.log_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    entries.append(DecisionEntry(
                        ts=data.get("ts", ""),
                        description=data.get("description", ""),
                        values_honored=data.get("values_honored", []),
                        values_violated=data.get("values_violated", []),
                        outcome=data.get("outcome", ""),
                    ))
                except (json.JSONDecodeError, KeyError) as e:
                    logger.warning("Skipping malformed decision line: %s", e)
        except Exception as e:
            logger.warning("Failed to read decision journal: %s", e)

        # Return most recent `limit` entries
        return entries[-limit:]
