"""
Agent Harness - Launches all agents (including TheGardener) with proper context.

The harness is responsible for:
- Creating and configuring agents
- Setting up shared memory/ DuckDB
- Establishing input/output channels
- Providing skills as tools
- Managing agent lifecycle
"""

import logging
import yaml
from pathlib import Path
from typing import Optional, Any
from dataclasses import dataclass
import duckdb

from strands import Agent
from strands.models.anthropic import AnthropicModel

from thegardener.agent import AgentWithMemory, AgentConfig, MemoryType

logger = logging.getLogger("thegardener.harness")

# ============================================================================
# Skill Loading
# ============================================================================

class SkillLoader:
    """Loads skills from .claude/skills/ directory."""

    SKILL_DIR = Path(".claude/skills")

    def __init__(self):
        self._cache: dict[str, dict] = {}
        self._frontmatter_cache: dict[str, dict] = {}

    def load_skill(self, skill_name: str) -> Optional[dict]:
        """Load a skill's markdown content and metadata."""
        if skill_name in self._cache:
            return self._cache[skill_name]

        skill_path = self.SKILL_DIR / skill_name / "skill.md"
        if not skill_path.exists():
            logger.warning(f"Skill not found: {skill_path}")
            return None

        content = skill_path.read_text()
        skill = {
            "name": skill_name,
            "content": content,
            "path": str(skill_path),
        }
        self._cache[skill_name] = skill
        return skill

    def parse_frontmatter(self, skill_name: str) -> dict:
        """Parse YAML frontmatter from skill content."""
        if skill_name in self._frontmatter_cache:
            return self._frontmatter_cache[skill_name]

        skill = self.load_skill(skill_name)
        if not skill:
            return {}

        content = skill["content"]
        if not content.startswith("---"):
            return {}

        try:
            end = content.index("---", 3)  # Find closing ---
            yaml_content = content[4:end].strip()
            frontmatter = yaml.safe_load(yaml_content) or {}
            self._frontmatter_cache[skill_name] = frontmatter
            return frontmatter
        except (ValueError, yaml.YAMLError):
            return {}

    def extract_purpose(self, skill_content: str) -> str:
        """Extract purpose from YAML frontmatter or markdown."""
        # Try frontmatter description first
        lines = skill_content.split("\n")
        if skill_content.startswith("---"):
            try:
                end = skill_content.index("---", 3)
                yaml_content = skill_content[4:end].strip()
                frontmatter = yaml.safe_load(yaml_content) or {}
                if frontmatter.get("description"):
                    return frontmatter["description"]
            except (ValueError, yaml.YAMLError):
                pass

        # Fallback to markdown parsing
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

    def get_frontmatter(self, skill_name: str) -> dict:
        """Get parsed frontmatter for a skill."""
        return self.parse_frontmatter(skill_name)

    def list_skills(self) -> list[str]:
        """List all available skills."""
        if not self.SKILL_DIR.exists():
            return []
        return [d.name for d in self.SKILL_DIR.iterdir() if d.is_dir()]


# ============================================================================
# Harness Configuration
# ============================================================================

@dataclass
class HarnessConfig:
    """Configuration for the agent harness."""
    memory_db_path: str = "thegardener_memory.db"
    model: Any = None
    max_context_memories: int = 10
    memory_retention_days: int = 30
    skills_dir: str = ".claude/skills"


# ============================================================================
# Agent Harness
# ============================================================================

