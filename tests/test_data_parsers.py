"""Tests for all data parsers — health, finance, tasks, relationships, learning."""

from __future__ import annotations

import csv
import json
import textwrap
from datetime import date, timedelta
from pathlib import Path

import pytest


# ── HealthParser ──────────────────────────────────────────────────────────────

class TestHealthParser:
    def test_parse_generic_csv(self, tmp_path):
        from atlasos.data.health import HealthParser

        csv_file = tmp_path / "health.csv"
        csv_file.write_text(
            "date,sleep_hours,steps,heart_rate\n"
            "2026-03-30,7.5,8200,62\n"
            "2026-03-29,6.0,6500,65\n"
        )
        parser = HealthParser(data_dir=tmp_path)
        records = parser.load_records(days=30)
        assert len(records) == 2
        assert records[0].sleep_hours == 7.5
        assert records[0].steps == 8200

    def test_parse_oura_json(self, tmp_path):
        from atlasos.data.health import HealthParser

        oura_file = tmp_path / "oura_2026-03.json"
        oura_file.write_text(json.dumps({
            "sleep": [{
                "summary_date": "2026-03-30",
                "duration": 27000,   # 7.5 hours in seconds
                "score": 85,
                "hr_lowest": 52,
            }],
            "activity": [{
                "summary_date": "2026-03-30",
                "steps": 9200,
            }],
            "readiness": [{
                "summary_date": "2026-03-30",
                "score": 88,
            }],
        }))
        parser = HealthParser(data_dir=tmp_path)
        records = parser.load_records(days=30)
        assert any(r.sleep_hours is not None for r in records)
        oura_rec = next(r for r in records if r.sleep_hours is not None)
        assert oura_rec.sleep_hours == pytest.approx(7.5)

    def test_parse_manual_md(self, tmp_path):
        from atlasos.data.health import HealthParser

        md_file = tmp_path / "manual.md"
        md_file.write_text(textwrap.dedent("""\
            ## 2026-03-30
            - sleep: 8h
            - steps: 9000
            - mood: good
        """))
        parser = HealthParser(data_dir=tmp_path)
        records = parser.load_records(days=30)
        assert len(records) >= 1

    def test_summary_for_llm(self, tmp_path):
        from atlasos.data.health import HealthParser

        csv_file = tmp_path / "health.csv"
        rows = []
        for i in range(7):
            d = (date.today() - timedelta(days=i)).isoformat()
            rows.append(f"{d},{7 + i * 0.1},{8000 + i * 100},62")
        csv_file.write_text("date,sleep_hours,steps,heart_rate\n" + "\n".join(rows))

        parser = HealthParser(data_dir=tmp_path)
        summary = parser.summary_for_llm()
        assert "## Health Summary" in summary
        assert "sleep" in summary.lower()

    def test_empty_data_dir(self, tmp_path):
        from atlasos.data.health import HealthParser

        parser = HealthParser(data_dir=tmp_path)
        records = parser.load_records()
        assert records == []
        summary = parser.summary_for_llm()
        assert summary  # non-empty

    def test_sleep_trend(self, tmp_path):
        from atlasos.data.health import HealthParser

        csv_file = tmp_path / "health.csv"
        rows = []
        for i in range(7):
            d = (date.today() - timedelta(days=i)).isoformat()
            sleep = 6.0 + i * 0.2  # improving trend
            rows.append(f"{d},{sleep},7000,64")
        csv_file.write_text("date,sleep_hours,steps,heart_rate\n" + "\n".join(rows))

        parser = HealthParser(data_dir=tmp_path)
        trend = parser.sleep_trend(days=7)
        assert isinstance(trend, dict)
        assert "avg" in trend
        assert trend["days_analyzed"] == 7

    def test_activity_streak(self, tmp_path):
        from atlasos.data.health import HealthParser

        csv_file = tmp_path / "health.csv"
        rows = []
        # 5 consecutive days with 8000+ steps
        for i in range(5):
            d = (date.today() - timedelta(days=i)).isoformat()
            rows.append(f"{d},7.5,8500,62")
        csv_file.write_text("date,sleep_hours,steps,heart_rate\n" + "\n".join(rows))

        parser = HealthParser(data_dir=tmp_path)
        streak = parser.activity_streak(min_steps=8000)
        assert streak >= 5


# ── FinanceParser ─────────────────────────────────────────────────────────────

