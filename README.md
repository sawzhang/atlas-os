# Atlas OS

**Personal Agent Operating System** — run 50+ specialized AI agents that coordinate your work, learning, health, relationships, and finances.

> In Greek mythology, Atlas holds up the world. Here, Atlas coordinates the full complexity of your life.

---

## What Is This?

Atlas OS is a layer built on top of [agent-skills-engine](https://github.com/titanwings/agent-skills-engine) that turns the vision of a "Personal Agent OS" into reality:

- **50+ specialized agents**, each with deep expertise in one domain
- **Proactive**: agents act without being asked — daily briefs at 7am, weekly reviews on Fridays
- **Coordinated**: agents share facts through a cross-domain knowledge graph
- **Value-aware**: when agents conflict, your personal value profile resolves it
- **Extensible**: create new agents in minutes using the dual-layer skill pattern

Built with the [colleague-skill](https://github.com/titanwings/colleague-skill) pattern: every agent has a `work.md` (capabilities) + `persona.md` (communication style).

---

## Architecture

```
User Input / Cron Triggers (7am daily brief, Friday weekly review...)
         │
         ▼
 PersistentCoordinatorAgent   ←── SQLite (routing history survives restarts)
         │                    ←── ValueProfile (conflict resolution)
         │  A2A routing
    ┌────┴────────────────────────────────────────┐
    │                                             │
    ▼                                             ▼
chief-of-staff              Domain Agents (each a SkillEngine fork)
    │                       ├── work-focus
    │                       ├── learning-coach
    │                       ├── health-tracker
    │                       ├── finance-advisor
    │                       ├── relationship-manager
    │                       ├── daily-brief
    │                       ├── weekly-review
    │                       └── colleague-generator
    │
    └──→ KnowledgeGraph (cross-agent facts)
              ↑
     KnowledgeSyncExtension
     (auto-extracts facts after each session)
```

### Key Components

| Component | What It Does |
|-----------|-------------|
| `PersistentCoordinatorAgent` | Routes tasks + persists routing history to SQLite (survives restarts) |
| `CronRunner` | Proactive scheduler — fires agents on cron schedules |
| `KnowledgeGraph` | Cross-agent fact store (health data visible to chief-of-staff) |
| `ValueProfile` | Resolves conflicts between agents based on your personal priorities |
| `ColleagueSkillGenerator` | Creates new agent skills via structured interview |

---

## Quick Start

### 1. Install

```bash
git clone https://github.com/yourusername/atlas-os
cd atlas-os
pip install -e ".[dev]"
```

### 2. Configure

```bash
cp .env.example .env
# Add your ANTHROPIC_API_KEY

cp config/value_profile.example.yaml config/value_profile.yaml
# Edit your personal values and priorities
```

### 3. Run

```bash
# Start Atlas OS (coordinator + scheduler)
atlas run

# Ask a question
atlas ask "What should I focus on today?"

# Target a specific skill
atlas ask "How was my sleep this week?" --skill health-tracker

# See status
atlas status
```

### 4. Via Python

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

| Agent | Invoke | Proactive Schedule |
|-------|--------|-------------------|
| **Chief of Staff** | `/chief-of-staff` | — |
| **Daily Brief** | `/daily-brief` | Mon-Fri 7am |
| **Weekly Review** | `/weekly-review` | Friday 6pm |
| **Work Focus** | `/work-focus` | — |
| **Learning Coach** | `/learning-coach` | — |
| **Health Tracker** | `/health-tracker` | 9pm (opt-in) |
| **Finance Advisor** | `/finance-advisor` | Monday 10am (opt-in) |
| **Relationship Manager** | `/relationship-manager` | Wednesday noon (opt-in) |
| **Colleague Generator** | `/colleague-generator` | — |

---

## Create a New Agent

### Option 1: Interactive CLI

```bash
atlas skill new
```

Answer 9 questions. Atlas generates `skills/your-agent/SKILL.md` with proper
`work.md` + `persona.md` dual-layer structure.

### Option 2: Python API

```python
from atlasos.persona.generator import ColleagueProfile, ColleagueSkillGenerator, WorkflowItem

profile = ColleagueProfile(
    name="fitness-coach",
    description="Personalized fitness and recovery planning",
    emoji="💪",
    domain_expertise="Exercise science, nutrition timing, recovery protocols",
    workflows=[
        WorkflowItem("training-plan", "Progressive overload plans"),
        WorkflowItem("recovery-check", "HRV + sleep → training intensity"),
    ],
    communication_style="Evidence-based, Huberman-style, protocol-driven",
    tags=["health", "fitness"],
)

generator = ColleagueSkillGenerator(output_dir="./skills")
await generator.write_skill(profile)
# → skills/fitness-coach/SKILL.md ready to invoke as /fitness-coach
```

### Option 3: Invoke `/colleague-generator`

Chat with the colleague-generator agent and it will interview you and create
the skill interactively.

---

## Value Profile

Your value profile tells Atlas how to resolve conflicts between agents.
When `finance-advisor` says "save money" and `learning-coach` says "buy this $400 course",
Atlas checks your values:

```yaml
# config/value_profile.yaml
values:
  - name: health
    priority: 1
  - name: relationships
    priority: 2
  - name: growth
    priority: 3
  - name: financial_security
    priority: 4
```

If `financial_security` ranks #4 and `growth` ranks #3, the system will flag
the tension but lean toward the course. It will surface: "This costs $400.
Your savings rate this month is 18% (target: 20%). Proceed?"

---

## Data & Privacy

All data stays on your machine:

```
data/
├── atlas.db              # SQLite: task history, routing, jobs
├── knowledge_graph.json  # Cross-agent facts
├── daily-brief-*.md      # Generated briefs
├── health/               # Your health data (CSV exports)
├── finance/              # Your finance data (CSV exports)
├── learning/             # Study notes and schedules
└── relationships/        # Contact registry
```

Nothing is sent to external servers except LLM inference API calls
(Anthropic/OpenAI).

---

## Project Structure

```
atlas-os/
├── src/atlasos/
│   ├── coordinator/      # PersistentCoordinatorAgent + SQLite store
│   ├── scheduler/        # CronRunner + built-in life-domain jobs
│   ├── knowledge/        # KnowledgeGraph + typed fact schemas
│   ├── values/           # ValueProfile + conflict resolver
│   ├── persona/          # ColleagueSkillGenerator + templates
│   ├── os.py             # AtlasOS main orchestrator
│   └── cli.py            # `atlas` CLI
├── skills/               # 8 built-in life-domain skills
│   ├── chief-of-staff/
│   ├── daily-brief/
│   ├── weekly-review/
│   ├── work-focus/
│   ├── health-tracker/
│   ├── finance-advisor/
│   ├── learning-coach/
│   ├── relationship-manager/
│   └── colleague-generator/
├── config/
│   ├── atlas.yaml
│   └── value_profile.example.yaml
└── tests/
```

---

## Built On

- **[agent-skills-engine](https://github.com/titanwings/agent-skills-engine)** — skill execution, A2A protocol, EventBus, context forking
- **[colleague-skill](https://github.com/titanwings/colleague-skill)** — dual-layer skill generation pattern
- **SQLAlchemy + aiosqlite** — persistent coordinator state
- **Pydantic v2** — typed knowledge graph schemas
- **Typer + Rich** — CLI

---

## Roadmap

- [ ] **Phase 1** (now): Core infrastructure (coordinator, scheduler, knowledge graph, values)
- [ ] **Phase 2**: Mobile companion app (view daily briefs, approve decisions)
- [ ] **Phase 3**: Native integrations (Apple Health, Google Calendar, Plaid)
- [ ] **Phase 4**: Agent marketplace (share skills with the community)
- [ ] **Phase 5**: Multi-user (family/team Atlas OS instances)

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

To add a new built-in skill:
1. Create `skills/your-skill/SKILL.md` following the dual-layer pattern
2. Add a default job in `src/atlasos/scheduler/builtin_jobs.py` (if proactive)
3. Add a typed fact schema in `src/atlasos/knowledge/schema.py` (if it produces facts)
4. Open a PR

---

## License

MIT — build your own Personal Agent OS.
