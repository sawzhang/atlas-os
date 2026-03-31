"""Finance data parser — reads bank CSV exports and budget config.

Supports:
- Generic CSV (date, amount, description, category)
- Common bank export formats (Chase, Alipay, WeChat Pay)
- Manual YAML budget config
- Investments markdown log

Returns typed Transaction objects and analysis helpers that
the finance-advisor skill uses to generate budget reports.
"""

from __future__ import annotations

import csv
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator

import yaml

logger = logging.getLogger(__name__)


@dataclass
class Transaction:
    """A single financial transaction."""

    date: date
    amount: float           # negative = expense, positive = income
    description: str
    category: str = "uncategorized"
    source: str = ""        # which file it came from

    @property
    def is_expense(self) -> bool:
        return self.amount < 0

    @property
    def is_income(self) -> bool:
        return self.amount > 0

    @property
    def abs_amount(self) -> float:
        return abs(self.amount)


@dataclass
class BudgetConfig:
    """Monthly budget targets by category."""

    categories: dict[str, float] = field(default_factory=dict)
    monthly_income: float = 0.0
    currency: str = "USD"

    @classmethod
    def from_yaml(cls, path: Path | str) -> BudgetConfig:
        path = Path(path)
        if not path.exists():
            return cls()
        try:
            data = yaml.safe_load(path.read_text()) or {}
            return cls(
                categories={k: float(v) for k, v in data.get("categories", {}).items()},
                monthly_income=float(data.get("monthly_income", 0)),
                currency=data.get("currency", "USD"),
            )
        except Exception as e:
            logger.warning("Could not load budget config: %s", e)
            return cls()

    @property
    def total_budgeted(self) -> float:
        return sum(self.categories.values())

    @property
    def budgeted_savings(self) -> float:
        return self.categories.get("savings", 0.0)


# ── Auto-categorization ───────────────────────────────────────────────────────

CATEGORY_PATTERNS: list[tuple[str, list[str]]] = [
    ("food", ["restaurant", "cafe", "coffee", "starbucks", "mcdonald", "pizza",
              "grocery", "supermarket", "whole foods", "trader joe", "食", "餐"]),
    ("transport", ["uber", "lyft", "taxi", "metro", "subway", "gas", "fuel",
                   "parking", "transit", "airline", "滴滴", "地铁"]),
    ("health", ["gym", "fitness", "pharmacy", "doctor", "hospital", "medical",
                "dental", "vision", "yoga", "健身", "医"]),
    ("learning", ["udemy", "coursera", "amazon", "book", "kindle", "course",
                  "training", "教育", "学习"]),
    ("entertainment", ["netflix", "spotify", "apple", "steam", "cinema",
                       "theater", "concert", "游戏", "娱乐"]),
    ("housing", ["rent", "mortgage", "utilities", "electric", "gas",
                 "internet", "water", "房租", "水电"]),
    ("income", ["salary", "payroll", "deposit", "transfer in", "工资", "收入"]),
]


def auto_categorize(description: str) -> str:
    desc_lower = description.lower()
    for category, keywords in CATEGORY_PATTERNS:
        if any(kw in desc_lower for kw in keywords):
            return category
    return "misc"


# ── Parser ────────────────────────────────────────────────────────────────────

