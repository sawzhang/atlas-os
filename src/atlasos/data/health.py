"""Health data parser — reads sleep/activity CSV exports.

Supports:
- Generic CSV (date, sleep_hours, steps, heart_rate, recovery_score, mood)
- Apple Health export (apple_health_export/export.xml) — simplified
- Oura Ring JSON export
- Manual log (data/health/manual.md)

All parsers return HealthRecord objects that the health-tracker skill
uses to generate insights and push to the knowledge graph.
"""

from __future__ import annotations

import csv
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean, stdev
from typing import Iterator

logger = logging.getLogger(__name__)


@dataclass
class HealthRecord:
    """A single day's health data snapshot."""

    date: date
    sleep_hours: float | None = None
    sleep_quality: int | None = None    # 1-10
    steps: int | None = None
    active_minutes: int | None = None
    heart_rate_avg: int | None = None
    heart_rate_resting: int | None = None
    recovery_score: int | None = None   # 0-100 (Oura readiness)
    mood_score: int | None = None       # 1-10
    weight_kg: float | None = None
    notes: str = ""

    def is_poor_sleep(self) -> bool:
        return self.sleep_hours is not None and self.sleep_hours < 6.5

    def is_low_activity(self) -> bool:
        return self.steps is not None and self.steps < 4000


