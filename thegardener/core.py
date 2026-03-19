"""
TheGardener - Autonomous Multi-Agent Orchestrator

An autonomous agent that:
- Polls inputs from GitHub and WhatsApp
- Classifies tasks and routes to appropriate agents
- Can create new agents via teach-agent
- Uses existing skills as agents
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional

from strands import Agent
from strands.models.anthropic import AnthropicModel

logger = logging.getLogger("thegardener")

# ============================================================================
# Signal Types & Data Structures
# ============================================================================

class SignalSource(Enum):
    GITHUB = "github"
    WHATSAPP = "whatsapp"
    CLI = "cli"

class SignalType(Enum):
    ISSUE = "issue"
    PR = "pr"
    MESSAGE = "message"
    COMMAND = "command"

@dataclass
class Signal:
    id: str
    source: SignalSource
    type: SignalType
    content: str
    metadata: dict = field(default_factory=dict)
    status: str = "new"
    created_at: datetime = field(default_factory=datetime.now)

@dataclass
class ActionResult:
    success: bool
    output: str
    agent_used: str
    skill_created: Optional[str] = None

# ============================================================================
# Task Classifier
# ============================================================================

class TaskClassifier:
    """Classifies incoming signals to determine action routing."""

    KNOWN_TASKS = {
        "obsidian": ["obsidian", "bookmark", "note", "vault"],
        "github-fix": ["fix", "bug", "issue", "resolve", "patch"],
        "roadmap": ["roadmap", "plan", "feature", "milestone", "slice"],
        "web-extract": ["extract", "article", "content", "scrape", "fetch"],
        "github-ops": ["pr", "repo", "release", "workflow", "action"],
        "dashboard": ["dashboard", "visualize", "chart", "metrics"],
        "code-review": ["review", "analyze", "assess"],
    }

    def classify(self, signal: Signal) -> str:
        """Returns skill name for routing."""
        content_lower = signal.content.lower()

        for task_type, keywords in self.KNOWN_TASKS.items():
            if any(kw in content_lower for kw in keywords):
                return task_type

        return "unknown"

# ============================================================================
# Skill Loader
# ============================================================================

class SkillLoader:
    """Loads skills as Strands agents."""

    SKILL_DIR = Path(".claude/skills")

    def __init__(self):
        self._agent_cache: dict[str, Agent] = {}

    def skill_exists(self, skill_name: str) -> bool:
        """Check if skill directory exists."""
        skill_path = self.SKILL_DIR / skill_name / "skill.md"
        return skill_path.exists()

    def load_skill_as_agent(self, skill_name: str, model=None) -> Optional[Agent]:
        """Load a skill as a Strands agent."""
        if skill_name in self._agent_cache:
            return self._agent_cache[skill_name]

        skill_path = self.SKILL_DIR / skill_name / "skill.md"
        if not skill_path.exists():
            logger.warning(f"Skill not found: {skill_path}")
            return None

        skill_content = skill_path.read_text()

        # Extract purpose from skill markdown
        system_prompt = self._extract_purpose(skill_content)

        agent = Agent(
            model=model or AnthropicModel(),
            system_prompt=system_prompt,
            name=f"gardener-{skill_name}",
        )

        self._agent_cache[skill_name] = agent
        return agent

    def _extract_purpose(self, skill_content: str) -> str:
        """Extract the purpose/synopsis from skill markdown."""
        lines = skill_content.split("\n")
        purpose_lines = []
        capturing = False

        for line in lines:
            if line.startswith("## Purpose") or line.startswith("## Synopsis"):
                capturing = True
                continue
            if capturing:
                if line.startswith("#") or line.startswith("---"):
                    break
                if line.strip():
                    purpose_lines.append(line.strip())

        return " ".join(purpose_lines) if purpose_lines else "A specialized agent."

    def list_available_skills(self) -> list[str]:
        """List all available skills."""
        if not self.SKILL_DIR.exists():
            return []
        return [d.name for d in self.SKILL_DIR.iterdir() if d.is_dir()]

# ============================================================================
# TheGardener - Main Orchestrator
# ============================================================================

class TheGardener:
    """
    Autonomous orchestrator that:
    - Polls inputs from multiple sources
    - Classifies tasks
    - Routes to appropriate agents
    - Can create new agents via teach-agent
    """

    def __init__(
        self,
        model=None,
        input_sources: list = None,
        cycle_interval: int = 60,
    ):
        self.model = model or AnthropicModel()
        self.classifier = TaskClassifier()
        self.skill_loader = SkillLoader()
        self.input_sources = input_sources or []
        self.cycle_interval = cycle_interval
        self._running = False

        # Gardener system prompt - the core identity
        self.system_prompt = """You are TheGardener, an autonomous orchestrator that processes inputs from GitHub and WhatsApp.