class TestFinanceParser:
    def _write_csv(self, path: Path, rows: list[str]) -> None:
        path.write_text("\n".join(rows) + "\n")

    def test_parse_generic_csv(self, tmp_path):
        from atlasos.data.finance import FinanceParser

        csv_file = tmp_path / "transactions.csv"
        self._write_csv(csv_file, [
            "date,description,amount,category",
            "2026-03-15,Salary,5000.00,income",
            "2026-03-16,Rent,-1500.00,housing",
            "2026-03-17,Groceries,-120.00,food",
        ])
        parser = FinanceParser(data_dir=tmp_path)
        txns = parser.load_transactions(days=60)
        assert len(txns) == 3

    def test_auto_categorize(self, tmp_path):
        from atlasos.data.finance import FinanceParser

        csv_file = tmp_path / "transactions.csv"
        self._write_csv(csv_file, [
            "date,description,amount",
            "2026-03-15,Amazon purchase,-45.99",
            "2026-03-16,Starbucks coffee,-6.50",
            "2026-03-17,Netflix subscription,-15.99",
        ])
        parser = FinanceParser(data_dir=tmp_path)
        txns = parser.load_transactions(days=60)
        # Should auto-categorize at least some
        categories = {t.category for t in txns if t.category}
        assert len(categories) > 0

    def test_monthly_summary(self, tmp_path):
        from atlasos.data.finance import FinanceParser

        csv_file = tmp_path / "transactions.csv"
        today = date.today()
        self._write_csv(csv_file, [
            "date,description,amount,category",
            f"{today.isoformat()},Salary,5000.00,income",
            f"{today.isoformat()},Rent,-1500.00,housing",
            f"{today.isoformat()},Food,-300.00,food",
        ])
        parser = FinanceParser(data_dir=tmp_path)
        summary = parser.monthly_summary()
        assert summary["income"] == pytest.approx(5000.0)
        assert summary["expenses"] == pytest.approx(1800.0)
        assert "savings_rate" in summary

    def test_savings_rate_trend(self, tmp_path):
        from atlasos.data.finance import FinanceParser

        csv_file = tmp_path / "transactions.csv"
        rows = ["date,description,amount,category"]
        for i in range(3):
            m = today = date.today() - timedelta(days=30 * i)
            rows.append(f"{m.isoformat()},Salary,5000.00,income")
            rows.append(f"{m.isoformat()},Expenses,-3000.00,housing")
        self._write_csv(csv_file, rows)
        parser = FinanceParser(data_dir=tmp_path)
        trend = parser.savings_rate_trend(months=3)
        assert len(trend) > 0

    def test_summary_for_llm(self, tmp_path):
        from atlasos.data.finance import FinanceParser

        csv_file = tmp_path / "transactions.csv"
        today = date.today().isoformat()
        self._write_csv(csv_file, [
            "date,description,amount,category",
            f"{today},Salary,5000.00,income",
            f"{today},Rent,-1500.00,housing",
        ])
        parser = FinanceParser(data_dir=tmp_path)
        summary = parser.summary_for_llm()
        assert "## Finance" in summary

    def test_empty_data_dir(self, tmp_path):
        from atlasos.data.finance import FinanceParser

        parser = FinanceParser(data_dir=tmp_path)
        txns = parser.load_transactions()
        assert txns == []
        summary = parser.summary_for_llm()
        assert "Finance" in summary

    def test_parse_chase_format(self, tmp_path):
        from atlasos.data.finance import FinanceParser

        csv_file = tmp_path / "chase_transactions.csv"
        self._write_csv(csv_file, [
            "Transaction Date,Post Date,Description,Category,Type,Amount,Memo",
            "03/15/2026,03/16/2026,DIRECT DEPOSIT,Payment,ACH_CREDIT,5000.00,Payroll",
            "03/17/2026,03/18/2026,WHOLE FOODS,Food & Drink,DEBIT,-89.50,",
        ])
        parser = FinanceParser(data_dir=tmp_path)
        txns = parser.load_transactions(days=60)
        assert len(txns) == 2


# ── TaskParser ────────────────────────────────────────────────────────────────

