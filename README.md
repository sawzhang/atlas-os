# Atlas OS

**Personal Agent Operating System** — 50+ coordinated AI agents that manage your work, learning, health, relationships, and finances. Proactive, value-aware, and entirely local.

> In Greek mythology, Atlas holds up the world. Here, Atlas coordinates the full complexity of your life.

[![Tests](https://img.shields.io/badge/tests-135%20passing-brightgreen)](#)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](#)
[![License](https://img.shields.io/badge/license-MIT-green)](#license)

---

## What Is Atlas OS?

Atlas OS is an open-source **Personal Agent Operating System** built on [agent-skills-engine](https://github.com/titanwings/agent-skills-engine). It coordinates specialized AI agents that each own a narrow domain — health, finances, work, learning, relationships — and makes them work together intelligently.

**Why does this matter?** Current AI assistants are stateless and reactive. You ask, they answer. Atlas OS inverts this:

- Agents run on **cron schedules** — your daily brief arrives at 7am without being asked
- Agents **share knowledge** — your health tracker's sleep data informs your work focus agent
- Agents respect your **personal values** — when finance and learning conflict, your value profile resolves it
- Every decision is **logged** — drift from your values is surfaced over time

---

## Architecture

```
User Input / Cron Triggers
(7am daily brief, Friday weekly review, Monday finance check...)
         │
         ▼
 PersistentCoordinatorAgent   ←── SQLite (routing history, agent health)
         │                    ←── ValueProfile (conflict resolution)
         │                    ←── ValueGuard (BEFORE_TOOL_CALL hook)
         │  A2A routing
    ┌────┴──────────────────────────────────────────────────┐
    │                                                       │
    ▼                                                       ▼
chief-of-staff              Domain Agents
    │                       ├── work-focus        (tasks, GitHub, deadlines)
    │                       ├── health-tracker    (sleep, steps, recovery)
    │                       ├── finance-advisor   (budget, savings, trends)
    │                       ├── learning-coach    (SM-2 review, goals)
    │                       ├── relationship-manager (contacts, follow-ups)
    │                       ├── daily-brief       (7am weekday briefing)
    │                       ├── weekly-review     (Friday reflection)
    │                       └── colleague-generator (creates new agents)
    │
    └──→ KnowledgeGraph (versioned, weighted cross-agent facts)
              ↑                           ↓
     KnowledgeSyncExtension        cross_domain_query()
     (extracts facts post-session)  (correlates health ↔ work ↔ finance)

Web Dashboard (atlas serve)
    ├── /              Overview: tasks, agent health
    ├── /knowledge     Facts browser with age/weight
    ├── /values        Conflict history, drift scores
    ├── /costs         LLM spend by day and skill
    └── /skills        Skill catalog with SKILL.md viewer
```

---

## Key Components

| Component | Description |
|-----------|-------------|
| `PersistentCoordinatorAgent` | Routes tasks via A2A; persists routing history to SQLite so performance learning survives restarts |
| `CronRunner` | Proactive scheduler with timezone support, missed-run recovery, manual trigger |
| `KnowledgeGraph` | Versioned fact store with exponential age-decay weights; cross-domain correlation rules |
| `ValueProfile` | 5-level priority system; `ValueGuard` hooks `BEFORE_TOOL_CALL` to block or warn on conflicts |
| `ValueHistoryStore` | Persists every conflict event to `value_events.jsonl`; powers drift detection |
| `Data Parsers` | 5 domain parsers: health (CSV/Oura/Apple Health), finance (generic/Chase/Alipay), tasks (markdown), relationships (contacts table), learning (SM-2 spaced repetition) |
| `Extensions` | `CostTrackerExtension`, `KnowledgeSyncExtension`, `ValueGuardExtension` — all hook into SkillEngine's EventBus |
| `PersonaLibrary` | 8 built-in persona archetypes; batch generation from YAML; copy-on-write versioning |
| `Web Dashboard` | FastAPI + Jinja2 + Tailwind CDN; 5 pages; REST API; WebSocket live updates |

---

## Quick Start

### 1. Install

```bash
git clone https://github.com/yourusername/atlas-os
cd atlas-os

# Using uv (recommended)
uv sync

# Or pip
pip install -e ".[dev]"
```

### 2. Configure

```bash
# Copy and edit config
cp config/value_profile.example.yaml config/value_profile.yaml
# Edit: set your personal values and priorities

# Set up data directory with template files
atlas init

# Add API key
export ANTHROPIC_API_KEY=sk-ant-...
```

### 3. Run

```bash
# Start Atlas OS (coordinator + proactive scheduler)
atlas run

# One-shot queries
atlas ask "What should I focus on today?"
atlas ask "How was my sleep this week?" --skill health-tracker
atlas ask "Review my finances for March" --skill finance-advisor

# Status dashboard (CLI)
atlas status

# Web dashboard
atlas serve                    # → http://127.0.0.1:4242
atlas serve --host 0.0.0.0 --port 8080
```

### 4. Python API

```python
import asyncio
from atlasos.os import AtlasOS

async def main():
    atlas = AtlasOS.from_config("config/atlas.yaml")
    await atlas.startup()
    response = await atlas.ask("Plan my week")
    print(response)
    await atlas.shutdown()

asyncio.run(main())
```

---

## Built-In Agents

| Agent | Skill | Proactive Schedule |
|-------|-------|--------------------|
| **Chief of Staff** | `/chief-of-staff` | — |
| **Daily Brief** | `/daily-brief` | Mon–Fri 7am |
| **Weekly Review** | `/weekly-review` | Friday 6pm |
| **Work Focus** | `/work-focus` | — |
| **Health Tracker** | `/health-tracker` | 9pm (opt-in) |
| **Finance Advisor** | `/finance-advisor` | Monday 10am (opt-in) |
| **Learning Coach** | `/learning-coach` | — |
| **Relationship Manager** | `/relationship-manager` | Wednesday noon (opt-in) |
| **Colleague Generator** | `/colleague-generator` | — |

Enable/disable proactive jobs in `config/atlas.yaml`:

```yaml
scheduler:
  timezone: "America/New_York"
  builtin_jobs:
    daily_brief:
      enabled: true
    finance_advisor:
      enabled: false   # opt-in
```

---

## CLI Reference

```
atlas run                           Start coordinator + scheduler
atlas ask "..."  [--skill NAME]     One-shot query
atlas status                        Tasks, agent health, LLM cost

atlas init                          Create data/ structure with templates
atlas serve [--port 4242]           Start web dashboard

atlas jobs list                     Show scheduled jobs
atlas jobs enable  <job-id>         Enable a job
atlas jobs disable <job-id>         Disable a job
atlas jobs trigger <job-id>         Fire now (bypasses schedule)
atlas jobs history <job-id>         Show run history

atlas knowledge query "..."  [--domain health]
atlas knowledge list  [--domain work] [--limit 20]
atlas knowledge diff  [--days 7]    What changed in the last N days
atlas knowledge stats               Fact counts by domain

atlas values show                   Your value priorities
atlas values conflicts [--days 30]  Conflict event log
atlas values drift    [--days 30]   Per-value alignment scores
atlas values journal add "..."      Log a major decision
atlas values journal list
atlas values prioritize             Re-rank tasks by value alignment

atlas skill list                    List installed skills
atlas skill new                     Interactive skill creator

atlas persona list [--all]          Installed + library catalog
atlas persona create [NAME]         Interactive persona creator
atlas persona clone <name> --as <new>
atlas persona export <name>
atlas persona import <file.yaml>
```

---

## Persona Library

Atlas OS ships 8 pre-built persona archetypes you can generate instantly:

| Slug | Expertise |
|------|-----------|
| `fitness-coach` | Exercise programming, HRV, periodization |
| `financial-advisor` | Portfolio allocation, tax, retirement planning |
| `therapist` | CBT, journaling prompts, emotional processing |
| `language-tutor` | Vocabulary, grammar, immersion, spaced repetition |
| `career-coach` | Job search, salary negotiation, personal branding |
| `nutrition-coach` | Meal planning, macros, gut health |
| `writing-editor` | Prose clarity, structure, copy editing |
| `stoic-advisor` | Stoic philosophy, resilience, cognitive reframing |

```bash
# Create a persona from the library
atlas persona create fitness-coach

# Or with template inheritance (customize base)
```

```python
profile = ColleagueProfile(
    name="my-fitness-coach",
    base_template="fitness-coach",    # inherits library defaults
    communication_style="Brief and data-driven, no fluff",
)
await ColleagueSkillGenerator().write_skill(profile)
```

---

## Value System

Your `config/value_profile.yaml` defines your personal hierarchy:

```yaml
values:
  - name: health
    priority: 1
    keywords: [sleep, exercise, recovery, nutrition]
    stance: conservative

  - name: relationships
    priority: 2
    keywords: [family, friends, social, meet]
    stance: conservative

  - name: growth
    priority: 3
    keywords: [learn, study, course, book, skill]
    stance: progressive

  - name: financial_security
    priority: 4
    keywords: [spend, buy, subscribe, invest]
    stance: conservative
    spending_limit: 200

  - name: impact
    priority: 5
    keywords: [launch, ship, publish, contribute]
    stance: balanced

conflict_resolution:
  surface_threshold: 2        # flag if priority gap ≤ 2
  auto_resolve_threshold: 3   # auto-resolve if gap ≥ 3
```

When `ValueGuard` detects a conflict, it either **blocks** (high severity) or **warns** (appends to the decision context). Every event is persisted to `data/value_events.jsonl`. Run `atlas values drift` after a few weeks to see if your actions align with your stated values.

---

## Knowledge Graph

After each agent session, `KnowledgeSyncExtension` extracts typed facts and stores them:

```
atlas://health/self/sleep_hours      → 7.2  (weight: 0.98, 1 day old)
atlas://work/self/tasks_completed    → 4    (weight: 0.72, 12 days old)
atlas://finance/self/savings_rate    → 0.18 (weight: 0.95, 2 days old)
```

Facts use **exponential decay weighting** (half-life: 30 days). The chief-of-staff can query cross-domain correlations:

```
"Low sleep (5.8h) may be reducing focus (2h today)"
"Strong recovery pattern: 11,200 steps + 8.1h sleep"
```

```bash
atlas knowledge query "sleep affecting focus" --domain health,work
atlas knowledge diff --days 7    # what changed this week
```

---

## Data & Privacy

All data lives on your machine:

```
data/
├── atlas.db              # SQLite: tasks, routing history, scheduled jobs
├── knowledge_graph.json  # Versioned cross-agent facts
├── cost_log.jsonl        # LLM token usage and cost per skill
├── value_events.jsonl    # Conflict history for drift detection
├── decisions.jsonl       # Your decision journal
├── health/               # Health data (CSV exports, Oura JSON)
├── finance/              # Transaction CSVs (Chase, Alipay, generic)
├── tasks/                # Markdown task files
├── relationships/        # contacts.md + interactions.md
└── learning/             # review-schedule.md (SM-2) + goals.md
```

**Nothing is sent externally** except LLM inference calls (Anthropic/OpenAI). You control which API you use via `config/atlas.yaml`.

---

## Project Structure

```
atlas-os/
├── src/atlasos/
│   ├── coordinator/      # PersistentCoordinatorAgent + SQLite store
│   ├── scheduler/        # CronRunner + built-in proactive jobs
│   ├── knowledge/        # KnowledgeGraph, aging, diff, cross-domain queries
│   ├── values/           # ValueProfile, history, drift, task sorter, journal
│   ├── data/             # 5 domain parsers (health, finance, tasks, relationships, learning)
│   ├── extensions/       # CostTracker, KnowledgeSync, ValueGuard
│   ├── persona/          # ColleagueSkillGenerator, library, versioning, batch
│   ├── notify/           # Telegram notifications
│   ├── web/              # FastAPI dashboard (app, API routers, templates)
│   ├── os.py             # AtlasOS main orchestrator
│   ├── cli.py            # `atlas` CLI
│   ├── cli_knowledge.py  # `atlas knowledge` subcommands
│   ├── cli_values.py     # `atlas values` subcommands
│   └── cli_persona.py    # `atlas persona` subcommands
├── skills/               # 9 built-in life-domain skills (SKILL.md format)
├── config/
│   ├── atlas.yaml
│   └── value_profile.example.yaml
├── tests/                # 135 tests, all passing
└── examples/
```

---

## Web Dashboard

```bash
# Install web dependencies
uv pip install "atlas-os[web]"

# Start dashboard
atlas serve
```

Open `http://127.0.0.1:4242`:

| Page | Content |
|------|---------|
| **Overview** | Today's tasks, agent health, recent activity (live WebSocket updates) |
| **Knowledge** | Browse facts by domain, see age/weight badges |
| **Values** | Conflict history, per-value alignment progress bars |
| **Costs** | Daily LLM spend chart, top skills by cost |
| **Skills** | Installed skill catalog, click to expand SKILL.md |

---

## Built On

- **[agent-skills-engine](https://github.com/titanwings/agent-skills-engine)** — skill execution, A2A protocol, EventBus, context forking
- **[colleague-skill](https://github.com/titanwings/colleague-skill)** — dual-layer `work.md` + `persona.md` skill pattern
- **SQLAlchemy + aiosqlite** — async SQLite persistence
- **Pydantic v2** — typed knowledge graph schemas
- **FastAPI + Jinja2** — web dashboard
- **Typer + Rich** — CLI

---

## Contributing

To add a new built-in skill:

1. Create `skills/your-skill/SKILL.md` following the dual-layer pattern
2. Optionally add a proactive job in `src/atlasos/scheduler/builtin_jobs.py`
3. Optionally add a typed fact schema in `src/atlasos/knowledge/schema.py`
4. Add a data parser under `src/atlasos/data/` if the skill reads local data
5. Open a PR

```bash
# Run tests
uv run pytest tests/

# Lint
uv run ruff check src/
```

---

## License

MIT — build your own Personal Agent OS.
