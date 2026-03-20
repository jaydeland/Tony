# TheGardener - Autonomous Multi-Agent Orchestrator

## Project Purpose

**This project is a template system** for creating new Gardener instances. The harness, seed-template, base code, and skills serve as the foundation for planting new autonomous agents with their own `seed.md` that defines their unique purpose and capabilities.

**To create a new Gardener instance:**

Option A - Use the Bootstrap Script (Recommended):
```bash
python thegardener/bootstrap.py
```

Option B - Manual Setup:
1. Clone this repository
2. Create a `seed.md` that defines your agent's unique identity, purpose, and skills
3. The harness loads the seed and configures the agent accordingly

**Key Components:**
- **Bootstrap** (`thegardener/bootstrap.py`) - Sets up Python env and AI provider, then launches bootstrap agent to handle clone/SSH/interview/seed generation
- **Harness** (`thegardener/harness.py`) - Runtime that launches all agents with proper context
- **Seed Template** (`seed-template.md`) - Blueprint for defining new agent instances
- **Skills** (`.claude/skills/`) - Reusable capabilities that agents can load
- **Base Code** (`thegardener/`) - Core orchestrator, agent memory, and input handling

**Bootstrap Architecture:**
- `plant.sh` → Checks system deps, sets up venv, installs provider packages
- `bootstrap.py` → Script handles provider setup only, agent handles everything else
- **Agent-driven**: The bootstrap agent handles:
  - Repository cloning (SSH with HTTPS fallback)
  - SSH deploy key setup
  - launch.sh script generation
  - seed.md generation (identity only)
  - Self-healing on errors (retry, fallback, recover)

**Script vs Agent Responsibilities:**
| Script | Agent |
|--------|-------|
| Check system deps (gh, git, ssh-keygen) | Clone repository |
| Setup venv | Setup SSH deploy key |
| Install provider package | Create launch.sh |
| Get AI provider permission | Generate seed.md |
| Create agent instance | Verify setup |
| | Self-heal on errors |

**Separation of Concerns:**

| seed.md | bootstrap skill |
|---------|-----------------|
| Gardener identity | Configuration defaults |
| Purpose statement | Setup flow (clone, SSH, launch) |
| Decision framework | Error recovery table |
| Boot sequence | Usage examples |

The bootstrap skill contains all configuration logic and can be updated independently of Gardener instances. The seed.md is the Gardener's "soul" - its identity and purpose only.

---

## Overview

**TheGardener** is an autonomous agent built on the Strands Python SDK that processes inputs from GitHub and WhatsApp (extensible to other sources), decides what actions to take, and can create new specialized agents using the teach-agent skill.

**The Agent Harness** is the runtime that launches all agents (including TheGardener) with proper context, shared memory, and metrics tracking.

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         Agent Harness                               │
│  - Launches all agents with proper context                          │
│  - Shared DuckDB for memory & metrics                             │
│  - Skill loading & agent creation                                  │
│  - Input/output channel management                                 │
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
│  - agent_session: Session tracking & stats                        │
│  - task_metrics: Per-task metrics                                │
│  - tool_usage: Tool execution tracking                             │
│  - memory: Persistent context/facts/preferences                   │
│  - memory_conversation: Conversation history                       │
└─────────────────────────────────────────────────────────────────────┘
```

## Core Architecture

### 1. The Orchestrator (`thegardener/core.py`)

The self-healing loop that plans and orchestrates based on:
- **seed.md** - Agent identity and purpose definition
- **Memory** - Persistent context, facts, preferences, learnings
- **Learnings** - Accumulated knowledge from past tasks
- **Inputs** - Signals from GitHub, WhatsApp, Discord, etc.

```python
async def run_cycle():
    # 1. Poll all inputs
    signals = await gather_signals()

    for signal in signals:
        # 2. Classify task
        task_type = classifier.classify(signal)

        # 3. Get or create agent
        if skill_exists(task_type):
            agent = harness.get_or_create_agent(task_type)
        else:
            # teach-agent learns and creates new skill
            agent = harness.get_or_create_agent("teach-agent")
            agent.learn(signal.content)
            agent = harness.get_or_create_agent(new_skill)

        # 4. Execute with memory
        result = agent(signal.content, task_type=task_type)

        # 5. Store in memory
        agent.remember(f"Processed: {signal.content}", MemoryType.CONTEXT)