class TestTaskParser:
    def test_parse_markdown_tasks(self, tmp_path):
        from atlasos.data.tasks import TaskParser

        tasks_file = tmp_path / "tasks.md"
        tasks_file.write_text(textwrap.dedent("""\
            ## Work

            - [ ] Write project proposal #high due:2026-04-01
            - [x] Review PR from Alice
            - [ ] Update documentation

            ## Personal

            - [ ] Buy groceries
            - [x] Call dentist
        """))
        parser = TaskParser(data_dir=tmp_path)
        tasks = parser.load_tasks()
        pending = [t for t in tasks if not t.done]
        done = [t for t in tasks if t.done]
        assert len(pending) == 3
        assert len(done) == 2

    def test_task_priority(self, tmp_path):
        from atlasos.data.tasks import TaskParser

        tasks_file = tmp_path / "tasks.md"
        tasks_file.write_text(
            "- [ ] High priority task #high\n"
            "- [ ] Low priority task #low\n"
            "- [ ] Normal task\n"
        )
        parser = TaskParser(data_dir=tmp_path)
        tasks = parser.load_tasks()
        # priority is int: 1=urgent, 2=high, 3=normal, 4=low
        high = [t for t in tasks if t.priority == 2]
        assert len(high) == 1
        assert "High priority" in high[0].text

    def test_task_due_date(self, tmp_path):
        from atlasos.data.tasks import TaskParser

        tasks_file = tmp_path / "tasks.md"
        tasks_file.write_text("- [ ] Submit report due:2026-04-15\n")
        parser = TaskParser(data_dir=tmp_path)
        tasks = parser.load_tasks()
        assert len(tasks) == 1
        assert tasks[0].due_date == date(2026, 4, 15)

    def test_projects_loaded(self, tmp_path):
        from atlasos.data.tasks import TaskParser

        # load_projects() reads projects.md as a markdown table
        projects_file = tmp_path / "projects.md"
        projects_file.write_text(textwrap.dedent("""\
            | Project | Status | Next Action | Deadline | Blockers |
            |---------|--------|-------------|----------|----------|
            | Atlas OS | active | Write tests | 2026-06-01 | - |
            | Weekend Hack | active | Ideate features | - | - |
        """))
        parser = TaskParser(data_dir=tmp_path)
        projects = parser.load_projects()
        assert len(projects) >= 2

    def test_mark_done(self, tmp_path):
        from atlasos.data.tasks import TaskParser

        tasks_file = tmp_path / "tasks.md"
        tasks_file.write_text("- [ ] Write tests\n- [ ] Deploy MVP\n")
        parser = TaskParser(data_dir=tmp_path)
        result = parser.mark_done("Write tests")
        assert result is True
        tasks = parser.load_tasks()
        done = [t for t in tasks if t.done]
        assert len(done) == 1

    def test_add_task(self, tmp_path):
        from atlasos.data.tasks import TaskParser

        tasks_file = tmp_path / "tasks.md"
        tasks_file.write_text("# Tasks\n\n- [ ] Existing task\n")
        parser = TaskParser(data_dir=tmp_path)
        parser.add_task("New important task", section="Work")
        tasks = parser.load_tasks()
        texts = [t.text for t in tasks]
        assert any("New important task" in text for text in texts)

    def test_summary_for_llm(self, tmp_path):
        from atlasos.data.tasks import TaskParser

        tasks_file = tmp_path / "tasks.md"
        tasks_file.write_text(textwrap.dedent("""\
            ## Work
            - [ ] Task A #high
            - [x] Task B
        """))
        parser = TaskParser(data_dir=tmp_path)
        summary = parser.summary_for_llm()
        assert "Work Context" in summary or "## Work" in summary

    def test_empty_tasks_file(self, tmp_path):
        from atlasos.data.tasks import TaskParser

        parser = TaskParser(data_dir=tmp_path)
        tasks = parser.load_tasks()
        assert tasks == []


# ── RelationshipParser ────────────────────────────────────────────────────────

