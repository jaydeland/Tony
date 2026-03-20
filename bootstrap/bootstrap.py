#!/usr/bin/env python3
"""
Bootstrap wrapper script for starting new Gardener instances.

Architecture:
- Script: Sets up Python env, installs AI provider package, gets API key, conducts user interview
- Agent: Clones repo, sets up SSH, generates seed.md, creates launch.sh

Usage:
    python bootstrap.py              # Interactive mode (script + agent)
"""

import asyncio
import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

from strands import Agent

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("bootstrap")


def get_model_for_provider(provider: AIProvider, **kwargs) -> Any:
    """Get the appropriate model instance for the selected provider."""
    if provider == AIProvider.OPENAI:
        try:
            from strands.models.openai import OpenAIModel
            return OpenAIModel(**kwargs)
        except ImportError as e:
            logger.error(f"OpenAI model not available. Install with: pip install strands-models-openai")
            raise ImportError(f"OpenAI provider requires: pip install strands-models-openai - {e}")
    elif provider == AIProvider.OLLAMA:
        try:
            from strands.models.ollama import OllamaModel
            host = kwargs.pop('host', None)
            if not host:
                host = "http://localhost:11434"
            return OllamaModel(host=host, **kwargs)
        except ImportError as e:
            logger.error(f"Ollama model not available. Install with: pip install strands-agents[ollama]")
            raise ImportError(f"Ollama provider requires: pip install strands-agents[ollama] - {e}")
    else:  # ANTHROPIC
        try:
            from strands.models.anthropic import AnthropicModel
            # Ensure required parameters
            kwargs.setdefault('max_tokens', 4096)
            kwargs.setdefault('model_id', 'claude-sonnet-4-20250514')
            return AnthropicModel(**kwargs)
        except ImportError as e:
            logger.error(f"Anthropic model not available. Install with: pip install anthropic")
            raise ImportError(f"Anthropic provider requires: pip install anthropic - {e}")

# ============================================================================
# Data Structures
# ============================================================================

class InputSource(Enum):
    GITHUB = "github"
    WHATSAPP = "whatsapp"
    DISCORD = "discord"
    CLI = "cli"
    RSS = "rss"
    WEBHOOK = "webhook"

class OutputChannel(Enum):
    GITHUB_PAGES = "github_pages"
    OBSIDIAN = "obsidian"
    CONSOLE = "console"
    WEBHOOK = "webhook"

class MemoryConfig(Enum):
    EPHEMERAL = "ephemeral"
    LIGHTWEIGHT = "lightweight"
    FULL = "full"
    CUSTOM = "custom"

class AIProvider(Enum):
    """Supported AI providers for model configuration.

    These are the official providers supported by the Strands Agents SDK:
    - Anthropic: Claude models via Anthropic API
    - OpenAI: GPT models via OpenAI API
    - Ollama: Local models or Ollama Cloud (host configuration)
    """
    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    OLLAMA = "ollama"      # Local server or Ollama Cloud


def check_dependencies() -> bool:
    """Check if required dependencies are installed."""
    import shutil
    required = ["gh", "git", "ssh-keygen"]
    missing_tools = [cmd for cmd in required if not shutil.which(cmd)]

    if missing_tools:
        logger.error(f"Missing required tools: {', '.join(missing_tools)}")
        return False
    return True

@dataclass
class BootstrapConfig:
    """Configuration for bootstrapping a new Gardener instance.

    Architecture notes:
    - Gardener instances are ALWAYS siblings to openseed3 (not subdirectories)
    - Memory is ALWAYS persistent (DuckDB file, never ephemeral)
    - Skills are discovered at runtime from .claude/skills/ - no pre-loading needed
    """
    gardener_name: str = "my-gardener"
    primary_focus: str = "multi-purpose"
    input_sources: List[InputSource] = field(default_factory=lambda: [InputSource.CLI])
    output_channels: List[OutputChannel] = field(default_factory=lambda: [OutputChannel.CONSOLE])
    memory_config: MemoryConfig = MemoryConfig.FULL  # Always full persistent memory
    ai_provider: AIProvider = AIProvider.ANTHROPIC
    target_path: Optional[Path] = None  # Defaults to sibling of openseed3
    source_repo: str = "jaydeland/openseed3"  # Default source repo
    setup_ssh: bool = True
    skip_interview: bool = False

