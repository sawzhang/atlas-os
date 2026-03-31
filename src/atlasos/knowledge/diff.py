"""KG diff — what facts changed since a cutoff datetime."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class KGDiff:
    cutoff: datetime
    new_facts: list[dict] = field(default_factory=list)
    changed_facts: list[dict] = field(default_factory=list)  # (old, new) pairs
    total_added: int = 0

    def summary(self) -> str:
        lines = [f"KG diff since {self.cutoff.isoformat()}:"]
        lines.append(f"  New facts:     {len(self.new_facts)}")
        lines.append(f"  Changed facts: {len(self.changed_facts)}")
        lines.append(f"  Total added:   {self.total_added}")
        return "\n".join(lines)