class TestRelationshipParser:
    """contacts.md uses a pipe-delimited table: | Name | Type | Last Contact | Notes | Priority |"""

    def _contacts_table(self, rows: list[str]) -> str:
        header = (
            "| Name | Type | Last Contact | Notes | Priority |\n"
            "|------|------|-------------|-------|----------|\n"
        )
        return header + "\n".join(rows) + "\n"

    def test_parse_contacts(self, tmp_path):
        from atlasos.data.relationships import RelationshipParser

        contacts_file = tmp_path / "contacts.md"
        contacts_file.write_text(self._contacts_table([
            "| Alice Chen | friend | 2026-03-01 | Met at startup event | medium |",
            "| Bob Smith | colleague | 2026-03-20 | Work contact | medium |",
        ]))
        parser = RelationshipParser(data_dir=tmp_path)
        contacts = parser.load_contacts()
        assert len(contacts) == 2
        names = [c.name for c in contacts]
        assert "Alice Chen" in names
        assert "Bob Smith" in names

    def test_needs_followup(self, tmp_path):
        from atlasos.data.relationships import RelationshipParser

        # friend default frequency = 30 days; Alice 40 days overdue
        old_date = (date.today() - timedelta(days=40)).isoformat()
        recent_date = (date.today() - timedelta(days=2)).isoformat()
        contacts_file = tmp_path / "contacts.md"
        contacts_file.write_text(self._contacts_table([
            f"| Alice Chen | friend | {old_date} | - | medium |",
            f"| Bob Smith | friend | {recent_date} | - | medium |",
        ]))
        parser = RelationshipParser(data_dir=tmp_path)
        contacts = parser.load_contacts()
        alice = next(c for c in contacts if c.name == "Alice Chen")
        bob = next(c for c in contacts if c.name == "Bob Smith")
        assert alice.needs_followup() is True
        assert bob.needs_followup() is False

    def test_health_status(self, tmp_path):
        from atlasos.data.relationships import RelationshipParser

        old = (date.today() - timedelta(days=90)).isoformat()
        recent = (date.today() - timedelta(days=5)).isoformat()
        contacts_file = tmp_path / "contacts.md"
        contacts_file.write_text(self._contacts_table([
            f"| Neglected Friend | friend | {old} | - | medium |",
            f"| Active Friend | friend | {recent} | - | medium |",
        ]))
        parser = RelationshipParser(data_dir=tmp_path)
        contacts = parser.load_contacts()
        statuses = {c.name: c.health_status() for c in contacts}
        assert statuses["Neglected Friend"] == "red"
        assert statuses["Active Friend"] in ("green", "yellow")

    def test_add_interaction(self, tmp_path):
        from atlasos.data.relationships import RelationshipParser

        contacts_file = tmp_path / "contacts.md"
        contacts_file.write_text(self._contacts_table([
            "| Alice Chen | friend | 2026-02-01 | - | medium |",
        ]))
        parser = RelationshipParser(data_dir=tmp_path)
        parser.add_interaction("Alice Chen", "call", "Caught up about work")

        interactions_file = tmp_path / "interactions.md"
        assert interactions_file.exists()
        content = interactions_file.read_text()
        assert "Alice Chen" in content
        assert "Caught up about work" in content

    def test_summary_for_llm(self, tmp_path):
        from atlasos.data.relationships import RelationshipParser

        old_date = (date.today() - timedelta(days=45)).isoformat()
        contacts_file = tmp_path / "contacts.md"
        contacts_file.write_text(self._contacts_table([
            f"| Alice Chen | friend | {old_date} | - | medium |",
        ]))
        parser = RelationshipParser(data_dir=tmp_path)
        summary = parser.summary_for_llm()
        assert "Relationship" in summary

    def test_empty_contacts(self, tmp_path):
        from atlasos.data.relationships import RelationshipParser

        parser = RelationshipParser(data_dir=tmp_path)
        contacts = parser.load_contacts()
        assert contacts == []


# ── LearningParser + SM-2 ─────────────────────────────────────────────────────

