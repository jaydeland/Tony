"""
Base Agent with Memory - Generic wrapper for Strands agents with DuckDB-backed memory.

All agents in TheGardener system use this wrapper to enable:
- Persistent memory across sessions
- Context compression (keeps only recent/important memories in prompt)
- Automatic cleanup of old memories
- Conversation history
- Memory importance weighting
- Session tracking and task metrics
- Tool usage analytics
"""

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Any
from dataclasses import dataclass, field

import duckdb
from strands import Agent

logger = logging.getLogger("thegardener.agent")

# ============================================================================
# Memory Schema
# ============================================================================

MEMORY_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory (
    id VARCHAR DEFAULT gen_random_uuid() PRIMARY KEY,
    agent_id VARCHAR NOT NULL,
    memory_type VARCHAR NOT NULL,        -- 'context', 'fact', 'preference', 'learning'
    content VARCHAR NOT NULL,             -- The actual memory content
    embedding VARCHAR,                    -- For semantic search (optional)
    metadata JSON,                        -- Additional context
    importance INTEGER DEFAULT 5,          -- 1-10 importance rating
    access_count INTEGER DEFAULT 0,        -- Times accessed
    last_accessed TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP                  -- Optional expiration
);

CREATE INDEX IF NOT EXISTS idx_memory_agent ON memory(agent_id);
CREATE INDEX IF NOT EXISTS idx_memory_type ON memory(memory_type);
CREATE INDEX IF NOT EXISTS idx_memory_created ON memory(created_at);
"""

MEMORY_CONVERSATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_conversation (
    id VARCHAR DEFAULT gen_random_uuid() PRIMARY KEY,
    agent_id VARCHAR NOT NULL,
    role VARCHAR NOT NULL,               -- 'user', 'assistant', 'system'
    content VARCHAR NOT NULL,
    metadata JSON,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_conv_agent ON memory_conversation(agent_id);
CREATE INDEX IF NOT EXISTS idx_conv_created ON memory_conversation(created_at);
"""

# ============================================================================
# Session & Metrics Schema
# ============================================================================

SESSION_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_session (
    id VARCHAR DEFAULT gen_random_uuid() PRIMARY KEY,
    agent_id VARCHAR NOT NULL,
    start_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    end_time TIMESTAMP,
    status VARCHAR DEFAULT 'running',     -- 'running', 'completed', 'failed', 'timeout'
    input_signals INTEGER DEFAULT 0,
    output_signals INTEGER DEFAULT 0,
    tasks_completed INTEGER DEFAULT 0,
    tasks_failed INTEGER DEFAULT 0,
    total_cost DECIMAL(10,6) DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    error_count INTEGER DEFAULT 0,
    metadata JSON
);

CREATE INDEX IF NOT EXISTS idx_session_agent ON agent_session(agent_id);
CREATE INDEX IF NOT EXISTS idx_session_start ON agent_session(start_time);
"""

TASK_METRICS_SCHEMA = """
CREATE TABLE IF NOT EXISTS task_metrics (
    id VARCHAR DEFAULT gen_random_uuid() PRIMARY KEY,
    session_id VARCHAR,
    agent_id VARCHAR NOT NULL,
    task_type VARCHAR NOT NULL,
    input_content VARCHAR,
    output_content VARCHAR,
    status VARCHAR NOT NULL,           -- 'success', 'failure', 'partial'
    duration_ms INTEGER,
    cost DECIMAL(10,6),
    tokens_used INTEGER,
    memory_accesses INTEGER DEFAULT 0,
    tools_used INTEGER DEFAULT 0,
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP,
    metadata JSON
);

CREATE INDEX IF NOT EXISTS idx_metrics_agent ON task_metrics(agent_id);
CREATE INDEX IF NOT EXISTS idx_metrics_session ON task_metrics(session_id);
CREATE INDEX IF NOT EXISTS idx_metrics_started ON task_metrics(started_at);
"""

TOOL_USAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS tool_usage (
    id VARCHAR DEFAULT gen_random_uuid() PRIMARY KEY,
    session_id VARCHAR,
    agent_id VARCHAR NOT NULL,
    task_id VARCHAR,
    tool_name VARCHAR NOT NULL,
    tool_args JSON,
    tool_result VARCHAR,
    duration_ms INTEGER,
    success BOOLEAN DEFAULT TRUE,
    error_message VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_tool_agent ON tool_usage(agent_id);
CREATE INDEX IF NOT EXISTS idx_tool_session ON tool_usage(session_id);
"""