class AgentHarness:
    """
    The Agent Harness is responsible for launching all agents including TheGardener.

    Responsibilities:
    - Create agents with proper memory context
    - Load skills as agent capabilities
    - Set up input/output channels
    - Track metrics across all agents
    - Manage agent lifecycle
    """

    def __init__(self, config: HarnessConfig = None):
        self.config = config or HarnessConfig()
        self._setup_database()
        self.skill_loader = SkillLoader()
        self.skill_loader.SKILL_DIR = Path(self.config.skills_dir)
        self._agents: dict[str, AgentWithMemory] = {}
        self._model = self.config.model or AnthropicModel()

    def _setup_database(self):
        """Initialize shared metrics database."""
        self.db = duckdb.connect(self.config.memory_db_path)
        # Create shared tables for cross-agent metrics
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS shared_metrics (
                id VARCHAR DEFAULT gen_random_uuid() PRIMARY KEY,
                metric_name VARCHAR NOT NULL,
                metric_value VARCHAR,
                agent_id VARCHAR,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

    def create_gardener(self, name: str = "TheGardener") -> AgentWithMemory:
        """Create TheGardener orchestrator agent with full context."""
        gardener_system = """You are TheGardener, an autonomous orchestrator.

Your role:
- Process inputs from GitHub and WhatsApp
- Classify tasks and decide routing
- Delegate to appropriate agents
- Create new agents via teach-agent when needed

You NEVER write code directly. You always delegate.

Key capabilities:
- delegate_to_agent(skill_name, task) - Route to specialized agent
- create_new_agent(task) - Use teach-agent to learn and create new agent
- check_available_agents() - List all available agents
- classify_input(content) - Determine task type

Decision framework:
- "obsidian", "bookmark" → obsidian agent
- "fix", "bug", "issue" → github-fix agent
- "roadmap", "plan", "feature" → roadmap agent
- "extract", "article" → web-extract agent
- [unknown] → teach-agent → new skill
"""
        tools = self._create_gardener_tools()

        config = AgentConfig(
            agent_id="gardener",
            name=name,
            system_prompt=gardener_system,
            model=self._model,
            memory_db_path=self.config.memory_db_path,
            memory_retention_days=self.config.memory_retention_days,
            max_context_memories=self.config.max_context_memories,
            tools=tools,
        )

        gardener = AgentWithMemory(config)
        gardener.start_session({"type": "gardener"})
        self._agents["gardener"] = gardener
        return gardener

    def _create_gardener_tools(self) -> list:
        """Create TheGardener's delegation tools."""
        from strands import tool

        @tool
        def delegate_to_agent(skill_name: str, task: str) -> str:
            """Delegate a task to a specialized agent.

            Args:
                skill_name: Name of the skill/agent (e.g., 'gsd-2', 'obsidian')
                task: The task description
            """
            agent = self.get_or_create_agent(skill_name)
            if not agent:
                available = self.skill_loader.list_skills()
                return f"Agent '{skill_name}' not found. Available: {available}"
            result = agent(task)
            return str(result)

        @tool
        def create_new_agent(task_description: str) -> str:
            """Create a new agent by invoking teach-agent.

            Args:
                task_description: What the new agent should do
            """
            agent = self.get_or_create_agent("teach-agent")
            if not agent:
                return "Error: teach-agent not found"
            result = agent(f"Teach yourself how to: {task_description}. Create skill in .claude/skills/[skill-name]/skill.md")
            return f"New skill created. Result: {result}"

        @tool
        def check_available_agents() -> str:
            """List all available agents."""
            skills = self.skill_loader.list_skills()
            return f"Available agents: {', '.join(skills)}"

        @tool
        def classify_input(content: str) -> str:
            """Classify input to determine routing.

            Args:
                content: Content to classify
            """
            # Simple keyword-based classification
            content_lower = content.lower()
            if any(kw in content_lower for kw in ["obsidian", "bookmark", "note"]):
                return "obsidian"
            if any(kw in content_lower for kw in ["fix", "bug", "issue", "resolve"]):
                return "gsd-2"
            if any(kw in content_lower for kw in ["roadmap", "plan", "feature"]):
                return "gsd-2"
            if any(kw in content_lower for kw in ["dashboard", "chart", "metrics", "visualize"]):
                return "dashboard"
            if any(kw in content_lower for kw in ["pr", "repo", "workflow", "github"]):
                return "gh-cli"
            return "unknown"

        @tool
        def process_chat_message(session_id: str, content: str) -> str:
            """Process a chat message and return the response.

            Args:
                session_id: Chat session ID
                content: Message content
            """
            # Classify and delegate based on content
            task_type = classify_input(content)

            if task_type == "unknown":
                # Teach-agent learns new patterns
                return create_new_agent(content)

            return delegate_to_agent(task_type, content)

        return [
            delegate_to_agent,
            create_new_agent,
            check_available_agents,
            classify_input,
            process_chat_message,
        ]

    def get_or_create_agent(self, skill_name: str) -> Optional[AgentWithMemory]:
        """Get an existing agent or create a new one from a skill."""
        if skill_name in self._agents:
            return self._agents[skill_name]

        skill = self.skill_loader.load_skill(skill_name)
        if not skill:
            return None

        purpose = self.skill_loader.extract_purpose(skill["content"])

        config = AgentConfig(
            agent_id=skill_name,
            name=f"agent-{skill_name}",
            system_prompt=purpose,
            model=self._model,
            memory_db_path=self.config.memory_db_path,
            memory_retention_days=self.config.memory_retention_days,
            max_context_memories=self.config.max_context_memories,
        )

        agent = AgentWithMemory(config)
        agent.start_session({"type": "skill", "skill": skill_name})
        self._agents[skill_name] = agent
        return agent

    def get_agent(self, agent_id: str) -> Optional[AgentWithMemory]:
        """Get an agent by ID."""
        return self._agents.get(agent_id)

    def shutdown(self):
        """Shutdown all agents and close connections."""
        for agent_id, agent in self._agents.items():
            agent.end_session("shutdown")
            agent.close()
        self.db.close()
        logger.info("Agent Harness shutdown complete")

    # ------------------------------------------------------------------------
    # Shared Metrics
    # ------------------------------------------------------------------------

    def record_metric(self, metric_name: str, value: str, agent_id: str = None):
        """Record a shared metric across agents."""
        self.db.execute("""
            INSERT INTO shared_metrics (metric_name, metric_value, agent_id)
            VALUES ($1, $2, $3)
        """, [metric_name, value, agent_id])

    def get_shared_metrics(self, metric_name: str = None, days: int = 7) -> list:
        """Get shared metrics."""
        if metric_name:
            rows = self.db.execute("""
                SELECT metric_name, metric_value, agent_id, created_at
                FROM shared_metrics
                WHERE metric_name = $1
                AND created_at > CURRENT_TIMESTAMP - INTERVAL '1 day' * $2
                ORDER BY created_at DESC
            """, [metric_name, days]).fetchall()
        else:
            rows = self.db.execute("""
                SELECT metric_name, metric_value, agent_id, created_at
                FROM shared_metrics
                WHERE created_at > CURRENT_TIMESTAMP - INTERVAL '1 day' * $1
                ORDER BY created_at DESC
            """, [days]).fetchall()

        return [
            {"metric_name": r[0], "value": r[1], "agent_id": r[2], "created_at": r[3]}
            for r in rows
        ]

    def get_all_stats(self, days: int = 7) -> dict:
        """Get aggregated stats for all agents."""
        all_stats = {}
        for agent_id, agent in self._agents.items():
            all_stats[agent_id] = agent.get_session_stats(days=days)
        return all_stats