class TestLearningParser:
    def _write_schedule(self, path: Path, rows: list[str]) -> None:
        header = (
            "# Spaced Repetition Review Schedule\n\n"
            "| Topic | Domain | Last Reviewed | Next Review | Ease (1-5) |\n"
            "|-------|--------|--------------|-------------|------------|\n"
        )
        path.write_text(header + "\n".join(rows) + "\n")

    def test_parse_review_schedule(self, tmp_path):
        from atlasos.data.learning import LearningParser

        schedule_file = tmp_path / "review-schedule.md"
        today = date.today().isoformat()
        self._write_schedule(schedule_file, [
            f"| Python async | programming | 2026-03-25 | {today} | 4 |",
            "| ML basics | data-science | 2026-03-20 | 2026-04-01 | 3 |",
        ])
        parser = LearningParser(data_dir=tmp_path)
        items = parser.load_review_items()
        assert len(items) == 2
        topics = [i.topic for i in items]
        assert "Python async" in topics

    def test_due_today(self, tmp_path):
        from atlasos.data.learning import LearningParser

        schedule_file = tmp_path / "review-schedule.md"
        today = date.today().isoformat()
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        self._write_schedule(schedule_file, [
            f"| Python async | general | 2026-03-25 | {today} | 4 |",
            f"| ML basics | general | 2026-03-24 | {yesterday} | 3 |",
            f"| Rust ownership | general | 2026-03-26 | {tomorrow} | 4 |",
        ])
        parser = LearningParser(data_dir=tmp_path)
        due = parser.due_today()
        topics = [i.topic for i in due]
        assert "Python async" in topics
        assert "ML basics" in topics
        assert "Rust ownership" not in topics

    def test_sm2_review_perfect(self):
        from atlasos.data.learning import ReviewItem

        item = ReviewItem(topic="Test", interval_days=6, repetitions=2, ease_factor=2.5)
        item.review(5)
        assert item.repetitions == 3
        assert item.interval_days > 6
        assert item.ease_factor >= 2.5  # Perfect review keeps/increases ease

    def test_sm2_review_failed(self):
        from atlasos.data.learning import ReviewItem

        item = ReviewItem(topic="Test", interval_days=20, repetitions=5, ease_factor=2.3)
        item.review(1)  # Failed
        assert item.repetitions == 0
        assert item.interval_days == 1
        assert item.ease_factor < 2.3  # Ease decreases on failure

    def test_sm2_ease_floor(self):
        from atlasos.data.learning import ReviewItem

        item = ReviewItem(topic="Test", ease_factor=1.4)
        for _ in range(5):
            item.review(0)  # Repeatedly fail
        assert item.ease_factor >= 1.3  # Never below 1.3

    def test_sm2_first_review(self):
        from atlasos.data.learning import ReviewItem

        item = ReviewItem(topic="New topic", repetitions=0, interval_days=1)
        item.review(4)  # Good first review
        assert item.repetitions == 1
        assert item.interval_days == 1  # First review = 1 day

    def test_sm2_second_review(self):
        from atlasos.data.learning import ReviewItem

        item = ReviewItem(topic="Test", repetitions=1, interval_days=1)
        item.review(4)
        assert item.repetitions == 2
        assert item.interval_days == 6  # Second successful = 6 days

    def test_study_streak(self, tmp_path):
        from atlasos.data.learning import LearningParser

        schedule_file = tmp_path / "review-schedule.md"
        rows = []
        for i in range(5):
            last = (date.today() - timedelta(days=i)).isoformat()
            nxt = (date.today() + timedelta(days=10)).isoformat()
            rows.append(f"| Subject {i} | general | {last} | {nxt} | 4 |")
        self._write_schedule(schedule_file, rows)
        parser = LearningParser(data_dir=tmp_path)
        streak = parser.study_streak()
        assert streak >= 5

    def test_update_review(self, tmp_path):
        from atlasos.data.learning import LearningParser

        schedule_file = tmp_path / "review-schedule.md"
        today = date.today().isoformat()
        self._write_schedule(schedule_file, [
            f"| Python async | programming | 2026-03-25 | {today} | 4 |",
        ])
        parser = LearningParser(data_dir=tmp_path)
        result = parser.update_review("Python async", quality=4)
        assert result is True

        # Check the item was updated
        items = parser.load_review_items()
        item = next(i for i in items if "Python" in i.topic)
        assert item.last_reviewed == date.today()
        assert item.next_review > date.today()

    def test_add_review_item(self, tmp_path):
        from atlasos.data.learning import LearningParser

        schedule_file = tmp_path / "review-schedule.md"
        self._write_schedule(schedule_file, [])
        parser = LearningParser(data_dir=tmp_path)
        parser.add_review_item("Rust ownership", domain="programming")

        items = parser.load_review_items()
        topics = [i.topic for i in items]
        assert "Rust ownership" in topics

    def test_parse_goals(self, tmp_path):
        from atlasos.data.learning import LearningParser

        goals_file = tmp_path / "goals.md"
        goals_file.write_text(textwrap.dedent("""\
            ### Machine Learning

            - Resources: fast.ai, Papers with Code
            - Time: 10
            - Target: Complete ML course and implement 3 projects

            ### Spanish

            - Resources: Duolingo, Pimsleur
            - Time: 5
            - Target: B1 level by end of 2026
        """))
        parser = LearningParser(data_dir=tmp_path)
        goals = parser.load_goals()
        assert len(goals) == 2
        topics = [g.topic for g in goals]
        assert "Machine Learning" in topics
        assert "Spanish" in topics

    def test_summary_for_llm(self, tmp_path):
        from atlasos.data.learning import LearningParser

        schedule_file = tmp_path / "review-schedule.md"
        today = date.today().isoformat()
        self._write_schedule(schedule_file, [
            f"| Python async | programming | 2026-03-25 | {today} | 4 |",
        ])
        parser = LearningParser(data_dir=tmp_path)
        summary = parser.summary_for_llm()
        assert "## Learning Context" in summary

    def test_empty_data_dir(self, tmp_path):
        from atlasos.data.learning import LearningParser

        parser = LearningParser(data_dir=tmp_path)
        items = parser.load_review_items()
        assert items == []
        summary = parser.summary_for_llm()
        assert "Learning Context" in summary
