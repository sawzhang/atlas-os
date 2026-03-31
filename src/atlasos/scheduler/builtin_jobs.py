"""Built-in proactive jobs for the life-domain Agent OS.

These are the default scheduled triggers that make Atlas-OS proactive —
agents act without being asked, based on time and your life patterns.
"""

from __future__ import annotations

import uuid
from atlasos.scheduler.models import ScheduledJob, TriggerType


def default_jobs() -> list[ScheduledJob]:
    """Return the default set of proactive life-domain jobs."""
    return [
        ScheduledJob(
            job_id="builtin-daily-brief",
            skill_name="daily-brief",
            cron_expr="0 7 * * 1-5",
            description="Morning briefing: priorities, calendar, blockers (weekdays 7am)",
            default_prompt=(
                "Generate my morning brief. Summarize: today's top 3 priorities, "
                "any calendar events, active project blockers, and one health insight "
                "from recent data. Keep it under 300 words."
            ),
            enabled=True,
            trigger_type=TriggerType.CRON,
        ),
        ScheduledJob(
            job_id="builtin-weekly-review",
            skill_name="weekly-review",
            cron_expr="0 18 * * 5",
            description="Weekly reflection: wins, lessons, next week planning (Friday 6pm)",
            default_prompt=(
                "Run my weekly review. Cover: 3 wins from this week, 1 lesson learned, "
                "progress on active goals, and 3 priorities for next week."
            ),
            enabled=True,
            trigger_type=TriggerType.CRON,
        ),
        ScheduledJob(
            job_id="builtin-health-checkin",
            skill_name="health-tracker",
            cron_expr="0 21 * * *",
            description="Evening health check-in: sleep prep, recovery status (9pm daily)",
            default_prompt=(
                "Quick evening health check. Review today's activity, "
                "suggest sleep prep routine, and flag anything to watch tomorrow."
            ),
            enabled=False,   # Opt-in — can be noisy
            trigger_type=TriggerType.CRON,
        ),
        ScheduledJob(
            job_id="builtin-finance-weekly",
            skill_name="finance-advisor",
            cron_expr="0 10 * * 1",
            description="Weekly finance pulse: budget status, savings rate (Monday 10am)",
            default_prompt=(
                "Weekly finance pulse. Show: spending vs budget this month, "
                "savings rate trend, and one action to improve financial health."
            ),
            enabled=False,   # Opt-in — requires data setup
            trigger_type=TriggerType.CRON,
        ),
        ScheduledJob(
            job_id="builtin-relationship-nudge",
            skill_name="relationship-manager",
            cron_expr="0 12 * * 3",
            description="Mid-week relationship nudge: who to reach out to (Wednesday noon)",
            default_prompt=(
                "Check my relationship graph. Who haven't I connected with recently "
                "that I should reach out to? Suggest 1-2 people with a brief context note."
            ),
            enabled=False,   # Opt-in
            trigger_type=TriggerType.CRON,
        ),
    ]
