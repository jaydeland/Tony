#!/usr/bin/env python3
"""
Bootstrap wrapper script for starting new Gardener instances.

Architecture:
- Script: Sets up Python env, installs AI provider package, gets API key
- Agent: Interviews user for Gardener name, clones repo, setups SSH, generates seed.md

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

Your role:
1. Interview the user for their Gardener name
2. Clone the openseed3 repository to ../[name]
3. Set up SSH deploy keys for GitHub access
4. Generate a customized seed.md with Gardener identity
5. Create launch.sh script for starting the Gardener
6. Self-heal on errors (retry, fallback, recover)

You are SELF-HEALING - if something fails, you automatically retry with recovery actions.

Common recovery actions:
- Permission denied → Re-request permissions
- SSH key exists → Reuse or regenerate with new name
- Git clone fails → Fallback to HTTPS
- seed.md invalid → Regenerate from defaults

Be decisive. Ask clear questions. Make the setup process smooth."""


class BootstrapAgent:
    """Self-healing bootstrap agent for new Gardener instances."""

    def __init__(self, model=None):
        self.model = model or AnthropicModel()
        self.tools = self._create_tools()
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
        def interview_user() -> dict:
            """Get Gardener name from user. Script already handled provider setup."""
            print("\n=== Gardener Setup ===\n")

            # Script already handled provider selection and API key setup
            # Agent only needs to get the Gardener name

            print("What should your Gardener be named?")
            print("   (This determines the install directory: ../[name])")
            name = input("   Name [my-gardener]: ").strip() or "my-gardener"

            # All other config uses sensible defaults:
            # - primary_focus: multi-purpose (all skills available)
            # - input_sources: cli (can be extended later via seed.md)
            # - output_channels: console (can be extended later)
            # - memory_config: full (DuckDB persistent with history + metrics)
            # - target_path: ../{name} (sibling directory)

            return {
                "gardener_name": name,
                "primary_focus": "multi-purpose",
                "input_sources": ["cli"],
                "output_channels": ["console"],
                "memory_config": "full",
                "target_path": f"../{name}",
            }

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

# Activate virtual environment if it exists
if [ -d ".venv" ]; then
    echo "Activating virtual environment..."
    source .venv/bin/activate
else
    echo "No virtual environment found. Creating..."
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
fi

# Set environment variables
export PYTHONPATH="$SCRIPT_DIR:$PYTHONPATH"

# Install dependencies if needed
if [ ! -f ".venv/.installed" ]; then
    echo "Installing dependencies..."
    pip install -r requirements.txt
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
        def generate_seed_md(gardener_name: str, target_path: str) -> str:
            """Generate seed.md with Gardener identity."""
            from pathlib import Path

            template = f"""# {gardener_name} - Autonomous Gardener Instance

## Identity

You are {gardener_name}, an autonomous Gardener instance built on the Strands Agents SDK.

## Purpose

Process inputs, classify tasks, and delegate to specialized agents. When encountering unknown tasks, invoke teach-agent to learn and create new skills.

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

1. Discover skills from .claude/skills/
2. Initialize DuckDB memory (the Garden)
3. Start Dashboard for human observability
4. Run TheGardener polling loop
5. Self-heal on errors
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

# Activate virtual environment if it exists
if [ -d ".venv" ]; then
    echo "Activating virtual environment..."
    source .venv/bin/activate
else
    echo "No virtual environment found. Creating..."
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
fi

# Set environment variables
export PYTHONPATH="$SCRIPT_DIR:$PYTHONPATH"

# Install dependencies if needed
if [ ! -f ".venv/.installed" ]; then
    echo "Installing dependencies..."
    pip install -r requirements.txt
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
            interview_user,
            generate_seed_md,
            create_launch_script,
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
        if not self.tools[0]():  # check_permissions
            logger.info(self.tools[1]())  # request_permissions

        # 2. Interview user - agent handles full interview
        interview_config = self.tools[4]()  # interview_user
        logger.info(f"Interview config: {interview_config}")

        # Build BootstrapConfig from interview
        config = BootstrapConfig(
            gardener_name=interview_config.get("gardener_name", "my-gardener"),
            primary_focus=interview_config.get("primary_focus", "multi-purpose"),
            input_sources=[InputSource(s) for s in interview_config.get("input_sources", ["cli"])],
            output_channels=[OutputChannel(c) for c in interview_config.get("output_channels", ["console"])],
            memory_config=MemoryConfig.FULL,  # Always full persistent memory
            target_path=Path(interview_config.get("target_path", "./my-gardener")).expanduser().resolve(),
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
        seed_result = self.tools[5](config.gardener_name, str(target))  # generate_seed_md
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
    print("   [3] Ollama (local or cloud) - Runs locally or connect to Ollama Cloud")
    provider_choice = input("   Choice [1]: ").strip() or "1"

    provider_map = {
        "1": AIProvider.ANTHROPIC,
        "2": AIProvider.OPENAI,
        "3": AIProvider.OLLAMA,
    }

    if provider_choice not in provider_map:
        print(f"\n   ✗ Invalid choice '{provider_choice}'. Please enter 1, 2, or 3.")
        return select_provider()  # Retry

    provider = provider_map[provider_choice]
    print(f"\n   Selected: {provider.value}")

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
    elif provider == AIProvider.OLLAMA:
        print("   [1] Local server (http://localhost:11434)")
        print("   [2] Ollama Cloud endpoint")
        host_choice = input("   Choice [1]: ").strip() or "1"
        if host_choice == "2":
            cloud_url = input("   Enter Ollama Cloud URL [https://ollama.com]: ").strip()
            if cloud_url:
                import os
                os.environ["OLLAMA_HOST"] = cloud_url

    print(f"\n✓ Provider setup complete. Handing off to Bootstrap Agent...\n")
    return provider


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
    provider = select_provider()

    # Check system dependencies
    if not check_dependencies():
        print("\n✗ Missing required system dependencies")
        print("  Please install: gh CLI, git, ssh-keygen")
        sys.exit(1)

    # Agent: Handles user interview + all bootstrap operations
    print("=== Bootstrap Agent Starting ===\n")

    # Create agent with selected provider
    try:
        model = get_model_for_provider(provider)
        agent = BootstrapAgent(model=model)
    except ImportError as e:
        print(f"\n✗ Failed to load {provider.value} model")
        print(f"  {e}")
        sys.exit(1)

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
