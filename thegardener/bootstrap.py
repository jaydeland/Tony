#!/usr/bin/env python3
"""
Bootstrap wrapper script for starting new Gardener instances.

This script:
1. Requests AI provider permissions
2. Starts a bootstrap agent
3. Interviews the user to configure their Gardener instance
4. Clones the openseed3 repo to a new location
5. Sets up SSH deploy keys
6. Generates a customized seed.md

Usage:
    python bootstrap.py              # Interactive mode
    python bootstrap.py --config FILE  # Config file mode
    python bootstrap.py --name NAME    # Quick setup with name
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
from strands.models.anthropic import AnthropicModel
from strands.models.openai import OpenAIModel
from strands.models.ollama import OllamaModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("bootstrap")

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
    SLACK = "slack"
    EMAIL = "email"
    OBSIDIAN = "obsidian"
    CONSOLE = "console"
    WEBHOOK = "webhook"

class MemoryConfig(Enum):
    EPHEMERAL = "ephemeral"
    LIGHTWEIGHT = "lightweight"
    FULL = "full"
    CUSTOM = "custom"

class AIProvider(Enum):
    """Supported AI providers for model configuration."""
    ANTHROPIC = "anthropic"  # Claude models via Anthropic API
    OPENAI = "openai"        # GPT models via OpenAI API
    OLLAMA = "ollama"        # Local models via Ollama

@dataclass
class BootstrapConfig:
    """Configuration for bootstrapping a new Gardener instance."""
    gardener_name: str = "my-gardener"
    primary_focus: str = "multi-purpose"
    input_sources: List[InputSource] = field(default_factory=lambda: [InputSource.CLI])
    output_channels: List[OutputChannel] = field(default_factory=lambda: [OutputChannel.CONSOLE])
    skills: List[str] = field(default_factory=lambda: ["gsd-2", "gh-cli", "teach-agent"])
    memory_config: MemoryConfig = MemoryConfig.LIGHTWEIGHT
    ai_provider: AIProvider = AIProvider.ANTHROPIC
    target_path: Optional[Path] = None
    source_repo: str = "jasondeland/openseed3"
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

Your role:
1. Request AI provider permissions if needed
2. Interview the user to understand their Gardener needs
3. Clone the openseed3 repository to a new location
4. Set up SSH deploy keys for GitHub access
5. Generate a customized seed.md based on user responses
6. Self-heal on errors (retry, fallback, recover)

You are SELF-HEALING - if something fails, you automatically retry with recovery actions.

Common recovery actions:
- Permission denied → Re-request permissions
- SSH key exists → Reuse or regenerate with new name
- Git clone fails → Fallback to HTTPS
- seed.md invalid → Regenerate from interview cache
- Skill not found → Invoke teach-agent to create skill

Be decisive. Ask clear questions. Make the setup process smooth."""


def get_model_for_provider(provider: AIProvider, **kwargs) -> Any:
    """Get the appropriate model instance for the selected provider."""
    if provider == AIProvider.OPENAI:
        return OpenAIModel(**kwargs)
    elif provider == AIProvider.OLLAMA:
        return OllamaModel(**kwargs)
    return AnthropicModel(**kwargs)


