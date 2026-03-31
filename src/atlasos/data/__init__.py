"""Atlas OS data layer — parsers for real-world data sources.

Each parser reads a specific data format and returns typed records
that domain agents use to generate insights.
"""

from atlasos.data.health import HealthRecord, HealthParser
from atlasos.data.finance import Transaction, FinanceParser, BudgetConfig
from atlasos.data.tasks import Task, Project, TaskParser
from atlasos.data.relationships import Contact, Interaction, RelationshipParser

__all__ = [
    "HealthRecord", "HealthParser",
    "Transaction", "FinanceParser", "BudgetConfig",
    "Task", "Project", "TaskParser",
    "Contact", "Interaction", "RelationshipParser",
]
