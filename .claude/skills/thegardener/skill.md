---
name: thegardener
description: TheGardener autonomous orchestrator for multi-agent systems. Use this skill when running TheGardener loop, processing signals from GitHub/WhatsApp, classifying and routing tasks to specialized agents, creating new agents via teach-agent, or managing input sources. Triggers on "run TheGardener", "start gardener", "process signals", "route task", "orchestrator", "input sources".
version: 2.0.0
tags: [thegardener, orchestrator, multi-agent, signal-processing, task-routing, autonomous, github, whatsapp, dashboard, outputs]
authors: [jasondeland]
inputs:
  signal_source: "Input source: github, whatsapp, cli"
  signal_type: "Signal type: issue, pr, message, command"
  signal_content: "Actual content of the signal"
  cycle_interval: "Polling interval in seconds"
  agent_routing: "Dynamic keyword-to-agent mapping from skill frontmatter"
outputs:
  signal_processor: "Code to process signals from input sources"
  task_classifier: "Classification logic for routing decisions"
  agent_delegator: "Delegation code to route tasks to specialized agents"
  orchestrator_loop: "Main Gardener async loop implementation"
  new_skill_trigger: "Trigger for teach-agent when encountering unknown tasks"
  dashboard_url: "URL to dashboard UI for observability"
  published_content: "Content published via outputs module"
---

# TheGardener - Autonomous Multi-Agent Orchestrator

## Synopsis

TheGardener is an autonomous orchestrator built on the Strands Python SDK that polls inputs from GitHub and WhatsApp, classifies tasks, routes to appropriate agents, and can create new agents via teach-agent for unknown tasks.

## Trigger

- "Run TheGardener"
- "Start the gardener loop"
- "Process inputs from GitHub/WhatsApp"
- "Run the autonomous agent"

## Implementation

### Core Loop

```python
from thegardener import TheGardener, GitHubInput, WhatsAppInput, AgentHarness

# Create harness with shared memory
harness = AgentHarness()

# Create input sources
github = GitHubInput(repo="owner/repo")
whatsapp = WhatsAppInput(allowed_jids=["1234567890@s.whatsapp.net"])

# Create TheGardener (uses AgentWithMemory internally)
gardener = harness.create_gardener()
gardener.input_sources = [github, whatsapp]

# Run
await gardener.run()

# Access dashboard
from thegardener.dashboard.api import app
# Dashboard available at http://localhost:8000

# Publish outputs
from thegardener.outputs import GitHubPagesOutput
pages = GitHubPagesOutput()
await pages.publish("summary.md", content)
```

### Dynamic Task Routing

Routing table is built dynamically from skill frontmatter `tags` and `description`:

| Skill | Frontmatter Tags | Routing Keywords |
|-------|-----------------|------------------|
| obsidian | [obsidian, notes, bookmarks] | obsidian, bookmark, note, vault |
| gsd-2 | [dev, github, fix] | fix, bug, issue, resolve, patch |
| roadmap | [planning, features] | roadmap, plan, feature, milestone |
| web-extract | [scraping, content] | extract, article, scrape, fetch |
| dashboard | [visualization, metrics] | dashboard, chart, metrics, visualize |

Add new skill → automatically routable (no code changes needed).

### Creating TheGardener Agent

```python
from thegardener import AgentHarness, AgentWithMemory, AgentConfig

# Harness manages agent lifecycle and shared memory
harness = AgentHarness()

# TheGardener uses AgentWithMemory for persistent context
gardener = harness.create_gardener()

# All agents share:
# - DuckDB memory database
# - Session tracking
# - Task metrics
# - Tool usage analytics
```

### Signal Types

```python
Signal = {
    "id": "unique-signal-id",
    "source": "github" | "whatsapp" | "cli",
    "type": "issue" | "pr" | "message" | "command",
    "content": "The actual content",
    "metadata": {"from": "sender", "timestamp": "..."},
    "status": "new" | "processing" | "done" | "error"
}
```

## Architecture

```
Input Sources          Agent Harness              Skills as Agents
     │                    │                         │
     ├── GitHub ────────►│                         │
     │                   │    ┌────────────────────┼────► teach-agent
     ├── WhatsApp ──────►│    │                    │           │
     │                   │    │                    │           │ (creates new skill)
     │                   │    ▼                    ▼           ▼
     │                   │  TaskClassifier ──► AgentWithMemory ─► Skill
     │                   │      │               │                   │
     │                   │      └───────────────┴───────────────────┘
     │                   │         Dynamic routing from frontmatter
     │                   │                         │
     │                   │                         ▼
     │                   │              Shared DuckDB Memory
     │                   │              - agent_session
     │                   │              - task_metrics
     │                   │              - tool_usage
     │                   │              - memory
     │                   │                         │
     │                   ▼                         │
     │              Dashboard API ◄────────────────┘
     │              (FastAPI + React)
     │                   │
     │                   ▼
     └──────────────► Outputs Module
                    - GitHubPagesOutput
                    - DailyBlogOutput
                    - ConsoleOutput
```

## New Components (v2.0)

### Dashboard API

Real-time observability into agent activity:

```python
from thegardener.dashboard.api import app

# Start dashboard server
# python -m uvicorn thegardener.dashboard.api:app --reload

# Endpoints:
# GET /api/stats     - Aggregated stats from harness
# GET /api/sessions  - Active/completed sessions
# GET /api/tasks     - Task metrics with filtering
# GET /api/agents    - Available agents and status
# WS  /ws/events     - WebSocket for real-time updates
```

### Outputs Module

Publish work products to external channels:

```python
from thegardener.outputs import GitHubPagesOutput, DailyBlogOutput

# GitHub Pages publishing
pages = GitHubPagesOutput(branch="gh-pages")
url = await pages.publish("docs/api.md", content, {"title": "API Docs"})

# Daily blog
blog = DailyBlogOutput()
url = await blog.publish("Daily summary...", {"date": "2026-03-19"})
```

### YAML Frontmatter

Skills define routing via frontmatter:

```yaml
---
name: obsidian
description: Obsidian vault management agent
tags: [obsidian, bookmark, note, vault]
---
```

Routing table built dynamically from `tags` and `description`.

## Dependencies

- `strands-agents` - Core SDK
- `neonize` - WhatsApp integration
- `gh` CLI - GitHub integration

## Examples

### Process a GitHub Issue

```python
signal = Signal(
    id="github-issue-123",
    source=SignalSource.GITHUB,
    type=SignalType.ISSUE,
    content="Fix bug in auth module - Issue #123"
)

result = await gardener.process_signal(signal)
# Routes to: github-fix agent
```

### Unknown Task Creates New Agent

```python
signal = Signal(
    id="cli-1",
    source=SignalSource.CLI,
    type=SignalType.COMMAND,
    content="Send this to Slack"
)

result = await gardener.process_signal(signal)
# Routes to: teach-agent → creates slack-notify skill
```