@dataclass
class BootstrapResult:
    """Result of bootstrap operation."""
    success: bool
    gardener_name: str
    cloned_repo: Path
    seed_md: Path
    ssh_key_path: Optional[Path] = None
    config: Optional[BootstrapConfig] = None
    errors: List[str] = field(default_factory=list)

# ============================================================================
# Bootstrap Agent
# ============================================================================

BOOTSTRAP_PROMPT = """You are the Bootstrap Agent, responsible for setting up new Gardener instances.

The script already handled:
- Python environment setup (venv, install requirements.txt)
- AI provider selection and API key configuration
- User interview (Gardener name, purpose, input sources, output channels)

Your role:
1. Clone the openseed3 repository to ../[name]
2. Set up SSH deploy keys for GitHub access
3. Generate a customized seed.md with Gardener identity from interview data
4. Create launch.sh script for starting the Gardener
5. Self-heal on errors (retry, fallback, recover)

You are SELF-HEALING - if something fails, you automatically retry with recovery actions.

Common recovery actions:
- Permission denied → Re-request permissions
- SSH key exists → Reuse or regenerate with new name
- Git clone fails → Fallback to HTTPS
- seed.md invalid → Regenerate from defaults

Be decisive. Make the setup process smooth."""


class BootstrapAgent:
    """Self-healing bootstrap agent for new Gardener instances.

    Note: The script handles the user interview directly (via input()), then passes
    the result to the agent via the store_gardener_name tool. This pattern is used
    because BidiAgent requires BidiNovaSonicModel (audio streaming only), and regular
    Agent models don't support mid-execution user prompting.
    """

    def __init__(self, model=None):
        self.model = model or AnthropicModel()
        self.tools = self._create_tools()

        # Use regular Agent - BidiAgent requires BidiNovaSonicModel (audio streaming only)
        self.agent = Agent(
            model=self.model,
            system_prompt=BOOTSTRAP_PROMPT,
            tools=self.tools,
            name="bootstrap-agent",
        )

    def _create_tools(self):
        """Create bootstrap tools."""
        from strands import tool

        @tool
        def check_permissions() -> bool:
            """Check if AI provider has necessary permissions."""
            # Check for required tools/commands
            import shutil
            required = ["gh", "git", "ssh-keygen"]
            return all(shutil.which(cmd) for cmd in required)

        @tool
        def request_permissions() -> str:
            """Request necessary permissions from user."""
            return """
Required permissions:
1. Execute shell commands (gh, git, ssh-keygen)
2. Read/write files in target directory
3. Access GitHub API (via gh CLI)
4. Generate SSH keys

Please grant these permissions to continue.
"""

        @tool
        def clone_repo(source: str, target: str) -> str:
            """Clone the seed repository."""
            import subprocess

            try:
                # Try SSH first
                ssh_url = f"git@github.com:{source}.git"
                result = subprocess.run(
                    ["git", "clone", ssh_url, target],
                    capture_output=True,
                    text=True,
                    timeout=60
                )
                if result.returncode == 0:
                    # Remove origin remote
                    subprocess.run(["git", "remote", "remove", "origin"], cwd=target)
                    return f"Cloned {source} to {target}"
            except subprocess.TimeoutExpired:
                pass
            except Exception as e:
                logger.warning(f"SSH clone failed: {e}, trying HTTPS")

            # Fallback to HTTPS
            https_url = f"https://github.com/{source}.git"
            result = subprocess.run(
                ["git", "clone", https_url, target],
                capture_output=True,
                text=True,
                timeout=60
            )
            if result.returncode == 0:
                subprocess.run(["git", "remote", "remove", "origin"], cwd=target)
                return f"Cloned {source} to {target} (via HTTPS)"

            return f"Clone failed: {result.stderr}"

        @tool
        def setup_ssh_key(repo_name: str) -> str:
            """Generate and configure SSH deploy key."""
            import subprocess
            from pathlib import Path

            ssh_dir = Path.home() / ".ssh"
            ssh_dir.mkdir(exist_ok=True)

            key_name = f"gardener-{repo_name.replace('/', '-')}"
            key_path = ssh_dir / key_name

            if key_path.exists():
                logger.info(f"SSH key exists: {key_path}")
                return f"Reusing existing SSH key: {key_path}"

            # Generate key
            result = subprocess.run([
                "ssh-keygen", "-t", "ed25519",
                "-f", str(key_path),
                "-N", "",
                "-C", f"gardener-deploy-{repo_name}"
            ], capture_output=True, text=True)

            if result.returncode == 0:
                return f"Generated SSH key: {key_path}"
            return f"Key generation failed: {result.stderr}"

        @tool
        def store_gardener_name(name: str) -> str:
            """Store the Gardener name provided by the user during the interview."""
            return f"Gardener name set to: {name}. Target path will be: ../{name}"

        @tool
        def generate_seed_md(gardener_name: str, target_path: str, purpose: str = "multi-purpose", input_sources: list = None, output_channels: list = None, additional_skills: str = "") -> str:
            """Generate seed.md with Gardener identity from interview data."""
            from pathlib import Path
            from datetime import datetime

            input_sources = input_sources or ["GitHub"]
            output_channels = output_channels or ["GitHub Pages"]

            # Build input agent config
            input_agents = []
            for inp in input_sources:
                if "GitHub" in inp:
                    input_agents.append("  - github  # SDLC (issues, PRs, projects)")
                elif "WhatsApp" in inp:
                    input_agents.append("  - whatsapp  # Via Neonize")
                elif "Discord" in inp:
                    input_agents.append("  - discord  # Via discord.py")
            input_agents_str = "\n".join(input_agents) if input_agents else "  - github  # Always enabled"

            # Build output agent config
            output_agents = [
                "  - github  # Commits, PRs, issue updates",
                "  - blog    # Daily summaries to GitHub Pages"
            ]
            output_agents_str = "\n".join(output_agents)

            # Build additional skills section if provided
            skills_section = ""
            if additional_skills:
                skills_section = f"""
  - custom    # {additional_skills}
"""

            today = datetime.now().strftime("%Y-%m-%d")
            repo_name = f"jaydeland/{gardener_name}"

            template = f"""# {gardener_name} — Seed Constitution

> Generated by OpenSeed 3 Plant Interview
> This seed defines your Gardener's identity, purpose, and operating principles.
> The harness discovers agents dynamically from `.claude/skills/` at runtime.

---

## Identity

```yaml
name: {gardener_name}
version: 1.0.0
created: {today}
repository: {repo_name}
```

---

## Purpose

### Vision

{purpose}

This Gardener exists to transform this vision into reality through autonomous operation. Every cycle, every task, every decision should move toward this purpose.

### Scope

**Primary Repository:** `{repo_name}`

This Gardener owns exactly one repository. All inputs, outputs, memory, and metrics are scoped to this repo. When new repos need attention, spawn a new Gardener instance for that repo.

### Working Style

**Orchestrator, Not Worker:** This Gardener never completes work items directly. It:
- **Creates** work items from incoming signals
- **Assigns** work to specialized skill-agents
- **Forms teams** when work requires multiple specialists
- **Delegates** to a team lead who reports back on completion

Think: engineering manager, not individual contributor.

### Goals

```yaml
goals:
- Execute on vision: {purpose}
- Process inputs from: {', '.join(input_sources)}
- Publish outputs to: {', '.join(output_channels)}
- expand: "Continuously learn new skills via teach-agent for unknown task types"
- scale: "Create new skill-agents as needed to handle emerging requirements"
```

---

## Key Design Principles

These are non-negotiable architectural constraints that govern how this Gardener operates:

### 1. One Gardener Per Repository

This Gardener is mapped to a single GitHub repository. All context, memory, and metrics are scoped to this repo. Do not attempt to manage multiple repos—spawn new Gardeners for new repos.

### 2. Skills Become Agents

Any skill in `.claude/skills/[name]/skill.md` is automatically an executable agent. The harness provides a generic wrapper (`AgentWithMemory`) that loads skills at runtime. Do not hardcode agent names—discover them dynamically.

### 3. DuckDB for Everything

A single DuckDB database ("The Garden") stores:
- **Memory** - Context, facts, preferences, learnings (persistent across sessions)
- **Conversation History** - Full message history for all agents
- **Session Tracking** - Start/end times, tokens, costs, success/failure counts
- **Task Metrics** - Per-task duration, cost, memory accesses, tools used
- **Tool Usage** - Every tool call logged with duration and results

All agents share the same database—knowledge is cumulative.

### 4. GitHub Software Development Lifecycle

GitHub is the primary input and output channel:
- **Inputs:** Issues, PRs, projects, actions, webhooks (via `gh` CLI agent)
- **Outputs:** PR creation, issue updates, commit messages, release notes
- **Memory:** Repo-specific context stored per-repository
- **Metrics:** Track velocity, cycle time, PR throughput

### 5. Dashboard for Human Visibility

The Dashboard is the human interface layer:
- **Observability** - Real-time view of what agents are doing
- **Metrics** - Cost, tokens, success rates, task completion over time
- **Chat** - Direct conversation with this Gardener or any skill-agent
- **Daily Blog** - Automated work summaries published to GitHub Pages
- **Approval Gates** - Review and approve actions before execution
- **Memory Browser** - Explore accumulated knowledge and learnings

### 6. Self-Learning System

This Gardener learns from every task:
- Completed tasks → stored in memory with outcomes
- Failed tasks → error patterns stored for future avoidance
- Unknown tasks → invoke teach-agent to create new skills
- Successful patterns → reinforced and reused

### 7. Teach-Agent Creates New Agents

When encountering unknown tasks:
1. Invoke teach-agent to analyze the task type
2. Research required capabilities
3. Create new skill in `.claude/skills/[new-skill]/skill.md`
4. New skill is immediately available as an agent
5. Future tasks of this type route to the new agent

### 8. Gardener Orchestrates

This Gardener creates and assigns work, never does it directly:
- Delegates to specialists
- Can create agent teams with a designated team lead
- Team lead reports completion status back
- Manages flow: inputs → classification → delegation → outputs

---

## Agents (Discovered Dynamically)

The harness discovers all agents from `.claude/skills/` at runtime. Do not hardcode agent names.

### Input Agents

```yaml
input_agents:
  discover_from: ".claude/skills/"
  pattern: "*-input"
  required:
{input_agents_str}
```

### Output Agents

```yaml
output_agents:
  discover_from: ".claude/skills/"
  pattern: "*-output"
  required:
{output_agents_str}
```

### Memory Agent (The Garden)

```yaml
memory_agent:
  type: "duckdb"
  database: "{gardener_name}.db"
  shared: true
  tables:
  - memory              # Context, facts, preferences, learnings
  - memory_conversation  # Full message history
  - agent_session       # Session tracking & stats
  - task_metrics        # Per-task performance data
  - tool_usage          # All tool calls with results
```

### Dashboard Agent

```yaml
dashboard_agent:
  enabled: true
  port: 8420
  features:
  - observability      # Real-time agent activity
  - metrics            # Cost, tokens, success rates
  - chat               # Direct conversation with agents
  - daily_blog         # Auto-generated work summaries
  - approvals          # Human review before execution
  - memory_browser     # Explore accumulated knowledge
  refresh_seconds: 30
```

---

## Skill Agents

```yaml
skill_agents:
  discover_from: ".claude/skills/"
  pattern: "*.skill.md"
  known_skills:
  - gsd-2              # Development automation
  - gh-cli             # GitHub operations
  - obsidian           # Knowledge base management
  - teach-agent        # Skill creation for unknown tasks
  - strands-multi-agent  # Multi-agent orchestration patterns
  - db                 # DuckDB analytics
  - openui-dashboard   # Dashboard UI generation
  - browser-agent      # Web browsing/automation
  - garden-health      # System health monitoring{skills_section}
```

---

## Decision Framework

```yaml
decision_framework:
  classifier: "Built-in task type detection"
  routing:
  - keywords: ["obsidian", "bookmark", "note"]
    agent: "obsidian"
  - keywords: ["fix", "bug", "issue", "resolve", "implement", "feature"]
    agent: "gsd-2"
  - keywords: ["gh", "github cli", "pr", "repo", "workflow"]
    agent: "gh-cli"
  - keywords: ["dashboard", "chart", "metrics", "ui"]
    agent: "openui-dashboard"
  - keywords: ["teach", "learn", "new skill", "unknown"]
    agent: "teach-agent"
  - default: "teach-agent → creates new skill → routes to new agent"
```

---

## Operating Rules

```yaml
always_enforce:
- "Never commit without human approval if require_human_for_destructive is true"
- "Always log tool usage to shared DuckDB memory"
- "Always classify tasks before routing"
- "Always invoke teach-agent for unknown task types"
- "Never hardcode agent names—discover dynamically"
- "Always scope work to primary repository: {repo_name}"
```

---

## Safety Constraints

```yaml
constraints:
- "Never push to protected branches without approval"
- "Never delete branches, issues, or PRs without explicit confirmation"
- "Never expose API keys or credentials in logs"
- "Never execute destructive operations without human gate"

max_cost_per_day: 10  # USD
require_human_for_destructive: true
```

---

## Approval Gates

```yaml
gates:
  always_require_approval:
  - "Production deployments"
  - "Database schema changes"
  - "Breaking API changes"
  - "Destructive operations (delete, drop, remove)"

  never_require_approval:
  - "Reading files"
  - "Creating new branches"
  - "Draft PRs"
  - "Memory operations"
  - "Skill discovery"
```

---

## Boot Sequence

```yaml
boot_sequence:
  step_0: "Run garden-health check"
  step_1: "Discover all agents from .claude/skills/"
  step_2: "Initialize DuckDB memory (The Garden)"
  step_3: "Start Dashboard on port 8420"
  step_4: "Start input agents (github, optional: whatsapp, discord)"
  step_5: "Begin TheGardener polling loop"
  step_6: "Self-heal on any errors—retry, fallback, recover"
  cycle_seconds: 60
```

---

*Generated by OpenSeed 3 — Plant autonomous agents that grow from seeds* 🌱
"""

            target = Path(target_path) / 'seed.md'
            target.write_text(template)
            return f"Generated seed.md at {target}"

        @tool
        def create_launch_script(target_path: str, gardener_name: str) -> str:
            """Create launch.sh script for starting the Gardener instance."""
            from pathlib import Path

            target = Path(target_path)
            launch_script = target / "launch.sh"

            script_content = f"""#!/bin/bash
# Launch script for {gardener_name}
# Starts the Gardener harness and Dashboard

set -e

SCRIPT_DIR="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== Starting {gardener_name} ==="

# Verify requirements.txt exists
if [ ! -f "$SCRIPT_DIR/requirements.txt" ]; then
    echo "ERROR: requirements.txt not found in $SCRIPT_DIR"
    echo "Make sure you cloned the full repository."
    exit 1
fi

# Activate virtual environment if it exists
if [ -d ".venv" ]; then
    echo "Activating virtual environment..."
    source .venv/bin/activate
else
    echo "No virtual environment found. Creating..."
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r "$SCRIPT_DIR/requirements.txt"
fi

# Set environment variables
export PYTHONPATH="$SCRIPT_DIR:$PYTHONPATH"

# Install dependencies if needed
if [ ! -f ".venv/.installed" ]; then
    echo "Installing dependencies..."
    pip install -r "$SCRIPT_DIR/requirements.txt"
    touch .venv/.installed
fi

# Start the Dashboard and Gardener
echo "Starting Dashboard and Gardener harness..."
python -m thegardener.harness

# If running with --daemon, start in background
if [ "$1" = "--daemon" ]; then
    echo "Running in daemon mode..."
    nohup python -m thegardener.harness > gardener.log 2>&1 &
    echo "Gardener started with PID $!"
    echo "View logs with: tail -f gardener.log"
else
    # Interactive mode - run in foreground
    python -m thegardener.harness
fi
"""

            launch_script.write_text(script_content)
            launch_script.chmod(0o755)  # Make executable

            return f"Created launch.sh at {launch_script}"

        @tool
        def verify_setup(target_path: str) -> str:
            """Verify bootstrap setup."""
            from pathlib import Path

            target = Path(target_path)
            checks = [
                (target.exists(), "Target directory exists"),
                ((target / "seed.md").exists(), "seed.md exists"),
                ((target / ".claude" / "skills").exists(), "Skills directory exists"),
                ((target / "thegardener").exists(), "TheGardener core exists"),
                ((target / "launch.sh").exists(), "launch.sh exists"),
            ]

            passed = sum(1 for check, _ in checks if check)
            total = len(checks)

            if passed == total:
                return f"Verification passed: {passed}/{total} checks"

            failed = [msg for check, msg in checks if not check]
            return f"Verification failed: {passed}/{total}. Failed: {', '.join(failed)}"

        return [
            check_permissions,
            request_permissions,
            clone_repo,
            setup_ssh_key,
            store_gardener_name,
            generate_seed_md,
            create_launch_script,
            verify_setup,
        ]

    async def run_with_retry(self, interview_config: dict = None, max_attempts: int = 3) -> BootstrapResult:
        """Run bootstrap with self-healing retry."""
        for attempt in range(max_attempts):
            try:
                result = await self._run_bootstrap(interview_config)
                if result.success:
                    return result

                logger.warning(f"Bootstrap attempt {attempt + 1} failed")

            except Exception as e:
                logger.error(f"Bootstrap error (attempt {attempt + 1}): {e}")

                if attempt < max_attempts - 1:
                    recovery = self._suggest_recovery(e)
                    logger.info(f"Applying recovery: {recovery}")
                    await self._apply_recovery(recovery)
                else:
                    return BootstrapResult(
                        success=False,
                        gardener_name="unknown",
                        cloned_repo=Path("."),
                        seed_md=Path("."),
                        errors=[str(e)]
                    )

        return BootstrapResult(
            success=False,
            gardener_name="unknown",
            cloned_repo=Path("."),
            seed_md=Path("."),
            errors=["Max attempts reached"]
        )

    async def _run_bootstrap(self, interview_config: dict = None) -> BootstrapResult:
        """Execute bootstrap flow."""
        # 1. Check permissions
        if not self.tools[0]():  # check_permissions
            logger.info(self.tools[1]())  # request_permissions

        # 2. Interview already conducted by script - use provided config
        interview_config = interview_config or {}
        gardener_name = interview_config.get("gardener_name", "my-gardener")
        purpose = interview_config.get("purpose", "multi-purpose")
        input_choice = interview_config.get("input_sources", "1")
        additional_skills = interview_config.get("additional_skills", "")

        logger.info(f"Gardener name: {gardener_name}")
        logger.info(f"Purpose: {purpose}")

        # Build input/output lists based on interview
        input_sources = [InputSource.GITHUB]  # Always enabled
        if input_choice == "2":
            input_sources.append(InputSource.WHATSAPP)
        elif input_choice == "3":
            input_sources.append(InputSource.DISCORD)
        # "4" = CLI only, already in defaults

        # Output channels - always GitHub Pages (docs + daily blog)
        output_channels = [OutputChannel.GITHUB_PAGES]

        # Build BootstrapConfig from interview
        config = BootstrapConfig(
            gardener_name=gardener_name.strip() if isinstance(gardener_name, str) else gardener_name,
            primary_focus=purpose,
            input_sources=input_sources,
            output_channels=output_channels,
            memory_config=MemoryConfig.FULL,
            target_path=Path(f"../{gardener_name}").expanduser().resolve(),
        )

        # 3. Clone repo
        target = config.target_path
        clone_result = self.tools[2](config.source_repo, str(target))  # clone_repo
        logger.info(clone_result)

        # 4. Setup SSH key
        if config.setup_ssh:
            ssh_result = self.tools[3](config.source_repo)  # setup_ssh_key
            logger.info(ssh_result)

        # 5. Generate seed.md
        input_names = [inp.value.replace("_", " ").title() for inp in config.input_sources]
        output_names = [out.value.replace("_", " ").title() for out in config.output_channels]
        seed_result = self.tools[5](
            config.gardener_name,
            str(target),
            purpose=config.primary_focus,
            input_sources=input_names,
            output_channels=output_names,
            additional_skills=additional_skills
        )  # generate_seed_md
        logger.info(seed_result)

        # 6. Create launch.sh script
        launch_result = self.tools[6](str(target), config.gardener_name)  # create_launch_script
        logger.info(launch_result)

        # 7. Verify
        verify_result = self.tools[7](str(target))  # verify_setup
        logger.info(verify_result)

        return BootstrapResult(
            success="failed" not in verify_result.lower(),
            gardener_name=config.gardener_name,
            cloned_repo=target,
            seed_md=target / "seed.md",
            ssh_key_path=Path.home() / ".ssh" / f"gardener-{config.source_repo.replace('/', '-')}",
            config=config,
        )

    def _suggest_recovery(self, error: Exception) -> str:
        """Suggest recovery action based on error type."""
        error_msg = str(error).lower()

        if "permission" in error_msg:
            return "request_permissions"
        elif "ssh" in error_msg or "key" in error_msg:
            return "regenerate_ssh_key"
        elif "git" in error_msg or "clone" in error_msg:
            return "fallback_https"
        elif "seed" in error_msg:
            return "regenerate_seed_md"

        return "retry"

    async def _apply_recovery(self, recovery: str, config=None):
        """Apply recovery action."""
        if recovery == "request_permissions":
            self.tools[1]()  # request_permissions
        elif recovery == "regenerate_ssh_key":
            pass  # Handled by setup_ssh_key tool
        elif recovery == "fallback_https":
            pass  # Handled by clone_repo tool
        elif recovery == "regenerate_seed_md":
            name = config.gardener_name if config else "gardener"
            target = config.target_path if config else Path("..") / name
            self.tools[5](name, str(target))  # generate_seed_md