```

### 2. Generic Agent (`thegardener/agent.py`)

Wraps skill.md files as executable agents. Any skill in `.claude/skills/[name]/skill.md` becomes an agent:

```python
from thegardener import AgentWithMemory

# Load any skill as an agent
agent = AgentWithMemory("gsd-2")
agent("Execute this task...")

# All agents share:
# - Persistent memory (DuckDB)
# - Session tracking
# - Task metrics
# - Tool usage logging
# - Conversation history
```

### 3. The Garden (`thegardener/memory/`)

DuckDB-backed persistent storage for:
- **Memory** - Context, facts, preferences, learnings
- **Learnings** - Accumulated knowledge from completed tasks
- **Metrics** - Per-task duration, cost, success/failure rates
- **History** - Full conversation and execution history
- **agent_session** - Session tracking and stats
- **task_metrics** - Per-task performance data
- **tool_usage** - All tool calls with duration and results

### 4. The Dashboard (web/)

Human interface for:
- **Observability** - See what agents are doing in real-time
- **Approval Gates** - Review and approve before execution
- **Config Settings** - Manage agent preferences, skills, inputs
- **Metrics** - Cost, tokens, success rates, task completion
- **Memory Browser** - Explore accumulated knowledge

### 5. Inputs (`thegardener/inputs/`)

Pluggable input adapters for signal sources:
- **GitHub SDLC** - Issues, PRs, projects, actions via gh CLI
- **WhatsApp** - Messages via Neonize Python library
- **Discord** - Messages/events via discord.py
- **Extensible** - Add new sources (Slack, email, webhooks, etc.)

```python
from thegardener.inputs import GitHubInput, WhatsAppInput, DiscordInput

github = GitHubInput(repo="owner/repo")
whatsapp = WhatsAppInput(allowed_jids=["1234567890@s.whatsapp.net"])
discord = DiscordInput(token="bot-token", guild_id="guild-id")
```

### 6. Outputs (`thegardener/outputs/`)

Publish work products:
- **Docs** - Generated documentation via GitHub Pages
- **Daily Blog** - Automated work summaries via GitHub Pages
- **Extensible** - Add new outputs (Slack posts, emails, RSS, etc.)

```python
from thegardener.outputs import GitHubPagesOutput

pages = GitHubPagesOutput(branch="gh-pages")
pages.publish("daily-summary.md", content)
pages.publish("docs/api.md", api_docs)
```

## DuckDB Schema

```sql
-- Memory (context, facts, preferences, learnings)
memory (
    id, agent_id, memory_type, content, importance,
    access_count, last_accessed, created_at, expires_at
)

-- Conversation history
memory_conversation (
    id, agent_id, role, content, metadata, created_at
)

-- Session tracking
agent_session (
    id, agent_id, start_time, end_time, status,
    input_signals, output_signals, tasks_completed, tasks_failed,
    total_cost, total_tokens, error_count
)

-- Per-task metrics
task_metrics (
    id, session_id, agent_id, task_type, input_content,
    output_content, status, duration_ms, cost, tokens_used,
    memory_accesses, tools_used, started_at, completed_at
)

