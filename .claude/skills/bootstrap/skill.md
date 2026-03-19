---
name: bootstrap
description: Bootstrap new Gardener instances from the openseed3 template. Use this skill when setting up a new Gardener instance, cloning the seed repo, configuring SSH deploy keys, or interviewing users to create their seed.md. Triggers on "bootstrap", "new gardener", "create instance", "clone gardener", "setup seed", "initialize gardener".
version: 2.0.0
tags: [bootstrap, gardener, setup, clone, seed, ssh, onboarding]
authors: [jasondeland]
inputs:
  gardener_name: "Name for the new Gardener instance"
  target_path: "Destination directory for the clone"
  repo_source: "Source repository (default: openseed3)"
  ssh_key_path: "Path to SSH key for deploy"
  seed_config: "User responses from seed.md interview"
outputs:
  cloned_repo: "New Gardener instance repository"
  ssh_deploy_key: "Configured SSH deploy key"
  seed_md: "Completed seed.md with user configuration"
  bootstrap_log: "Self-healing bootstrap progress log"
---

# Bootstrap - New Gardener Instance Setup

## Purpose

Bootstrap automates creating new Gardener instances from the openseed3 template. It handles:
1. Cloning the seed repository to a new location
2. Setting up SSH deploy keys for GitHub access
3. Interviewing the user to configure their seed.md
4. Self-healing to recover from common setup errors

## Self-Healing Loop

```python
from thegardener import AgentHarness, AgentWithMemory, AgentConfig

async def bootstrap_gardener():
    try:
        # 1. Get AI provider permissions
        if not check_ai_permissions():
            request_permissions()

        # 2. Create harness with shared DuckDB memory
        harness = AgentHarness()

        # 3. Start bootstrap agent with persistent memory
        config = AgentConfig(
            agent_id="bootstrap",
            name="bootstrap-agent",
            system_prompt=BOOTSTRAP_PROMPT,
            model=harness._model,
            memory_db_path="thegardener_memory.db",
        )
        agent = AgentWithMemory(config)
        agent.start_session({"type": "bootstrap"})

        # 4. Run with self-healing
        result = await agent.run_with_retry(
            max_attempts=3,
            recovery_actions=[
                "retry_permission_check",
                "regenerate_ssh_key",
                "fallback_to_https",
            ]
        )

        # 5. Publish outputs
        from thegardener.outputs import GitHubPagesOutput
        pages = GitHubPagesOutput()
        await pages.publish("bootstrap-log.md", result.log)

        # 6. Dashboard observability
        # Dashboard available at http://localhost:8000
        # GET /api/sessions - view bootstrap session
        # GET /api/tasks - view task metrics

        harness.shutdown()
        return result

    except BootstrapError as e:
        # Self-healing: log and suggest recovery
        agent.remember(f"Bootstrap failed: {e}", MemoryType.ERROR)
        log_error(e)
        return suggest_recovery(e)
```

## User Interview Flow

Use selection-style prompts with suggestions based on the user's Gardener description:

### Step 1: AI Provider Selection
```
Which AI Provider should your Gardener use?

Select one:
- [ ] Anthropic (Claude models) - Requires ANTHROPIC_API_KEY
- [ ] OpenAI (GPT models) - Requires OPENAI_API_KEY
- [ ] Ollama (local models) - No API key needed, runs locally

Note: API keys can be set via environment variables or entered during setup.
```

### Step 2: Gardener Name
```
What should your Gardener be named?

Suggestions based on your use case:
- If personal productivity: "my-gardener", "assistant-gardener"
- If team dev: "team-gardener", "sdlc-gardener"
- If research: "research-gardener", "knowledge-gardener"

Or enter custom name: [_____________]
```

### Step 2: Primary Focus
```
What is your Gardener's primary focus?

Select one:
- [ ] Software Development (gsd-2, gh-cli skills)
- [ ] Knowledge Management (obsidian, research skills)
- [ ] Content Extraction (web scraping, article extraction)
- [ ] Dashboard/Analytics (openui-dashboard, metrics)
- [ ] Multi-purpose (all skills enabled)
- [ ] Custom (describe below)

If custom, describe: [_____________]
```

### Step 3: Input Sources
```
Which input sources should your Gardener poll?

Select all that apply:
- [ ] GitHub (issues, PRs, projects)
- [ ] WhatsApp (neonize integration)
- [ ] Discord (discord.py bot)
- [ ] CLI only (manual triggers)
- [ ] RSS feeds (content monitoring)
- [ ] Webhooks (custom integrations)
```