class BootstrapAgent:
    """Self-healing bootstrap agent for new Gardener instances."""

    def __init__(self, model=None):
        self.model = model or AnthropicModel()
        self.agent = Agent(
            model=self.model,
            system_prompt=BOOTSTRAP_PROMPT,
            tools=self._create_tools(),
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
        def interview_user() -> str:
            """Interview user for Gardener configuration."""
            # This tool returns a prompt for the user to fill
            return """
Please answer these questions to configure your Gardener:

1. AI Provider (select one):
   - [ ] Anthropic (Claude models - default)
   - [ ] OpenAI (GPT models)
   - [ ] Ollama (local models)
   Note: API keys required for Anthropic/OpenAI

2. Gardener Name: [_____________]
   Suggestions: my-gardener, team-gardener, sdlc-gardener

3. Primary Focus:
   - [ ] Software Development (gsd-2, gh-cli)
   - [ ] Knowledge Management (obsidian)
   - [ ] Content Extraction (web scraping)
   - [ ] Dashboard/Analytics (openui-dashboard)
   - [ ] Multi-purpose (all skills)

4. Input Sources (select all):
   - [ ] GitHub
   - [ ] WhatsApp
   - [ ] Discord
   - [ ] CLI only
   - [ ] RSS feeds
   - [ ] Webhooks

5. Output Channels (select all):
   - [ ] GitHub Pages
   - [ ] Slack
   - [ ] Email
   - [ ] Obsidian
   - [ ] Console

6. Skills to Include:
   gsd-2, gh-cli, obsidian, teach-agent, openui-dashboard, debug, commit
   Selected: [_____________]

7. Memory Config:
   - [ ] Ephemeral (session-only)
   - [ ] Lightweight (DuckDB local)
   - [ ] Full (DuckDB + history + metrics)
"""

        @tool
        def generate_seed_md(config: dict) -> str:
            """Generate seed.md from user configuration."""
            from pathlib import Path

            template = f"""# {config.get('gardener_name', 'my-gardener')} - Autonomous Gardener Instance

## Identity

You are {config.get('gardener_name', 'my-gardener')}, a {config.get('primary_focus', 'multi-purpose')} Gardener instance.

## Purpose

{config.get('purpose', 'Autonomous multi-agent orchestrator for processing GitHub and WhatsApp inputs.')}

## Configuration

### Input Sources
{', '.join(config.get('input_sources', ['cli']))}

### Output Channels
{', '.join(config.get('output_channels', ['console']))}

### Enabled Skills
{', '.join(config.get('skills', ['gsd-2', 'gh-cli', 'teach-agent']))}

### Memory Settings
{config.get('memory_config', 'lightweight')}

## Decision Framework

| Input Keywords | Agent |
|---------------|-------|
| obsidian, bookmark, note | obsidian |
| fix, bug, issue, resolve | gsd-2 |
| roadmap, plan, feature | gsd-2 |
| pr, repo, workflow | gh-cli |
| dashboard, metrics | openui-dashboard |
| [unknown] | teach-agent |

## Boot Sequence

1. Load skills from .claude/skills/
2. Initialize memory (DuckDB)
3. Connect input sources
4. Start polling loop
5. Self-heal on errors
"""

            target = Path(config.get('target_path', '.')) / 'seed.md'
            target.write_text(template)
            return f"Generated seed.md at {target}"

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
            interview_user,
            generate_seed_md,
            verify_setup,
        ]

    async def run_with_retry(self, max_attempts: int = 3) -> BootstrapResult:
        """Run bootstrap with self-healing retry."""
        for attempt in range(max_attempts):
            try:
                result = await self._run_bootstrap()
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

    async def _run_bootstrap(self) -> BootstrapResult:
        """Execute bootstrap flow."""
        # 1. Check permissions
        if not self.agent.tools.check_permissions():
            logger.info(self.agent.tools.request_permissions())

        # 2. Interview user (if not skipped)
        interview_result = self.agent.tools.interview_user()
        logger.info(interview_result)

        # For now, use defaults
        config = BootstrapConfig()

        # 3. Clone repo
        target = config.target_path or Path.cwd() / config.gardener_name
        clone_result = self.agent.tools.clone_repo(config.source_repo, str(target))
        logger.info(clone_result)

        # 4. Setup SSH key
        if config.setup_ssh:
            ssh_result = self.agent.tools.setup_ssh_key(config.source_repo)
            logger.info(ssh_result)

        # 5. Generate seed.md
        seed_config = {
            "gardener_name": config.gardener_name,
            "primary_focus": config.primary_focus,
            "input_sources": [s.value for s in config.input_sources],
            "output_channels": [c.value for c in config.output_channels],
            "skills": config.skills,
            "memory_config": config.memory_config.value,
            "target_path": str(target),
        }
        seed_result = self.agent.tools.generate_seed_md(seed_config)
        logger.info(seed_result)

        # 6. Verify
        verify_result = self.agent.tools.verify_setup(str(target))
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

    async def _apply_recovery(self, recovery: str):
        """Apply recovery action."""
        if recovery == "request_permissions":
            self.agent.tools.request_permissions()
        elif recovery == "regenerate_ssh_key":
            pass  # Handled by setup_ssh_key tool
        elif recovery == "fallback_https":
            pass  # Handled by clone_repo tool
        elif recovery == "regenerate_seed_md":
            self.agent.tools.generate_seed_md({})


# ============================================================================
# Interactive Interview
# ============================================================================

