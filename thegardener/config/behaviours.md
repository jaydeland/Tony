# TheGardener Behaviours

## Core Execution Loop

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

## Signal Processing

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

## Input Handling

TheGardener polls multiple input sources:
- **GitHub** - Issues, PRs, project cards via gh CLI
- **WhatsApp** - Messages via Neonize
- **CLI** - Direct commands
- **Extensible** - Add new input adapters

## Output Publishing

Work products are published via outputs module:
- **GitHubPagesOutput** - Publish to GitHub Pages
- **DailyBlogOutput** - Daily work summaries
- **ConsoleOutput** - Direct console output

## Memory Management

All agents share:
- **DuckDB** - Persistent memory database
- **agent_session** - Session tracking
- **task_metrics** - Per-task performance
- **tool_usage** - Tool call analytics
- **memory** - Context, facts, preferences, learnings