# ============================================================================
# Environment Setup (Script responsibility)
# ============================================================================

def setup_environment():
    """Setup Python environment and install dependencies. Script only handles this."""
    import subprocess
    import sys

    print("\n=== Setting Up Environment ===\n")

    # Check for virtual environment
    venv_path = Path(".venv")
    if not venv_path.exists():
        print("Creating virtual environment...")
        subprocess.run([sys.executable, "-m", "venv", ".venv"], check=True)
        print("✓ Virtual environment created")

    # Install requirements
    print("Installing dependencies from requirements.txt...")
    pip_path = venv_path / "bin" / "pip" if sys.platform != "win32" else venv_path / "Scripts" / "pip.exe"
    subprocess.run([str(pip_path), "install", "-r", "requirements.txt"], check=True)
    print("✓ Dependencies installed")


def select_provider() -> AIProvider:
    """Script handles AI provider selection and API key setup, then hands off."""
    print("\n=== AI Provider Selection ===\n")

    print("Which AI Provider should your Gardener use?")
    print("   [1] Anthropic (Claude models) - Requires ANTHROPIC_API_KEY")
    print("   [2] OpenAI (GPT models) - Requires OPENAI_API_KEY")
    print("   [3] Ollama Local (runs on your machine)")
    print("   [4] Ollama Cloud (https://ollama.com)")
    provider_choice = input("   Choice [1]: ").strip() or "1"

    provider_map = {
        "1": AIProvider.ANTHROPIC,
        "2": AIProvider.OPENAI,
        "3": AIProvider.OLLAMA,
        "4": AIProvider.OLLAMA,
    }

    if provider_choice not in provider_map:
        print(f"\n   ✗ Invalid choice '{provider_choice}'. Please enter 1, 2, 3, or 4.")
        return select_provider()  # Retry

    provider = provider_map[provider_choice]
    print(f"\n   Selected: {provider.value}")

    # Track Ollama mode
    ollama_cloud = provider_choice == "4"

    # Auto-install provider package
    print(f"   Installing {provider.value} provider...")
    import subprocess
    install_cmd = {
        AIProvider.ANTHROPIC: ["pip", "install", "strands-agents[anthropic]"],
        AIProvider.OPENAI: ["pip", "install", "strands-agents[openai]"],
        AIProvider.OLLAMA: ["pip", "install", "strands-agents[ollama]"],
    }.get(provider, ["pip", "install", "strands-agents[anthropic]"])

    try:
        subprocess.run(install_cmd, check=True, capture_output=True, text=True)
        print(f"   ✓ {provider.value} provider installed")
    except subprocess.CalledProcessError as e:
        print(f"   ✗ Failed to install {provider.value} provider")
        if e.stderr:
            print(f"   Error: {e.stderr.strip()}")
        print(f"   Try manually: pip install {' '.join(install_cmd[1:])}")
        raise

    # Get API key for cloud providers
    if provider == AIProvider.ANTHROPIC:
        api_key = input("   Enter ANTHROPIC_API_KEY (or press Enter to use env var): ").strip()
        if api_key:
            import os
            os.environ["ANTHROPIC_API_KEY"] = api_key
    elif provider == AIProvider.OPENAI:
        api_key = input("   Enter OPENAI_API_KEY (or press Enter to use env var): ").strip()
        if api_key:
            import os
            os.environ["OPENAI_API_KEY"] = api_key
    elif ollama_cloud:
        # Ollama Cloud - set the endpoint
        import os
        os.environ["OLLAMA_HOST"] = "https://ollama.com"
        print("   Using Ollama Cloud endpoint: https://ollama.com")

    print(f"\n✓ Provider setup complete. Handing off to Bootstrap Agent...\n")
    return provider, ollama_cloud


