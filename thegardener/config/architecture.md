# TheGardener Architecture

## System Overview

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

## Component Diagram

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
         │    ┌───────────────┴──────────────┐    │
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

## Config Loading Order

1. **seed.md** (R/O) - Identity and purpose
2. **config/behaviours.md** - Execution behaviors
3. **config/rules.md** - Routing rules
4. **config/agents.md** - Agent registry
5. **Skill frontmatter** - Dynamic skill registration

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

## Dashboard API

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