class HealthParser:
    """Reads health data from various sources under data/health/."""

    def __init__(self, data_dir: Path | str = "./data/health"):
        self.data_dir = Path(data_dir)

    def load_records(self, days: int = 30) -> list[HealthRecord]:
        """Load up to `days` days of records, newest first."""
        records: dict[date, HealthRecord] = {}
        cutoff = date.today() - timedelta(days=days)

        # Try each data source in priority order
        for record in self._read_generic_csv():
            if record.date >= cutoff:
                records[record.date] = record

        for record in self._read_oura_json():
            if record.date >= cutoff:
                existing = records.get(record.date)
                if existing:
                    self._merge(existing, record)
                else:
                    records[record.date] = record

        for record in self._read_manual_log():
            if record.date >= cutoff:
                existing = records.get(record.date)
                if existing:
                    self._merge(existing, record)
                else:
                    records[record.date] = record

        return sorted(records.values(), key=lambda r: r.date, reverse=True)

    # ── Insights ──────────────────────────────────────────────────────────────

    def sleep_trend(self, days: int = 7) -> dict:
        """Compute rolling sleep stats."""
        records = self.load_records(days=days)
        sleep_vals = [r.sleep_hours for r in records if r.sleep_hours is not None]
        if not sleep_vals:
            return {"avg": None, "trend": "unknown", "poor_nights": 0}

        avg = mean(sleep_vals)
        poor = sum(1 for v in sleep_vals if v < 6.5)

        # Trend: compare first half vs second half
        half = max(1, len(sleep_vals) // 2)
        recent = mean(sleep_vals[:half])
        older = mean(sleep_vals[half:]) if len(sleep_vals) > half else recent
        trend = "improving" if recent > older + 0.3 else (
            "declining" if recent < older - 0.3 else "stable"
        )

        return {
            "avg": round(avg, 1),
            "trend": trend,
            "poor_nights": poor,
            "days_analyzed": len(sleep_vals),
        }

    def activity_streak(self, min_steps: int = 5000) -> int:
        """Count consecutive days meeting the step goal."""
        records = self.load_records(days=30)
        streak = 0
        for record in records:
            if record.steps is not None and record.steps >= min_steps:
                streak += 1
            else:
                break
        return streak

    def recovery_status(self) -> str:
        """Return 'high' | 'medium' | 'low' based on recent recovery scores."""
        records = self.load_records(days=3)
        scores = [r.recovery_score for r in records if r.recovery_score is not None]
        if not scores:
            # Fall back to sleep hours
            sleep = [r.sleep_hours for r in records if r.sleep_hours is not None]
            if not sleep:
                return "unknown"
            avg_sleep = mean(sleep)
            return "high" if avg_sleep >= 7.5 else ("medium" if avg_sleep >= 6.5 else "low")

        avg = mean(scores)
        return "high" if avg >= 70 else ("medium" if avg >= 50 else "low")

    def summary_for_llm(self, days: int = 7) -> str:
        """Generate a compact health context block for LLM system prompts."""
        records = self.load_records(days=days)
        if not records:
            return "No health data available."

        lines = [f"## Health Summary (last {days} days)"]

        trend = self.sleep_trend(days=days)
        if trend["avg"] is not None:
            lines.append(
                f"- Sleep: {trend['avg']}h avg, {trend['trend']}, "
                f"{trend['poor_nights']} poor nights (<6.5h)"
            )

        streak = self.activity_streak()
        latest = records[0]
        if latest.steps is not None:
            lines.append(
                f"- Activity: {latest.steps:,} steps today, "
                f"{streak}-day active streak"
            )

        recovery = self.recovery_status()
        lines.append(f"- Recovery status: {recovery}")

        if latest.mood_score is not None:
            lines.append(f"- Mood (latest): {latest.mood_score}/10")

        # Flag concerns
        if trend.get("poor_nights", 0) >= 3:
            lines.append("⚠️  3+ consecutive poor sleep nights — reduce cognitive load today")
        if recovery == "low":
            lines.append("⚠️  Low recovery — prioritize rest over performance today")

        return "\n".join(lines)

    # ── Parsers ───────────────────────────────────────────────────────────────

    def _read_generic_csv(self) -> Iterator[HealthRecord]:
        """Read data/health/sleep.csv and data/health/activity.csv."""
        for filename in ["sleep.csv", "activity.csv", "health.csv"]:
            path = self.data_dir / filename
            if not path.exists():
                continue
            try:
                with open(path, newline="", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        record = self._parse_csv_row(row)
                        if record:
                            yield record
            except Exception as e:
                logger.warning("Could not read %s: %s", path, e)

    def _parse_csv_row(self, row: dict) -> HealthRecord | None:
        """Parse a CSV row into a HealthRecord. Handles multiple column name conventions."""
        date_val = self._parse_date(
            row.get("date") or row.get("Date") or row.get("startDate") or ""
        )
        if date_val is None:
            return None

        def _float(keys: list[str]) -> float | None:
            for k in keys:
                v = row.get(k, "").strip()
                if v:
                    try:
                        return float(v)
                    except ValueError:
                        pass
            return None

        def _int(keys: list[str]) -> int | None:
            v = _float(keys)
            return int(v) if v is not None else None

        return HealthRecord(
            date=date_val,
            sleep_hours=_float(["sleep_hours", "sleepHours", "Sleep Duration (h)", "duration"]),
            sleep_quality=_int(["sleep_quality", "sleepQuality", "Sleep Score"]),
            steps=_int(["steps", "Steps", "step_count"]),
            active_minutes=_int(["active_minutes", "activeMinutes", "Active Minutes"]),
            heart_rate_avg=_int(["heart_rate_avg", "heartRateAvg", "Avg HR"]),
            heart_rate_resting=_int(["heart_rate_resting", "restingHR", "Resting HR"]),
            recovery_score=_int(["recovery_score", "readiness", "Readiness Score"]),
            mood_score=_int(["mood", "mood_score", "Mood"]),
            weight_kg=_float(["weight_kg", "weight", "Weight (kg)"]),
        )

    def _read_oura_json(self) -> Iterator[HealthRecord]:
        """Read Oura Ring JSON export files."""
        for path in self.data_dir.glob("oura_*.json"):
            try:
                data = json.loads(path.read_text())
                # Oura exports: {"sleep": [...], "activity": [...], "readiness": [...]}
                sleep_by_date: dict[date, dict] = {}
                activity_by_date: dict[date, dict] = {}
                readiness_by_date: dict[date, dict] = {}

                for item in data.get("sleep", []):
                    d = self._parse_date(item.get("summary_date", ""))
                    if d:
                        sleep_by_date[d] = item

                for item in data.get("activity", []):
                    d = self._parse_date(item.get("summary_date", ""))
                    if d:
                        activity_by_date[d] = item

                for item in data.get("readiness", []):
                    d = self._parse_date(item.get("summary_date", ""))
                    if d:
                        readiness_by_date[d] = item

                all_dates = set(sleep_by_date) | set(activity_by_date) | set(readiness_by_date)
                for d in all_dates:
                    s = sleep_by_date.get(d, {})
                    a = activity_by_date.get(d, {})
                    r = readiness_by_date.get(d, {})

                    duration_s = s.get("duration", 0) or s.get("total", 0)
                    yield HealthRecord(
                        date=d,
                        sleep_hours=round(duration_s / 3600, 2) if duration_s else None,
                        sleep_quality=s.get("score"),
                        steps=a.get("steps"),
                        active_minutes=a.get("active_time") // 60 if a.get("active_time") else None,
                        heart_rate_resting=s.get("hr_lowest"),
                        recovery_score=r.get("score"),
                    )
            except Exception as e:
                logger.warning("Could not parse Oura file %s: %s", path, e)

    def _read_manual_log(self) -> Iterator[HealthRecord]:
        """Parse data/health/manual.md — free-form daily entries."""
        path = self.data_dir / "manual.md"
        if not path.exists():
            return

        try:
            content = path.read_text()
            # Pattern: ## YYYY-MM-DD
            sections = re.split(r"^## (\d{4}-\d{2}-\d{2})", content, flags=re.MULTILINE)
            # sections = ['', date1, body1, date2, body2, ...]
            for i in range(1, len(sections) - 1, 2):
                date_str, body = sections[i], sections[i + 1]
                d = self._parse_date(date_str.strip())
                if d is None:
                    continue
                record = HealthRecord(date=d)
                # Extract values from body like "sleep: 7.5h" or "steps: 8000"
                for line in body.splitlines():
                    self._parse_manual_line(line, record)
                yield record
        except Exception as e:
            logger.warning("Could not parse manual log: %s", e)

    def _parse_manual_line(self, line: str, record: HealthRecord) -> None:
        """Extract key: value pairs from a manual log line."""
        line = line.strip().lower()
        patterns = [
            (r"sleep[:\s]+(\d+\.?\d*)h?", "sleep_hours", float),
            (r"steps?[:\s]+(\d+)", "steps", int),
            (r"mood[:\s]+(\d+)", "mood_score", int),
            (r"weight[:\s]+(\d+\.?\d*)", "weight_kg", float),
            (r"recovery[:\s]+(\d+)", "recovery_score", int),
        ]
        for pattern, field, cast in patterns:
            m = re.search(pattern, line)
            if m:
                try:
                    setattr(record, field, cast(m.group(1)))
                except (ValueError, TypeError):
                    pass

    @staticmethod
    def _parse_date(s: str) -> date | None:
        if not s:
            return None
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(s.strip()[:10], fmt).date()
            except ValueError:
                continue
        return None

    @staticmethod
    def _merge(base: HealthRecord, other: HealthRecord) -> None:
        """Fill in None fields in base from other."""
        for f in base.__dataclass_fields__:
            if getattr(base, f) is None and getattr(other, f) is not None:
                setattr(base, f, getattr(other, f))
