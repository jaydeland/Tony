---
name: thegardener
description: TheGardener autonomous orchestrator for multi-agent systems. Use this skill when running TheGardener loop, processing signals from GitHub/WhatsApp, classifying and routing tasks to specialized agents, creating new agents via teach-agent, or managing input sources. Triggers on "run TheGardener", "start gardener", "process signals", "route task", "orchestrator", "input sources".
version: 1.0.0
tags: [thegardener, orchestrator, multi-agent, signal-processing, task-routing, autonomous, github, whatsapp]
authors: [jasondeland]
inputs:
  signal_source: "Input source: github, whatsapp, cli"
  signal_type: "Signal type: issue, pr, message, command"
  signal_content: "Actual content of the signal"
  cycle_interval: "Polling interval in seconds"
  agent_routing: "Keyword-to-agent mapping for task classification"
outputs:
  signal_processor: "Code to process signals from input sources"
  task_classifier: "Classification logic for routing decisions"
  agent_delegator: "Delegation code to route tasks to specialized agents"
  orchestrator_loop: "Main Gardener async loop implementation"
  new_skill_trigger: "Trigger for teach-agent when encountering unknown tasks"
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
from thegardener import TheGardener, GitHubInput, WhatsAppInput

# Create input sources
github = GitHubInput(repo="owner/repo")
whatsapp = WhatsAppInput(allowed_jids=["1234567890@s.whatsapp.net"])

# Create TheGardener
gardener = TheGardener(
    input_sources=[github, whatsapp],
    cycle_interval=60,
)

# Run
await gardener.run()
```

### Task Routing

| Input Keywords | Agent/Skill |
|---------------|-------------|
| obsidian, bookmark, note | obsidian agent |
| fix, bug, issue, resolve | github-fix agent |
| roadmap, plan, feature | roadmap agent |
| extract, article, content | web-extract agent |
| dashboard, chart, metrics | dashboard agent |
| pr, repo, workflow | github-ops agent |
| [unknown] | teach-agent → new skill |

### Creating TheGardener Agent

```python
from strands import Agent
from strands.models.anthropic import AnthropicModel

gardener = Agent(
    model=AnthropicModel(),
    system_prompt="""You are TheGardener orchestrator.
    Delegate all tasks to specialized agents. Use teach-agent for unknown tasks.""",
    tools=[
        delegate_to_agent,      # Route to skill agent
        create_new_agent,       # Invoke teach-agent
        check_available_agents, # List skills
        classify_input,         # Determine routing
    ],
)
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
Input Sources          TheGardener              Skills as Agents
     │                    │                         │
     ├── GitHub ────────►│                         │
     │                   │    ┌────────────────────┼────► teach-agent
     ├── WhatsApp ──────►│    │                    │           │
     │                   │    │                    │           │ (creates new skill)
     │                   │    ▼                    ▼           ▼
     │                   │  TaskClassifier ──► Agent ──────► Skill
     │                   │      │               │
     │                   │      └───────────────┴───────────┘
     │                   │         load_skill_as_agent()
     │                   │                         │
     └───────────────────┘                         ▼
                    Results ←───────────────── Output
```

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