class FinanceParser:
    """Reads financial data from data/finance/ directory."""

    def __init__(self, data_dir: Path | str = "./data/finance"):
        self.data_dir = Path(data_dir)
        self._budget: BudgetConfig | None = None

    @property
    def budget(self) -> BudgetConfig:
        if self._budget is None:
            self._budget = BudgetConfig.from_yaml(self.data_dir / "budget.yaml")
        return self._budget

    def load_transactions(self, days: int = 90) -> list[Transaction]:
        """Load all transactions from the past `days` days, newest first."""
        txns: list[Transaction] = []
        cutoff = date.today() - timedelta(days=days)

        for txn in self._read_all_csvs():
            if txn.date >= cutoff:
                txns.append(txn)

        return sorted(txns, key=lambda t: t.date, reverse=True)

    # ── Analysis ──────────────────────────────────────────────────────────────

    def monthly_summary(self, month: date | None = None) -> dict:
        """Compute income, expenses, savings rate for a month."""
        if month is None:
            month = date.today().replace(day=1)

        txns = self.load_transactions(days=90)
        month_txns = [
            t for t in txns
            if t.date.year == month.year and t.date.month == month.month
        ]

        income = sum(t.amount for t in month_txns if t.is_income)
        expenses = sum(t.abs_amount for t in month_txns if t.is_expense)
        savings = income - expenses
        savings_rate = savings / income if income > 0 else 0.0

        by_category: dict[str, float] = {}
        for t in month_txns:
            if t.is_expense:
                by_category[t.category] = by_category.get(t.category, 0) + t.abs_amount

        return {
            "month": month.strftime("%Y-%m"),
            "income": round(income, 2),
            "expenses": round(expenses, 2),
            "savings": round(savings, 2),
            "savings_rate": round(savings_rate, 3),
            "by_category": {k: round(v, 2) for k, v in
                            sorted(by_category.items(), key=lambda x: -x[1])},
        }

    def budget_vs_actual(self, month: date | None = None) -> dict[str, dict]:
        """Compare actual spending to budget by category."""
        summary = self.monthly_summary(month)
        result: dict[str, dict] = {}

        for category, budgeted in self.budget.categories.items():
            if category == "savings":
                continue
            actual = summary["by_category"].get(category, 0.0)
            result[category] = {
                "budgeted": budgeted,
                "actual": round(actual, 2),
                "variance": round(actual - budgeted, 2),
                "over_budget": actual > budgeted,
            }

        return result

    def savings_rate_trend(self, months: int = 3) -> list[dict]:
        """Compute savings rate for each of the last N months."""
        today = date.today()
        results = []
        for i in range(months):
            m = (today.replace(day=1) - timedelta(days=i * 28)).replace(day=1)
            summary = self.monthly_summary(month=m)
            results.append({
                "month": summary["month"],
                "savings_rate": summary["savings_rate"],
                "savings": summary["savings"],
            })
        return results

    def top_expenses(self, days: int = 30, limit: int = 10) -> list[Transaction]:
        """Return the largest single expenses in the period."""
        txns = self.load_transactions(days=days)
        expenses = [t for t in txns if t.is_expense]
        return sorted(expenses, key=lambda t: t.abs_amount, reverse=True)[:limit]

    def summary_for_llm(self, month: date | None = None) -> str:
        """Generate a compact finance context block for LLM prompts."""
        summary = self.monthly_summary(month)
        bva = self.budget_vs_actual(month)
        trend = self.savings_rate_trend(months=3)
        budget = self.budget

        lines = [f"## Finance Summary ({summary['month']})"]
        lines.append(f"- Income: {budget.currency} {summary['income']:,.0f}")
        lines.append(f"- Expenses: {budget.currency} {summary['expenses']:,.0f}")
        sr = summary['savings_rate']
        lines.append(f"- Savings Rate: {sr:.0%} {'✓' if sr >= 0.2 else '⚠️ below 20% target'}")

        if bva:
            over = [(cat, d) for cat, d in bva.items() if d["over_budget"]]
            if over:
                lines.append("- Over budget:")
                for cat, d in over[:3]:
                    lines.append(
                        f"  • {cat}: {budget.currency} {d['actual']:.0f} "
                        f"(budget {d['budgeted']:.0f}, +{d['variance']:.0f})"
                    )

        if len(trend) >= 2:
            prev_rate = trend[1]["savings_rate"]
            direction = "↑" if sr > prev_rate else ("↓" if sr < prev_rate else "→")
            lines.append(f"- Savings rate trend: {direction} vs last month ({prev_rate:.0%})")

        return "\n".join(lines)

    # ── CSV Readers ───────────────────────────────────────────────────────────

    def _read_all_csvs(self) -> Iterator[Transaction]:
        if not self.data_dir.exists():
            return
        for path in self.data_dir.glob("*.csv"):
            yield from self._read_csv(path)

    def _read_csv(self, path: Path) -> Iterator[Transaction]:
        try:
            with open(path, newline="", encoding="utf-8-sig") as f:
                # Peek at header to detect format
                sample = f.read(512)
                f.seek(0)
                fmt = self._detect_format(sample)
                reader = csv.DictReader(f)
                for row in reader:
                    txn = fmt(row, str(path.stem))
                    if txn:
                        yield txn
        except Exception as e:
            logger.warning("Could not read %s: %s", path, e)

    def _detect_format(self, sample: str) -> callable:
        sample_lower = sample.lower()
        if "transaction date" in sample_lower and "post date" in sample_lower:
            return self._parse_chase_row
        if "交易时间" in sample_lower or "商户名称" in sample_lower:
            return self._parse_alipay_row
        return self._parse_generic_row

    @staticmethod
    def _parse_generic_row(row: dict, source: str) -> Transaction | None:
        """Generic: date, amount, description[, category]"""
        date_val = FinanceParser._parse_date(
            row.get("date") or row.get("Date") or row.get("transaction_date") or ""
        )
        if date_val is None:
            return None

        amount_str = (
            row.get("amount") or row.get("Amount") or
            row.get("debit") or row.get("credit") or ""
        ).strip().replace(",", "").replace("$", "")

        try:
            amount = float(amount_str)
        except ValueError:
            return None

        description = (row.get("description") or row.get("Description") or
                       row.get("memo") or row.get("Memo") or "").strip()
        category = row.get("category") or row.get("Category") or auto_categorize(description)

        return Transaction(
            date=date_val,
            amount=amount,
            description=description,
            category=category.lower(),
            source=source,
        )

    @staticmethod
    def _parse_chase_row(row: dict, source: str) -> Transaction | None:
        """Chase bank export: Transaction Date, Post Date, Description, Category, Type, Amount"""
        date_val = FinanceParser._parse_date(row.get("Transaction Date", ""))
        if date_val is None:
            return None
        try:
            amount = float(row.get("Amount", "0").replace(",", ""))
        except ValueError:
            return None
        description = row.get("Description", "").strip()
        category = (row.get("Category") or auto_categorize(description)).lower()
        return Transaction(
            date=date_val, amount=amount,
            description=description, category=category, source=source,
        )

    @staticmethod
    def _parse_alipay_row(row: dict, source: str) -> Transaction | None:
        """Alipay CSV export (simplified)"""
        date_val = FinanceParser._parse_date(
            (row.get("交易时间") or row.get("创建时间") or "")[:10]
        )
        if date_val is None:
            return None
        amount_str = (row.get("金额（元）") or row.get("金额") or "0").replace(",", "")
        try:
            amount = float(amount_str)
        except ValueError:
            return None
        txn_type = row.get("收/支", "")
        if txn_type == "支出":
            amount = -abs(amount)
        description = row.get("商品说明") or row.get("交易对方") or ""
        return Transaction(
            date=date_val, amount=amount,
            description=description, category=auto_categorize(description), source=source,
        )

    @staticmethod
    def _parse_date(s: str) -> date | None:
        if not s:
            return None
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d"):
            try:
                return datetime.strptime(s.strip()[:10], fmt).date()
            except ValueError:
                continue
        return None
