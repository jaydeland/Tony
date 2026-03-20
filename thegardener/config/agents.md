# TheGardener Registered Agents

## Core Orchestrator Agents

These agents are registered at startup and are essential for TheGardener operation:

| Agent | Source | Role | Required |
|-------|--------|------|----------|
| thegardener | config | Main orchestrator loop | yes |
| teach-agent | skill | Creates new skills for unknown tasks | yes |
| classifier | config | Task classification logic | yes |

## Skill-Based Agents

Agents loaded dynamically from `.claude/skills/`:

| Agent | Skill Path | Triggers | Description |
|-------|-----------|----------|-------------|
| obsidian | .claude/skills/obsidian/skill.md | obsidian, bookmark, note | Knowledge base management |
| gsd-2 | .claude/skills/gsd-2/skill.md | fix, build, implement, refactor | General software development |
| gh-cli | .claude/skills/gh-cli/skill.md | pr, repo, workflow, gh | GitHub operations |
| openui-dashboard | .claude/skills/openui-dashboard/skill.md | dashboard, chart, metrics | Dashboard UI generation |
| db | .claude/skills/db/skill.md | duckdb, sql, database | DuckDB operations |
| strands-multi-agent | .claude/skills/strands-multi-agent/skill.md | agents, orchestration | Multi-agent patterns |
| browser-agent | .claude/skills/browser-agent/skill.md | browser, scrape | Web automation |
| discord | .claude/skills/discord/skill.md | discord, bot | Discord bot dev |
| neonize-whatsapp | .claude/skills/neonize-whatsapp/skill.md | whatsapp, message | WhatsApp bot dev |
| llm-providers | .claude/skills/llm-providers/skill.md | openai, anthropic, ollama | LLM configuration |
| bootstrap | .claude/skills/bootstrap/skill.md | bootstrap, new gardener | Instance creation |

## Agent Registration Methods

### 1. Config-Based (Core Agents)

Core agents are registered in this file and loaded at startup:

```python
# In harness.py
CORE_AGENTS = [
    {"name": "thegardener", "source": "config", "required": True},
    {"name": "classifier", "source": "config", "required": True},
    {"name": "teach-agent", "source": "skill", "required": True},
]
```

### 2. Skill-Based (Dynamic)

Agents auto-registered from `.claude/skills/[name]/skill.md`:

```python
# Auto-discovered from skill frontmatter
for skill_dir in Path(".claude/skills").iterdir():
    if (skill_dir / "skill.md").exists():
        frontmatter = parse_frontmatter(skill_dir / "skill.md")
        register_agent(
            name=frontmatter["name"],
            source=f"skill:{skill_dir.name}",
            triggers=frontmatter.get("tags", []),
        )
```

### 3. Runtime Registration

Agents can be registered at runtime:

```python
# Via teach-agent creating new skill
harness.register_agent(
    name="new-skill",
    source="runtime",
    skill_path=".claude/skills/new-skill/skill.md"
)
```

## Agent Lifecycle

```
registered → created → active → paused → shutdown
                ↓
              error → retry → shutdown
```

- **registered** - Agent defined in config or discovered
- **created** - Agent instance initialized with memory
- **active** - Agent ready to process tasks
- **paused** - Agent temporarily suspended
- **shutdown** - Agent cleaned up and removed

## Agent Configuration

Each agent can have configuration overrides:

```yaml
# config/agent_overrides.yaml (optional)
ogents:
  gsd-2:
    model: "claude-opus-4"
    memory_enabled: true
    max_retries: 3
  obsidian:
    model: "claude-sonnet-4"
    memory_enabled: true
```