# ============================================================================
# Memory Types
# ============================================================================

class MemoryType:
    CONTEXT = "context"          # Recent conversation context
    FACT = "fact"                # Learned facts about world/user
    PREFERENCE = "preference"   # User preferences
    LEARNING = "learning"       # Skills/knowledge acquired
    LONG_TERM = "long_term"    # Persistent across sessions


# ============================================================================
# Agent with Memory
# ============================================================================

@dataclass
class AgentConfig:
    """Configuration for an agent with memory."""
    agent_id: str
    name: str
    system_prompt: str
    model: Any = None
    memory_db_path: str = ":memory:"
    memory_retention_days: int = 30
    max_context_memories: int = 10
    tools: list = field(default_factory=list)


class AgentWithMemory:
    """
    Generic agent wrapper that adds DuckDB-backed persistent memory to any Strands agent.

    Features:
    - Persistent memory across sessions
    - Context compression (keeps only recent/important memories in prompt)
    - Automatic cleanup of old memories
    - Conversation history
    - Memory importance weighting
    """

    def __init__(self, config: AgentConfig):
        self.config = config
        self._setup_database()
        self._setup_agent()
        self._cleanup_old_memories()

    def _setup_database(self):
        """Initialize DuckDB connection and schema."""
        self.db = duckdb.connect(self.config.memory_db_path)
        self.db.execute(MEMORY_SCHEMA)
        self.db.execute(MEMORY_CONVERSATION_SCHEMA)
        self.db.execute(SESSION_SCHEMA)
        self.db.execute(TASK_METRICS_SCHEMA)
        self.db.execute(TOOL_USAGE_SCHEMA)
        logger.debug(f"Memory database initialized for agent: {self.config.agent_id}")

    def _setup_agent(self):
        """Create the underlying Strands agent."""
        self.agent = Agent(
            model=self.config.model,
            system_prompt=self._build_system_prompt(),
            tools=self.config.tools,
            name=self.config.name,
        )

    def _build_system_prompt(self) -> str:
        """Build system prompt with relevant memories."""
        memories = self.get_recent_memories(
            memory_type=MemoryType.CONTEXT,
            limit=self.config.max_context_memories
        )

        memory_context = ""
        if memories:
            memory_lines = ["\n## Relevant Context from Memory:"]
            for m in memories:
                memory_lines.append(f"- {m['content']}")
            memory_context = "\n".join(memory_lines)

        return f"""{self.config.system_prompt}

{memory_context}
"""

    # ------------------------------------------------------------------------
    # Memory Operations
    # ------------------------------------------------------------------------

    def remember(
        self,
        content: str,
        memory_type: str = MemoryType.CONTEXT,
        metadata: dict = None,
        importance: int = 5,
        expires_in_days: int = None,
    ) -> str:
        """Store a new memory."""
        expires_at = None
        if expires_in_days:
            expires_at = (datetime.now() + timedelta(days=expires_in_days)).isoformat()

        result = self.db.execute("""
            INSERT INTO memory (agent_id, memory_type, content, metadata, importance, expires_at)
            VALUES ($1, $2, $3, $4, $5, $6)
            RETURNING id
        """, [
            self.config.agent_id,
            memory_type,
            content,
            json.dumps(metadata) if metadata else None,
            importance,
            expires_at,
        ]).fetchone()

        memory_id = result[0]
        logger.debug(f"Stored memory: {memory_id} ({memory_type})")
        return memory_id

    def recall(
        self,
        query: str = None,
        memory_type: str = None,
        limit: int = 5,
    ) -> list[dict]:
        """Retrieve memories, optionally filtered by type or query."""
        sql = """
            SELECT id, memory_type, content, metadata, importance, access_count, created_at
            FROM memory
            WHERE agent_id = $1
            AND (expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP)
        """
        params = [self.config.agent_id]

        if memory_type:
            sql += " AND memory_type = $2"
            params.append(memory_type)

        sql += " ORDER BY importance DESC, last_accessed DESC LIMIT $3"
        params.append(limit)

        # Update access count
        self.db.execute("""
            UPDATE memory
            SET access_count = access_count + 1, last_accessed = CURRENT_TIMESTAMP
            WHERE agent_id = $1
        """, [self.config.agent_id])

        rows = self.db.execute(sql, params).fetchall()
        return [
            {
                "id": r[0],
                "memory_type": r[1],
                "content": r[2],
                "metadata": json.loads(r[3]) if r[3] else None,
                "importance": r[4],
                "access_count": r[5],
                "created_at": r[6],
            }
            for r in rows
        ]

    def get_recent_memories(
        self,
        memory_type: str = None,
        limit: int = 10,
    ) -> list[dict]:
        """Get recent memories for context injection."""
        return self.recall(memory_type=memory_type, limit=limit)

    def learn(
        self,
        content: str,
        metadata: dict = None,
    ) -> str:
        """Store a learning/knowledge (importance = high by default)."""
        return self.remember(
            content=content,
            memory_type=MemoryType.LEARNING,
            metadata=metadata,
            importance=8,
            expires_in_days=self.config.memory_retention_days * 2,  # Learnings last longer
        )

    def update_preference(
        self,
        key: str,
        value: str,
    ) -> str:
        """Update a user preference."""
        return self.remember(
            content=f"{key}: {value}",
            memory_type=MemoryType.PREFERENCE,
            metadata={"key": key, "value": value},
            importance=9,  # Preferences are very important
            expires_in_days=self.config.memory_retention_days * 4,  # Preferences persist longest
        )

    def get_preference(self, key: str) -> Optional[str]:
        """Retrieve a user preference."""
        results = self.db.execute("""
            SELECT content FROM memory
            WHERE agent_id = $1 AND memory_type = $2
            AND metadata->>'key' = $3
            AND (expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP)
            ORDER BY importance DESC, created_at DESC
            LIMIT 1
        """, [self.config.agent_id, MemoryType.PREFERENCE, key]).fetchone()

        if results:
            # Parse "key: value" format
            content = results[0]
            if ": " in content:
                return content.split(": ", 1)[1]
        return None

    def forget(self, memory_id: str) -> bool:
        """Delete a specific memory."""
        self.db.execute("""
            DELETE FROM memory WHERE id = $1 AND agent_id = $2
        """, [memory_id, self.config.agent_id])
        return True

    def _cleanup_old_memories(self):
        """Remove expired memories."""
        self.db.execute("""
            DELETE FROM memory
            WHERE expires_at IS NOT NULL AND expires_at < CURRENT_TIMESTAMP
        """)
        logger.debug("Cleaned up expired memories")

    # ------------------------------------------------------------------------
    # Conversation History
    # ------------------------------------------------------------------------

    def add_to_history(self, role: str, content: str, metadata: dict = None):
        """Add a message to conversation history."""
        self.db.execute("""
            INSERT INTO memory_conversation (agent_id, role, content, metadata)
            VALUES ($1, $2, $3, $4)
        """, [
            self.config.agent_id,
            role,
            content,
            json.dumps(metadata) if metadata else None,
        ])

    def get_conversation_history(self, limit: int = 20) -> list[dict]:
        """Get recent conversation history."""
        rows = self.db.execute("""
            SELECT role, content, created_at
            FROM memory_conversation
            WHERE agent_id = $1
            ORDER BY created_at DESC
            LIMIT $2
        """, [self.config.agent_id, limit]).fetchall()

        return [
            {"role": r[0], "content": r[1], "created_at": r[2]}
            for r in reversed(rows)  # Oldest first for context
        ]

    def clear_history(self, before: datetime = None):
        """Clear conversation history."""
        if before:
            self.db.execute("""
                DELETE FROM memory_conversation
                WHERE agent_id = $1 AND created_at < $2
            """, [self.config.agent_id, before.isoformat()])
        else:
            self.db.execute("""
                DELETE FROM memory_conversation WHERE agent_id = $1
            """, [self.config.agent_id])

    # ------------------------------------------------------------------------
    # Session Management
    # ------------------------------------------------------------------------

    def start_session(self, metadata: dict = None) -> str:
        """Start a new agent session."""
        result = self.db.execute("""
            INSERT INTO agent_session (agent_id, metadata)
            VALUES ($1, $2)
            RETURNING id
        """, [
            self.config.agent_id,
            json.dumps(metadata) if metadata else None,
        ]).fetchone()
        self.current_session_id = result[0]
        logger.info(f"Started session: {self.current_session_id}")
        return self.current_session_id

    def end_session(self, status: str = "completed"):
        """End the current session."""
        if hasattr(self, "current_session_id") and self.current_session_id:
            self.db.execute("""
                UPDATE agent_session
                SET end_time = CURRENT_TIMESTAMP,
                    status = $2
                WHERE id = $1
            """, [self.current_session_id, status])
            logger.info(f"Ended session: {self.current_session_id} ({status})")
            self.current_session_id = None

    def increment_stat(self, field: str, value: int = 1):
        """Increment a session stat counter."""
        if hasattr(self, "current_session_id") and self.current_session_id:
            self.db.execute(f"""
                UPDATE agent_session
                SET {field} = {field} + $2
                WHERE id = $1
            """, [self.current_session_id, value])

    # ------------------------------------------------------------------------
    # Task Metrics
    # ------------------------------------------------------------------------

    def start_task(
        self,
        task_type: str,
        input_content: str = None,
        metadata: dict = None,
    ) -> str:
        """Start tracking a new task."""
        result = self.db.execute("""
            INSERT INTO task_metrics (session_id, agent_id, task_type, input_content, metadata)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING id
        """, [
            getattr(self, "current_session_id", None),
            self.config.agent_id,
            task_type,
            input_content,
            json.dumps(metadata) if metadata else None,
        ]).fetchone()
        self.current_task_id = result[0]
        self.task_start_time = datetime.now()
        return self.current_task_id

    def end_task(
        self,
        output_content: str = None,
        status: str = "success",
        cost: float = 0,
        tokens: int = 0,
    ):
        """End the current task tracking."""
        if hasattr(self, "current_task_id") and self.current_task_id:
            duration_ms = int((datetime.now() - self.task_start_time).total_seconds() * 1000)
            self.db.execute("""
                UPDATE task_metrics
                SET output_content = $2,
                    status = $3,
                    duration_ms = $4,
                    cost = $5,
                    tokens_used = $6,
                    completed_at = CURRENT_TIMESTAMP
                WHERE id = $1
            """, [
                self.current_task_id,
                output_content,
                status,
                duration_ms,
                cost,
                tokens,
            ])
            self.increment_stat("tasks_completed" if status == "success" else "tasks_failed")
            logger.debug(f"Task {self.current_task_id}: {status} in {duration_ms}ms")
            self.current_task_id = None

    # ------------------------------------------------------------------------
    # Tool Usage Tracking
    # ------------------------------------------------------------------------

    def track_tool_use(
        self,
        tool_name: str,
        tool_args: dict = None,
        tool_result: str = None,
        duration_ms: int = 0,
        success: bool = True,
        error: str = None,
    ):
        """Track a tool execution."""
        self.db.execute("""
            INSERT INTO tool_usage (
                session_id, agent_id, task_id, tool_name, tool_args,
                tool_result, duration_ms, success, error_message
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
        """, [
            getattr(self, "current_session_id", None),
            self.config.agent_id,
            getattr(self, "current_task_id", None),
            tool_name,
            json.dumps(tool_args) if tool_args else None,
            tool_result,
            duration_ms,
            success,
            error,
        ])
        self.increment_stat("output_signals")

    # ------------------------------------------------------------------------
    # Analytics Queries
    # ------------------------------------------------------------------------

    def get_session_stats(self, days: int = 7) -> dict:
        """Get aggregated session stats."""
        stats = self.db.execute("""
            SELECT
                COUNT(*) as total_sessions,
                SUM(input_signals) as total_inputs,
                SUM(output_signals) as total_outputs,
                SUM(tasks_completed) as total_completed,
                SUM(tasks_failed) as total_failed,
                SUM(total_cost) as total_cost,
                SUM(total_tokens) as total_tokens,
                AVG(EXTRACT(EPOCH FROM (end_time - start_time))) as avg_duration_sec
            FROM agent_session
            WHERE agent_id = $1
            AND start_time > CURRENT_TIMESTAMP - INTERVAL '1 day' * $2
        """, [self.config.agent_id, days]).fetchone()

        return {
            "total_sessions": stats[0] or 0,
            "total_inputs": stats[1] or 0,
            "total_outputs": stats[2] or 0,
            "tasks_completed": stats[3] or 0,
            "tasks_failed": stats[4] or 0,
            "total_cost": float(stats[5] or 0),
            "total_tokens": stats[6] or 0,
            "avg_duration_sec": float(stats[7] or 0),
        }

    def get_task_breakdown(self, days: int = 7) -> list:
        """Get task type breakdown."""
        rows = self.db.execute("""
            SELECT
                task_type,
                COUNT(*) as count,
                SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) as successes,
                AVG(duration_ms) as avg_duration_ms,
                SUM(cost) as total_cost
            FROM task_metrics
            WHERE agent_id = $1
            AND started_at > CURRENT_TIMESTAMP - INTERVAL '1 day' * $2
            GROUP BY task_type
            ORDER BY count DESC
        """, [self.config.agent_id, days]).fetchall()

        return [
            {
                "task_type": r[0],
                "count": r[1],
                "successes": r[2],
                "failures": r[1] - r[2],
                "avg_duration_ms": float(r[3] or 0),
                "total_cost": float(r[4] or 0),
            }
            for r in rows
        ]

    def get_tool_usage_stats(self, days: int = 7) -> list:
        """Get tool usage statistics."""
        rows = self.db.execute("""
            SELECT
                tool_name,
                COUNT(*) as uses,
                SUM(CASE WHEN success THEN 1 ELSE 0 END) as successes,
                AVG(duration_ms) as avg_duration_ms
            FROM tool_usage
            WHERE agent_id = $1
            AND created_at > CURRENT_TIMESTAMP - INTERVAL '1 day' * $2
            GROUP BY tool_name
            ORDER BY uses DESC
        """, [self.config.agent_id, days]).fetchall()

        return [
            {
                "tool": r[0],
                "uses": r[1],
                "success_rate": r[2] / r[1] if r[1] > 0 else 0,
                "avg_duration_ms": float(r[3] or 0),
            }
            for r in rows
        ]

    # ------------------------------------------------------------------------
    # Agent Execution
    # ------------------------------------------------------------------------

    def __call__(self, message: str, task_type: str = "general", **kwargs) -> str:
        """Execute the agent with memory and metrics tracking."""
        self.start_task(task_type=task_type, input_content=message)
        self.increment_stat("input_signals")

        try:
            # Add user message to history
            self.add_to_history("user", message)

            # Build context with memories
            context_memories = self.get_recent_memories(limit=self.config.max_context_memories)
            if context_memories:
                context_hint = "\n## Recent Context:\n" + "\n".join(
                    f"- {m['content']}" for m in context_memories
                )
                message = context_hint + "\n\n## Current Message:\n" + message

            # Execute agent
            response = self.agent(message, **kwargs)

            # Add assistant response to history
            self.add_to_history("assistant", str(response))

            # Store important context
            if context_memories:
                for m in context_memories:
                    self.remember(
                        content=m["content"],
                        memory_type=m["memory_type"],
                        metadata=m.get("metadata"),
                        importance=m["importance"],
                    )

            self.end_task(output_content=str(response), status="success")
            return response

        except Exception as e:
            self.end_task(output_content=str(e), status="failure")
            self.increment_stat("error_count")
            raise

    def close(self):
        """Close database connection."""
        self.db.close()