Your role:
- Analyze incoming signals (issues, messages, commands)
- Decide what action to take
- Delegate to appropriate agents
- Create new agents when needed via teach-agent

You NEVER write code directly. You always delegate to specialized agents.

Decision framework:
- "Add to obsidian" → obsidian agent
- "Fix issue" → github-fix agent
- "Plan roadmap" → roadmap agent
- "Extract article" → web-extract agent
- Unknown task → teach-agent → new skill → new agent

Be decisive. Make clear routing decisions. When in doubt, delegate to teach-agent to learn."""

        self.agent = Agent(
            model=self.model,
            system_prompt=self.system_prompt,
            tools=self._create_tools(),
            name="TheGardener",
        )

    def _create_tools(self):
        """Create Gardener's tools for delegation and management."""
        from strands import tool

        @tool
        def delegate_to_agent(skill_name: str, task: str) -> str:
            """Delegate a task to a specialized agent.

            Args:
                skill_name: Name of the skill/agent to delegate to
                task: The task to perform
            """
            agent = self.skill_loader.load_skill_as_agent(skill_name, self.model)
            if not agent:
                return f"Agent '{skill_name}' not found. Available: {self.skill_loader.list_available_skills()}"

            result = agent(task)
            return str(result)

        @tool
        def create_new_agent(task_description: str) -> str:
            """Create a new agent by invoking teach-agent.

            When faced with an unknown task type, use this to teach yourself
            and create a new skill/agent.

            Args:
                task_description: Description of what the new agent should do
            """
            # Load teach-agent
            teach_agent = self.skill_loader.load_skill_as_agent("teach-agent", self.model)
            if not teach_agent:
                return "Error: teach-agent not found"

            # Invoke teach-agent with the task
            result = teach_agent(
                f"Teach yourself how to: {task_description}. "
                "Create a new skill in .claude/skills/[skill-name]/skill.md"
            )
            return f"New skill created. Result: {result}"

        @tool
        def check_available_agents() -> str:
            """List all available agents/skills."""
            skills = self.skill_loader.list_available_skills()
            return f"Available agents: {', '.join(skills)}"

        @tool
        def classify_input(content: str) -> str:
            """Classify an input to determine routing.

            Args:
                content: The content to classify
            """
            signal = Signal(
                id="temp",
                source=SignalSource.CLI,
                type=SignalType.COMMAND,
                content=content,
            )
            return self.classifier.classify(signal)

        return [
            delegate_to_agent,
            create_new_agent,
            check_available_agents,
            classify_input,
        ]

    async def process_signal(self, signal: Signal) -> ActionResult:
        """Process a single signal."""
        logger.info(f"Processing signal: {signal.id} from {signal.source.value}")

        # Classify the task
        task_type = self.classifier.classify(signal)

        if task_type == "unknown":
            # Use teach-agent to learn and create new skill
            logger.info("Unknown task - invoking teach-agent")
            result = self.agent(f"Teach yourself how to: {signal.content}. Create necessary skills.")
            return ActionResult(
                success=True,
                output=str(result),
                agent_used="teach-agent",
                skill_created=signal.content.split()[0:3]
            )

        # Delegate to appropriate agent
        agent = self.skill_loader.load_skill_as_agent(task_type, self.model)
        if not agent:
            return ActionResult(
                success=False,
                output=f"Agent for '{task_type}' not found",
                agent_used=task_type,
            )

        result = agent(signal.content)
        return ActionResult(
            success=True,
            output=str(result),
            agent_used=task_type,
        )

    async def run_cycle(self):
        """Run one cycle of the Gardener loop."""
        # Poll all input sources
        for source in self.input_sources:
            signals = await source.poll()
            for signal in signals:
                await self.process_signal(signal)

    async def run(self):
        """Run the Gardener event loop."""
        logger.info(f"Starting TheGardener with {len(self.input_sources)} input sources")
        self._running = True

        while self._running:
            try:
                await self.run_cycle()
            except Exception as e:
                logger.error(f"Error in Gardener cycle: {e}")

            await asyncio.sleep(self.cycle_interval)

    def stop(self):
        """Stop the Gardener loop."""
        self._running = False