async def run_interview() -> BootstrapConfig:
    """Run interactive user interview."""
    print("\n=== Gardener Bootstrap ===\n")

    # 1. AI Provider Selection
    print("1. Which AI Provider should your Gardener use?")
    print("   [1] Anthropic (Claude models) - Requires ANTHROPIC_API_KEY")
    print("   [2] OpenAI (GPT models) - Requires OPENAI_API_KEY")
    print("   [3] Ollama (local models) - No API key needed")
    provider_choice = input("   Choice [1]: ").strip() or "1"

    provider_map = {
        "1": AIProvider.ANTHROPIC,
        "2": AIProvider.OPENAI,
        "3": AIProvider.OLLAMA,
    }
    provider = provider_map.get(provider_choice, AIProvider.ANTHROPIC)

    # Validate API key for cloud providers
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

    # 2. Gardener Name
    print("\n2. What should your Gardener be named?")
    print("   Suggestions: my-gardener, team-gardener, sdlc-gardener, research-gardener")
    name = input("   Name [my-gardener]: ").strip() or "my-gardener"

    # 3. Primary Focus
    print("\n3. What is your Gardener's primary focus?")
    print("   [1] Software Development (gsd-2, gh-cli)")
    print("   [2] Knowledge Management (obsidian)")
    print("   [3] Content Extraction (web scraping)")
    print("   [4] Dashboard/Analytics (openui-dashboard)")
    print("   [5] Multi-purpose (all skills)")
    focus_choice = input("   Choice [5]: ").strip() or "5"

    focus_map = {
        "1": "software-development",
        "2": "knowledge-management",
        "3": "content-extraction",
        "4": "dashboard-analytics",
        "5": "multi-purpose",
    }
    focus = focus_map.get(focus_choice, "multi-purpose")

    # 3. Input Sources
    print("\n3. Which input sources should your Gardener poll?")
    print("   [1] GitHub")
    print("   [2] WhatsApp")
    print("   [3] Discord")
    print("   [4] CLI only")
    print("   [5] RSS feeds")
    print("   [6] Webhooks")
    inputs = input("   Select (comma-separated, e.g., 1,4): ").strip()

    input_map = {
        "1": InputSource.GITHUB,
        "2": InputSource.WHATSAPP,
        "3": InputSource.DISCORD,
        "4": InputSource.CLI,
        "5": InputSource.RSS,
        "6": InputSource.WEBHOOK,
    }
    input_sources = [input_map.get(i.strip(), InputSource.CLI) for i in inputs.split(",")] if inputs else [InputSource.CLI]

    # 4. Output Channels
    print("\n4. Where should your Gardener publish results?")
    print("   [1] GitHub Pages")
    print("   [2] Slack")
    print("   [3] Email")
    print("   [4] Obsidian")
    print("   [5] Console")
    outputs = input("   Select (comma-separated): ").strip()

    output_map = {
        "1": OutputChannel.GITHUB_PAGES,
        "2": OutputChannel.SLACK,
        "3": OutputChannel.EMAIL,
        "4": OutputChannel.OBSIDIAN,
        "5": OutputChannel.CONSOLE,
    }
    output_channels = [output_map.get(i.strip(), OutputChannel.CONSOLE) for i in outputs.split(",")] if outputs else [OutputChannel.CONSOLE]

    # 5. Skills
    print("\n5. Which skills should be pre-loaded?")
    print("   Available: gsd-2, gh-cli, obsidian, teach-agent, openui-dashboard, debug, commit")
    skills = input("   Skills [gsd-2,gh-cli,teach-agent]: ").strip() or "gsd-2,gh-cli,teach-agent"
    skills_list = [s.strip() for s in skills.split(",")]

    # 6. Memory Config
    print("\n6. How should your Gardener handle memory?")
    print("   [1] Ephemeral (session-only)")
    print("   [2] Lightweight (DuckDB local)")
    print("   [3] Full (DuckDB + history + metrics)")
    memory_choice = input("   Choice [2]: ").strip() or "2"

    memory_map = {
        "1": MemoryConfig.EPHEMERAL,
        "2": MemoryConfig.LIGHTWEIGHT,
        "3": MemoryConfig.FULL,
    }
    memory = memory_map.get(memory_choice, MemoryConfig.LIGHTWEIGHT)

    # 7. Target Path
    print("\n7. Where should your Gardener be installed?")
    target = input(f"   Path [./{name}]: ").strip() or f"./{name}"

    return BootstrapConfig(
        gardener_name=name,
        primary_focus=focus,
        input_sources=input_sources,
        output_channels=output_channels,
        skills=skills_list,
        memory_config=memory,
        ai_provider=provider,
        target_path=Path(target).expanduser().resolve(),
    )


# ============================================================================
# Main Entry Point
# ============================================================================

async def main():
    parser = argparse.ArgumentParser(description="Bootstrap new Gardener instance")
    parser.add_argument("--name", help="Gardener name")
    parser.add_argument("--config", help="Config file path (JSON)")
    parser.add_argument("--target", help="Target directory")
    parser.add_argument("--skip-ssh", action="store_true", help="Skip SSH key setup")
    parser.add_argument("--skip-interview", action="store_true", help="Skip user interview")
    parser.add_argument("--source", default="jasondeland/openseed3", help="Source repo")
    parser.add_argument("--provider", choices=["anthropic", "openai", "ollama"],
                        help="AI Provider (anthropic, openai, ollama)")

    args = parser.parse_args()

    # Load config
    if args.config:
        with open(args.config) as f:
            config_dict = json.load(f)
        config = BootstrapConfig(**config_dict)
    elif args.skip_interview or args.name:
        config = BootstrapConfig(
            gardener_name=args.name or "my-gardener",
            target_path=Path(args.target).expanduser().resolve() if args.target else None,
            setup_ssh=not args.skip_ssh,
            source_repo=args.source,
            ai_provider=AIProvider(args.provider) if args.provider else AIProvider.ANTHROPIC,
        )
    else:
        config = await run_interview()
        config.setup_ssh = not args.skip_ssh
        config.source_repo = args.source

    # Create bootstrap agent with selected provider
    model = get_model_for_provider(config.ai_provider)
    agent = BootstrapAgent(model=model)

    # Run bootstrap
    print(f"\n=== Bootstrapping {config.gardener_name} ===\n")
    result = await agent.run_with_retry()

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