### Step 4: Output Channels
```
Where should your Gardener publish results?

Select all that apply:
- [ ] GitHub Pages (docs, daily blog)
- [ ] Slack posts
- [ ] Email digests
- [ ] Obsidian vault
- [ ] Console/CLI only
- [ ] Custom webhook
```

### Step 5: Skills to Include
```
Which skills should be pre-loaded?

Available skills in openseed3:
- gsd-2 (development automation)
- gh-cli (GitHub operations)
- obsidian (knowledge management)
- teach-agent (skill creation)
- openui-dashboard (dashboards)
- debug (investigation)
- commit (git operations)

Select skills to include (comma-separated): [_____________]
```

### Step 6: Memory Configuration
```
How should your Gardener handle memory?

Select one:
- [ ] Ephemeral (session-only, no persistence)
- [ ] Lightweight (DuckDB, local file)
- [ ] Full (DuckDB + conversation history + metrics)
- [ ] Custom configuration
```

## SSH Deploy Key Setup

```python
def setup_ssh_deploy_key(github_repo: str) -> str:
    """Generate and add SSH deploy key for GitHub repo."""
    import subprocess
    from pathlib import Path

    # Generate SSH key
    ssh_key_path = Path.home() / ".ssh" / f"gardener-{github_repo.replace('/', '-')}"

    subprocess.run([
        "ssh-keygen", "-t", "ed25519",
        "-f", str(ssh_key_path),
        "-N", "",  # No passphrase
        "-C", f"gardener-deploy-{github_repo}"
    ])

    # Add to GitHub deploy keys
    gh_cmd = f"gh repo set-default {github_repo}"
    subprocess.run(gh_cmd, shell=True)

    # Upload public key as deploy key
    public_key = (ssh_key_path.with_suffix(".pub")).read_text()

    gh_deploy = f"""gh api \
        POST /repos/{github_repo}/keys \
        -f title='gardener-deploy' \
        -f key='{public_key}' \
        -f read_only=true"""

    subprocess.run(gh_deploy, shell=True)

    return str(ssh_key_path)
```

## Repository Clone

```python
def clone_seed_repo(source: str = "jasondeland/openseed3", target: str = None) -> Path:
    """Clone openseed3 to new Gardener instance location."""
    import subprocess
    from pathlib import Path

    if not target:
        target = Path.cwd() / "my-gardener"

    # Clone with SSH
    ssh_url = f"git@github.com:{source}.git"
    subprocess.run(["git", "clone", ssh_url, str(target)])

    # Remove git remote
    target_path = Path(target)
    subprocess.run(["git", "remote", "remove", "origin"], cwd=target_path)

    # Initialize new remote if user has repo
    new_remote = input("Enter your new repo URL (or press Enter to skip): ")
    if new_remote:
        subprocess.run(["git", "remote", "add", "origin", new_remote], cwd=target_path)

    return target_path
```

## seed.md Template

Generate seed.md based on user interview responses:

```markdown
# {{gardener_name}} - Autonomous Gardener Instance

## Identity

You are {{gardener_name}}, a {{primary_focus}} Gardener instance.

## Purpose

{{purpose_description}}

## Configuration

### Input Sources
{{input_sources_list}}

### Output Channels
{{output_channels_list}}

### Enabled Skills
{{skills_list}}

### Memory Settings
{{memory_config}}

## Decision Framework

| Input Keywords | Agent |
|---------------|-------|
{{keyword_routing_table}}

## Boot Sequence

1. Load skills from .claude/skills/
2. Initialize memory (DuckDB)
3. Connect input sources
4. Start polling loop
5. Self-heal on errors

## Self-Healing Rules

- If skill not found: invoke teach-agent
- If input fails: retry with backoff
- If memory corrupt: rebuild from backups
- If SSH key missing: regenerate

## Metrics

Track:
- Tasks completed
- Skills created
- Memory accesses
- Tool usage
```

## Error Recovery

Common errors and self-healing actions:

| Error | Recovery Action |
|-------|----------------|
| Permission denied | Re-request AI provider permissions |
| SSH key exists | Reuse existing key or regenerate with new name |
| Git clone fails | Fallback to HTTPS clone |
| seed.md invalid | Regenerate from interview cache |
| Skill not found | Run teach-agent to create skill |
| Memory DB corrupt | Restore from backup or reinitialize |

## Example Usage

