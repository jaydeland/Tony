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

from strands import Agent, hook
from strands.models.anthropic import AnthropicModel
from strands.types.events import AfterModelCallEvent, BeforeModelCallEvent
from strands.types.models import ModelRetryStrategy

from .agent import AgentWithMemory, AgentConfig
from .harness import SkillLoader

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

    def __init__(self, skill_loader=None):
        self.skill_loader = skill_loader
        self._routing_table: dict[str, list] = {}
        self._build_routing_table()

    def _build_routing_table(self) -> dict[str, list]:
        """Build keyword-to-agent mapping from skill frontmatter."""
        if not self.skill_loader:
            # Fallback to hardcoded defaults
            self._routing_table = {
                "obsidian": ["obsidian", "bookmark", "note", "vault"],
                "github-fix": ["fix", "bug", "issue", "resolve", "patch"],
                "roadmap": ["roadmap", "plan", "feature", "milestone", "slice"],
                "web-extract": ["extract", "article", "content", "scrape", "fetch"],
                "github-ops": ["pr", "repo", "release", "workflow", "action"],
                "dashboard": ["dashboard", "visualize", "chart", "metrics"],
                "code-review": ["review", "analyze", "assess"],
            }
            return

        routing = {}
        for skill_name in self.skill_loader.list_skills():
            frontmatter = self.skill_loader.get_frontmatter(skill_name)
            if frontmatter.get("tags"):
                for tag in frontmatter["tags"]:
                    routing[skill_name] = routing.get(skill_name, []) + [tag]
            # Also parse description for keywords
            desc = frontmatter.get("description", "")
            if desc:
                # Extract keywords from description (simple word extraction)
                words = desc.lower().split()
                routing[skill_name] = routing.get(skill_name, []) + words

        self._routing_table = routing

    def classify(self, signal: Signal) -> str:
        """Returns skill name for routing."""
        content_lower = signal.content.lower()

        for skill_name, keywords in self._routing_table.items():
            if any(kw in content_lower for kw in keywords):
                return skill_name

        return "unknown"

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
        self.skill_loader = SkillLoader()
        self.classifier = TaskClassifier(skill_loader=self.skill_loader)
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

        config = AgentConfig(
            agent_id="gardener",
            name="TheGardener",
            system_prompt=self.system_prompt,
            model=self.model,
            tools=self._create_tools(),
            retry_strategy=ModelRetryStrategy(
                max_attempts=6,
                initial_delay=4,
                max_delay=240,
            ),
        )
        self.agent = AgentWithMemory(config)
        self.agent.start_session({"type": "gardener_orchestrator"})
        self._task_completion_hooks = []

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
            skill = self.skill_loader.load_skill(skill_name)
            if not skill:
                return f"Agent '{skill_name}' not found. Available: {self.skill_loader.list_skills()}"

            purpose = self.skill_loader.extract_purpose(skill["content"])
            agent = Agent(
                model=self.model,
                system_prompt=purpose,
                name=f"gardener-{skill_name}",
            )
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
            teach_skill = self.skill_loader.load_skill("teach-agent")
            if not teach_skill:
                return "Error: teach-agent not found"

            teach_purpose = self.skill_loader.extract_purpose(teach_skill["content"])
            teach_agent = Agent(
                model=self.model,
                system_prompt=teach_purpose,
                name="gardener-teach-agent",
            )

            # Invoke teach-agent with the task
            result = teach_agent(
                f"Teach yourself how to: {task_description}. "
                "Create a new skill in .claude/skills/[skill-name]/skill.md"
            )
            return f"New skill created. Result: {result}"

        @tool
        def check_available_agents() -> str:
            """List all available agents/skills."""
            skills = self.skill_loader.list_skills()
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
            action_result = ActionResult(
                success=True,
                output=str(result),
                agent_used="teach-agent",
                skill_created=signal.content.split()[0:3]
            )
            # Fire task completion hooks
            self._fire_task_completion_hooks(signal, action_result, True)
            return action_result

        # Delegate to appropriate agent
        skill = self.skill_loader.load_skill(task_type)
        if not skill:
            action_result = ActionResult(
                success=False,
                output=f"Agent for '{task_type}' not found",
                agent_used=task_type,
            )
            self._fire_task_completion_hooks(signal, action_result, False)
            return action_result

        purpose = self.skill_loader.extract_purpose(skill["content"])
        agent = Agent(
            model=self.model,
            system_prompt=purpose,
            name=f"gardener-{task_type}",
            retry_strategy=ModelRetryStrategy(
                max_attempts=6,
                initial_delay=4,
                max_delay=240,
            ),
        )

        result = agent(signal.content)
        action_result = ActionResult(
            success=True,
            output=str(result),
            agent_used=task_type,
        )
        # Fire task completion hooks
        self._fire_task_completion_hooks(signal, action_result, True)
        return action_result

    def _fire_task_completion_hooks(self, signal: Signal, result: ActionResult, success: bool):
        """Fire all registered task completion hooks."""
        for hook_fn in self._task_completion_hooks:
            try:
                hook_fn(signal, result, success)
            except Exception as e:
                logger.error(f"Task completion hook failed: {e}")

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

    # ============================================================================
    # Event Hooks
    # ============================================================================

    def register_task_completion_hook(self, hook_fn):
        """Register a hook to be called when tasks complete.

        Args:
            hook_fn: Callable that receives (signal, result, success) args
        """
        self._task_completion_hooks.append(hook_fn)

    @hook
    def after_model_call(self, event: AfterModelCallEvent):
        """Check task completion after model calls."""
        if event.exception:
            logger.warning(f"Model call failed: {event.exception}")
            # Check if we should retry
            if isinstance(event.exception, Exception):
                event.retry = True
                logger.info("Retrying model call...")
        else:
            # Task completed successfully
            logger.info("Model call completed successfully")
            # Fire task completion hooks
            for hook_fn in self._task_completion_hooks:
                try:
                    hook_fn(event)
                except Exception as e:
                    logger.error(f"Task completion hook failed: {e}")

    @hook
    def before_model_call(self, event: BeforeModelCallEvent):
        """Validate task before model calls."""
        logger.debug(f"Preparing to process: {event.request_state}")
        # Add validation logic here if needed