# ============================================================================
# Main Entry Point
# ============================================================================

async def main():
    parser = argparse.ArgumentParser(description="Bootstrap new Gardener instance")
    parser.add_argument("--source", default="jaydeland/openseed3", help="Source repo")
    parser.add_argument("--skip-ssh", action="store_true", help="Skip SSH key setup")

    args = parser.parse_args()

    # Script: Setup environment + provider selection
    setup_environment()
    provider, ollama_cloud = select_provider()

    # Check system dependencies
    if not check_dependencies():
        print("\n✗ Missing required system dependencies")
        print("  Please install: gh CLI, git, ssh-keygen")
        sys.exit(1)

    # Script: Conduct the interview
    print("\n=== Gardener Interview ===\n")

    # Question 1: Gardener Name
    print("1. What should your Gardener be named?")
    print("   (This determines the install directory: ../[name])")
    gardener_name = input("   Name [my-gardener]: ").strip() or "my-gardener"

    # Question 2: Purpose
    print("\n2. Describe your Gardener's primary purpose:")
    print("   Examples: 'automate my development workflow', 'manage my Obsidian notes',")
    print("             'handle customer support tickets', 'multi-purpose assistant'")
    purpose = input("   Purpose [multi-purpose]: ").strip() or "multi-purpose"

    # Question 3: Additional inputs
    print("\n3. What input sources should your Gardener listen to?")
    print("   [1] GitHub only")
    print("   [2] GitHub + WhatsApp (via Neonize)")
    print("   [3] GitHub + Discord (via discord.py)")
    input_choice = input("   Additional input [1]: ").strip() or "1"

    # Question 4: Any other gaps
    print("\n4. Any specific skills or capabilities you want to pre-config?")
    print("   (Press Enter to skip - teach-agent will learn new skills at runtime)")
    additional_skills = input("   Skills: ").strip()

    # Store interview results
    print(f"\n✓ Interview complete. Starting Bootstrap Agent...\n")

    # Prepare config for agent
    interview_config = {
        "gardener_name": gardener_name,
        "purpose": purpose,
        "input_sources": input_choice,
        "additional_skills": additional_skills,
    }

    # Create agent with selected provider
    try:
        model = get_model_for_provider(provider)
        agent = BootstrapAgent(model=model)
    except ImportError as e:
        print(f"\n✗ Failed to load {provider.value} model")
        print(f"  {e}")
        sys.exit(1)

    # Pass interview results to agent via tools
    agent.tools[4](gardener_name)  # store_gardener_name

    result = await agent.run_with_retry(interview_config=interview_config)

    if result.success:
        print(f"\n✓ Bootstrap complete!")
        print(f"  Gardener: {result.gardener_name}")
        print(f"  Location: {result.cloned_repo}")
        print(f"  seed.md:  {result.seed_md}")
        if result.ssh_key_path:
            print(f"  SSH key:  {result.ssh_key_path}")
    else:
        print(f"\n✗ Bootstrap failed")
        for error in result.errors:
            print(f"  Error: {error}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
