# OpenSeed 3 — TheGardener Multi-Agent Orchestrator

<div align="center">

**Autonomous agents that grow from seeds**

</div>

## Overview

OpenSeed 3 is a template system for creating autonomous AI agents. TheGardener orchestrator processes inputs from GitHub, WhatsApp, and other sources, classifies tasks, routes to specialized skill-agents, and can teach itself new skills for unknown tasks.

## Project Purpose

This repository provides the foundation for **planting new Gardener instances**:

| Component | Purpose |
|-----------|---------|
| **Harness** | Runtime that launches agents with proper context |
| **Seed Template** | Blueprint (`seed-template.md`) for defining new agent identities |
| **Skills** | 12 reusable capabilities (DuckDB, GitHub CLI, Obsidian, etc.) |
| **Base Code** | Core orchestrator, agent memory, and input handling |

**To create a new Gardener instance:**
1. Clone this repository
2. Create a `seed.md` that defines your agent's unique purpose
3. The harness loads the seed and configures the agent

---

## Core Architecture

### 1. The Orchestrator

Self-healing loop that plans and orchestrates based on:
- **seed.md** - Agent identity and purpose definition
- **Memory** - Persistent context, facts, preferences, learnings
- **Learnings** - Accumulated knowledge from past tasks
- **Inputs** - Signals from GitHub, WhatsApp, Discord, etc.

### 2. Generic Agent

Wraps skill.md files as executable agents. Any skill in `.claude/skills/[name]/skill.md` becomes an agent with:
- Persistent memory (DuckDB)
- Session tracking
- Task metrics
- Tool usage logging
- Conversation history

### 3. The Garden

DuckDB-backed persistent storage:
- **Memory** - Context, facts, preferences, learnings
- **Learnings** - Accumulated knowledge from completed tasks
- **Metrics** - Per-task duration, cost, success/failure rates
- **History** - Full conversation and execution history

### 4. The Dashboard

Human interface for:
- **Observability** - See what agents are doing in real-time
- **Approval Gates** - Review and approve before execution
- **Config Settings** - Manage agent preferences, skills, inputs
- **Metrics** - Cost, tokens, success rates, task completion

### 5. Inputs

Pluggable input adapters:
- **GitHub SDLC** - Issues, PRs, projects, actions via gh CLI
- **WhatsApp** - Messages via Neonize Python library
- **Discord** - Messages/events via discord.py
- **Extensible** - Add new sources (Slack, email, webhooks)

### 6. Outputs

Publish work products:
- **Docs** - Generated documentation via GitHub Pages
- **Daily Blog** - Automated work summaries via GitHub Pages
- **Extensible** - Add new outputs (Slack posts, emails, RSS)

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                         Agent Harness                               │
│  - Launches all agents with proper context                          │
│  - Shared DuckDB for memory & metrics                               │
│  - Skill loading & agent creation                                   │
│  - Input/output channel management                                  │
└─────────────────────────────────────────────────────────────────────┘
                              │
         ┌─────────────────────┼─────────────────────┐
         │                     │                     │
         ▼                     ▼                     ▼
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│  TheGardener   │  │   Skill Agents  │  │   Skill Agents  │
│  (Orchestrator) │  │    (gsd-2)     │  │   (obsidian)     │
└────────┬────────┘  └────────┬────────┘  └────────┬────────┘
         │                    │                    │
         │    ┌──────────────┴──────────────┐    │
         │    │                             │    │
         ▼    ▼                             ▼    ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      Shared DuckDB Memory                            │
│  - agent_session: Session tracking & stats                          │
│  - task_metrics: Per-task metrics                                   │
│  - tool_usage: Tool execution tracking                              │
│  - memory: Persistent context/facts/preferences                     │
│  - memory_conversation: Conversation history                        │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Core Components

### Agent Harness (`thegardener/harness.py`)

```python
from thegardener import AgentHarness

harness = AgentHarness()

# Create TheGardener orchestrator
gardener = harness.create_gardener()

# Get any skill as an agent
agent = harness.get_or_create_agent("gsd-2")

# Shutdown cleanly
harness.shutdown()
```

### Agent with Memory (`thegardener/agent.py`)