```python
from thegardener import AgentHarness, AgentWithMemory, AgentConfig
from thegardener.outputs import GitHubPagesOutput

# Create harness with shared DuckDB memory
harness = AgentHarness()

# Create bootstrap agent with persistent memory
config = AgentConfig(
    agent_id="bootstrap",
    name="bootstrap-agent",
    system_prompt=BOOTSTRAP_PROMPT,
    model=harness._model,
    memory_db_path="thegardener_memory.db",
)
agent = AgentWithMemory(config)
agent.start_session({"type": "bootstrap"})

# Interactive bootstrap
result = await agent.bootstrap(
    mode="interactive",
    interview=True,
    setup_ssh=True,
    clone_repo=True,
)

# Publish outputs
pages = GitHubPagesOutput()
await pages.publish("bootstrap-log.md", result.log)

# View dashboard at http://localhost:8000
# GET /api/sessions - view bootstrap session
# GET /api/tasks - view task metrics

harness.shutdown()
```

## Wrapper Script

Create `bootstrap.py` in the gardener root:

```python
#!/usr/bin/env python3
"""
Bootstrap wrapper script for starting new Gardener instances.

Usage:
    python bootstrap.py              # Interactive mode
    python bootstrap.py --config FILE  # Config file mode
    python bootstrap.py --name NAME    # Quick setup with name
"""

import asyncio
import argparse
from pathlib import Path

from thegardener import bootstrap_gardener

async def main():
    parser = argparse.ArgumentParser(description="Bootstrap new Gardener instance")
    parser.add_argument("--name", help="Gardener name")
    parser.add_argument("--config", help="Config file path")
    parser.add_argument("--target", help="Target directory")
    parser.add_argument("--skip-ssh", action="store_true", help="Skip SSH key setup")
    parser.add_argument("--skip-interview", action="store_true", help="Skip user interview")

    args = parser.parse_args()

    result = await bootstrap_gardener(
        name=args.name,
        config_path=args.config,
        target_path=args.target,
        setup_ssh=not args.skip_ssh,
        interview=not args.skip_interview,
    )

    print(f"Bootstrap complete: {result}")

if __name__ == "__main__":
    asyncio.run(main())
```

## Dependencies

- `strands-agents` - Core SDK
- `gh` CLI - GitHub operations
- `ssh-keygen` - SSH key generation
- `git` - Repository operations
- `duckdb` - Memory database
- `pyyaml` - YAML frontmatter parsing

## New Components (v2.0)

### Dashboard API
Real-time observability into bootstrap progress:
- `GET /api/sessions` - View bootstrap session
- `GET /api/tasks` - View task metrics
- `GET /api/stats` - Aggregated stats

### Outputs Module
Publish bootstrap logs to GitHub Pages:
```python
from thegardener.outputs import GitHubPagesOutput
pages = GitHubPagesOutput()
await pages.publish("bootstrap-log.md", result.log)
```

## Self-Healing Agent

The bootstrap agent is self-healing:

```python
class BootstrapAgent(AgentWithMemory):
    """Self-healing bootstrap agent."""

    async def run_with_retry(self, max_attempts: int = 3):
        for attempt in range(max_attempts):
            try:
                return await self.bootstrap()
            except BootstrapError as e:
                self.remember(f"Bootstrap attempt {attempt + 1} failed: {e}", MemoryType.ERROR)

                if attempt < max_attempts - 1:
                    recovery = self.suggest_recovery(e)
                    await self.apply_recovery(recovery)
                else:
                    raise

        return None

    def suggest_recovery(self, error: BootstrapError) -> RecoveryAction:
        """Suggest recovery action based on error type."""
        if "permission" in str(error).lower():
            return RecoveryAction.REQUEST_PERMISSIONS
        elif "ssh" in str(error).lower():
            return RecoveryAction.REGENERATE_SSH_KEY
        elif "git" in str(error).lower():
            return RecoveryAction.FALLBACK_HTTPS
        elif "seed" in str(error).lower():
            return RecoveryAction.REGENERATE_SEED_MD

        return RecoveryAction.RETRY
```

## Verification

After bootstrap completes, verify:

```python
def verify_bootstrap(result: BootstrapResult) -> bool:
    """Verify bootstrap succeeded."""
    checks = [
        result.cloned_repo.exists(),
        (result.cloned_repo / "seed.md").exists(),
        (result.cloned_repo / ".claude" / "skills").exists(),
        result.ssh_key_path.exists() if result.ssh_key_path else True,
    ]

    return all(checks)
```