-- Tool usage tracking
tool_usage (
    id, session_id, agent_id, task_id, tool_name,
    tool_args, tool_result, duration_ms, success, error_message
)
```

## Skills as Agents

Any skill in `.claude/skills/[name]/skill.md` can become an agent:

### Complete Skills Catalog

| Skill | File Path | Agent Role | Triggers |
|-------|-----------|------------|----------|
| `bootstrap` | `.claude/skills/bootstrap/skill.md` | Bootstrap new Gardener instances | "bootstrap", "new gardener", "create instance", "clone gardener", "setup seed", "initialize gardener" |
| `gsd-2` | `.claude/skills/gsd-2/skill.md` | Full-stack development automation | "gsd", "implement", "feature", "build", "create", "refactor", "add", "update" |
| `gh-cli` | `.claude/skills/gh-cli/skill.md` | GitHub operations via gh CLI | "gh", "github cli", "create pr", "create issue", "repo", "workflow" |
| `obsidian` | `.claude/skills/obsidian/skill.md` | Obsidian vault management | "obsidian", "bookmark", "note", "vault", "knowledge base" |
| `teach-agent` | `.claude/skills/teach-agent/skill.md` | Create new skills via self-teaching | "teach", "learn", "new skill", "create skill", "unknown task" |
| `thegardener` | `.claude/skills/thegardener/skill.md` | Multi-agent orchestrator system | "thegardener", "orchestrator", "multi-agent", "harness", "agent loop" |
| `strands-multi-agent` | `.claude/skills/strands-multi-agent/skill.md` | Strands SDK multi-agent patterns | "sequential", "graph", "swarm", "agents-as-tools", "strands orchestration" |
| `llm-providers` | `.claude/skills/llm-providers/skill.md` | Configure LLM providers (OpenAI, Anthropic, Ollama) | "llm provider", "openai model", "anthropic model", "ollama model", "change model", "add provider" |
| `discord` | `.claude/skills/discord/skill.md` | Discord bot development | "discord", "discord bot", "discord.py", "guild", "discord event" |
| `neonize-whatsapp` | `.claude/skills/neonize-whatsapp/skill.md` | WhatsApp bot automation | "whatsapp", "neonize", "whatsapp bot", "message bot" |
| `browser-agent` | `.claude/skills/browser-agent/skill.md` | Browser automation via Vercel SDK | "browser", "web automation", "scrape", "browser agent", "vercel browser" |
| `openui-dashboard` | `.claude/skills/openui-dashboard/skill.md` | Dashboard UI generation | "dashboard", "chart", "metrics", "openui", "ui dashboard" |
| `db` | `.claude/skills/db/skill.md` | DuckDB database operations | "duckdb", "database", "db query", "sql", "data analysis" |

### Skill Categories

**Core Gardener Skills:**
- `bootstrap` - Initial setup and onboarding
- `thegardener` - Multi-agent orchestration
- `teach-agent` - Skill creation and learning

**Development Skills:**
- `gsd-2` - General software development
- `gh-cli` - GitHub operations
- `strands-multi-agent` - Agent orchestration patterns

**Input/Output Skills:**
- `neonize-whatsapp` - WhatsApp input handling
- `discord` - Discord input handling
- `openui-dashboard` - Dashboard output generation

**Knowledge & Memory Skills:**
- `obsidian` - Knowledge base management
- `db` - Persistent data storage

**Model & Tool Skills:**
- `llm-providers` - LLM provider configuration
- `browser-agent` - Web browsing and extraction

### Strands SDK Maintenance Note

The `.claude/skills/strands-multi-agent/skill.md` includes a local API reference (`.claude/skills/strands-multi-agent/API-REF.md`) for Strands Agents SDK v1.31. **When updating the Strands Python SDK version in `requirements.txt`, you must also update `API-REF.md`** to keep API signatures in sync. Update the version header and verify all method signatures match the new SDK version.

## TheGardener Loop

```python
async def run_cycle():
    # 1. Poll all inputs
    signals = await gather_signals()

    for signal in signals:
        # 2. Classify task
        task_type = classifier.classify(signal)

        # 3. Get or create agent
        if skill_exists(task_type):
            agent = harness.get_or_create_agent(task_type)
        else:
            # teach-agent learns and creates new skill
            agent = harness.get_or_create_agent("teach-agent")
            agent.learn(signal.content)
            agent = harness.get_or_create_agent(new_skill)

        # 4. Execute with memory
        result = agent(signal.content, task_type=task_type)

        # 5. Store in memory
        agent.remember(f"Processed: {signal.content}", MemoryType.CONTEXT)
```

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

## Design Principles

1. **Harness manages lifecycle** - Agents are created, tracked, and shutdown by harness
2. **Memory is shared** - All agents can recall context from DuckDB
3. **Metrics are central** - Every task, tool call, and session is tracked
4. **Skills become agents** - Any skill in `.claude/skills/` can be loaded as an agent
5. **Orchestrator delegates** - TheGardener never writes code, it delegates
6. **teach-agent expands** - Unknown tasks → teach-agent → new skill → new agent

## File Structure

```
thegardener/
├── __init__.py          # Main exports
├── harness.py           # Agent Harness - launches all agents
├── agent.py             # AgentWithMemory - base agent wrapper
├── core.py              # TheGardener orchestrator
└── inputs/
    └── __init__.py     # Input sources (GitHub, WhatsApp, CLI)
```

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