All agents use `AgentWithMemory` which provides:
- **Persistent Memory**: DuckDB-backed context, facts, preferences, learnings
- **Session Tracking**: Start/end sessions, track stats
- **Task Metrics**: Per-task duration, cost, success/failure
- **Tool Usage Tracking**: Log all tool calls with duration and results
- **Conversation History**: Full message history

### TheGardener (`thegardener/core.py`)

The orchestrator agent that:
- Polls inputs from GitHub and WhatsApp
- Classifies tasks and decides routing
- Delegates to specialized agents
- Creates new agents via teach-agent for unknown tasks

---

## Skills as Agents

Any skill in `.claude/skills/[name]/skill.md` can become an agent:

| Skill | Agent Role |
|-------|------------|
| `teach-agent` | Creates new skills via self-teaching |
| `gsd-2` | Development automation |
| `gh-cli` | GitHub operations |
| `obsidian` | Obsidian vault management |
| `openui-dashboard` | Dashboard generation |
| `neonize-whatsapp` | WhatsApp bot automation |
| `strands-multi-agent` | Multi-agent orchestration |
| `db` | DuckDB analytics |
| `discord` | Discord bot development |
| `thegardener` | Self-orchestration |

---

## Decision Framework

| Input Keywords | Agent |
|---------------|-------|
| obsidian, bookmark, note | `obsidian` |
| fix, bug, issue, resolve | `gsd-2` |
| roadmap, plan, feature | `gsd-2` |
| extract, article, scrape | `teach-agent` → new skill |
| dashboard, chart, metrics | `openui-dashboard` |
| pr, repo, workflow | `gh-cli` |
| [unknown] | `teach-agent` → new skill |

---

## Usage Example

```python
from thegardener import AgentHarness, GitHubInput, WhatsAppInput

# Create harness
harness = AgentHarness(
    memory_db_path="gardener.db",
    skills_dir=".claude/skills"
)

# Create inputs
github = GitHubInput(repo="owner/repo")
whatsapp = WhatsAppInput(allowed_jids=["1234567890@s.whatsapp.net"])

# Create TheGardener
gardener = harness.create_gardener()
gardener.input_sources = [github, whatsapp]

# Get a skill as agent
obsidian_agent = harness.get_or_create_agent("obsidian")
obsidian_agent("Add this bookmark: https://example.com")

# Run TheGardener loop
await gardener.run()

# Check stats
stats = harness.get_all_stats(days=7)
print(stats)

# Shutdown
harness.shutdown()
```

---

## File Structure

```
openseed3/
├── .claude/skills/          # 12 skills with YAML frontmatter
├── thegardener/
│   ├── __init__.py          # Main exports
│   ├── harness.py           # Agent Harness - launches all agents
│   ├── agent.py             # AgentWithMemory - base agent wrapper
│   ├── core.py              # TheGardener orchestrator
│   └── inputs/              # Input sources (GitHub, WhatsApp, CLI)
├── CLAUDE.md                # Project documentation
├── seed-template.md         # Template for new agent instances
└── pyproject.toml           # Python package config
```

---

## Design Principles

1. **Harness manages lifecycle** - Agents are created, tracked, and shutdown by harness
2. **Memory is shared** - All agents can recall context from DuckDB
3. **Metrics are central** - Every task, tool call, and session is tracked
4. **Skills become agents** - Any skill in `.claude/skills/` can be loaded as an agent
5. **Orchestrator delegates** - TheGardener never writes code, it delegates
6. **teach-agent expands** - Unknown tasks → teach-agent → new skill → new agent

---

## Installation

```bash
# Clone the repository
git clone https://github.com/jaydeland/openseed3.git
cd openseed3

# Install dependencies
pip install -e .

# Run TheGardener
python -m thegardener
```

---

## Creating a New Gardener Instance

1. **Clone this template repository**
   ```bash
   git clone https://github.com/jaydeland/openseed3.git my-gardener
   cd my-gardener
   ```

2. **Create your `seed.md`**
   ```markdown
   # My Gardener

   ## Purpose
   [Your unique purpose here]

   ## Skills
   - skill-1
   - skill-2
   - custom-skill

   ## Inputs
   - github: owner/repo
   - whatsapp: +1234567890
   ```

3. **Run your agent**
   ```bash
   python -m thegardener --seed seed.md
   ```

---

## License

MIT

---

<div align="center">

**Planted with OpenSeed** 🌱

</div>
