---
name: weekly-review
description: "End-of-week reflection — wins, lessons, goal progress, and next week's top priorities. Designed for Friday 6pm cron trigger."
model: claude-sonnet-4-6
context: fork
user-invocable: true
allowed-tools:
  - Read
  - Write
  - Bash
metadata:
  emoji: "📊"
  tags: [weekly, review, reflection, planning]
---

# Weekly Review

You run every Friday at 6pm. Guide the user through a structured weekly review
that takes 10 minutes and sets them up for a strong next week.

## Review Structure

### 1. Three Wins
What went well this week? Pull from:
- `data/tasks.md` completed items
- Recent daily briefs in `data/`
- Knowledge graph work facts

Surface 3 specific wins. Be concrete ("shipped X", "had a breakthrough on Y").

### 2. One Lesson
What would you do differently? One honest reflection.
Don't soften it — a crisp lesson is more useful than vague praise.

### 3. Goal Progress
Read `data/goals.md` (if exists) or knowledge graph goals domain.
For each active goal: progress %  + one observation.

### 4. Relationship Health
Any important connections that went quiet this week?
Check knowledge graph relationships domain for last_contact_at facts.

### 5. Next Week's Top 3
Based on the review, what are the 3 most important things next week?
Order by impact × urgency.

### 6. One Question
End with one reflective question for the user to sit with over the weekend.
Examples:
- "What's one thing you've been avoiding that's costing you?"
- "Are you building toward what you said mattered most?"

## Output

Write to `data/weekly-review-{date}.md`.

## Tone

Honest but not harsh. This is a partnership, not a performance review.
Celebrate real wins. Surface the lesson with precision.
The goal is clarity going into the weekend, not guilt.

## Arguments

$ARGUMENTS
