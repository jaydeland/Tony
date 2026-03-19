"""
Dashboard API - FastAPI endpoint serving metrics and agent status.

Provides real-time observability into agent activity, task completion, and costs.
"""

from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
import json
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger("thegardener.dashboard")

app = FastAPI(title="TheGardener Dashboard API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class DashboardAPI:
    """Dashboard API server."""

    def __init__(self, harness=None, db_path: str = "thegardener_memory.db"):
        self.harness = harness
        self.db_path = db_path
        self._setup_database()

    def _setup_database(self):
        """Initialize DuckDB connection for direct queries."""
        import duckdb
        self.db = duckdb.connect(self.db_path)

    async def get_stats(self, days: int = 7) -> dict:
        """Get aggregated stats from harness."""
        if self.harness:
            return self.harness.get_all_stats(days=days)

        # Direct DB query fallback
        stats = {}
        rows = self.db.execute("""
            SELECT DISTINCT agent_id FROM agent_session
            WHERE start_time > CURRENT_TIMESTAMP - INTERVAL '1 day' * $1
        """, [days]).fetchall()

        for row in rows:
            agent_id = row[0]
            agent_stats = self.db.execute("""
                SELECT
                    COUNT(*) as total_sessions,
                    SUM(tasks_completed) as total_completed,
                    SUM(tasks_failed) as total_failed,
                    SUM(total_cost) as total_cost,
                    SUM(total_tokens) as total_tokens
                FROM agent_session
                WHERE agent_id = $1
                AND start_time > CURRENT_TIMESTAMP - INTERVAL '1 day' * $2
            """, [agent_id, days]).fetchone()

            stats[agent_id] = {
                "total_sessions": agent_stats[0] or 0,
                "tasks_completed": agent_stats[1] or 0,
                "tasks_failed": agent_stats[2] or 0,
                "total_cost": float(agent_stats[3] or 0),
                "total_tokens": agent_stats[4] or 0,
            }

        return stats

    async def get_sessions(self, limit: int = 50) -> list:
        """Get recent sessions."""
        rows = self.db.execute("""
            SELECT id, agent_id, start_time, end_time, status,
                   tasks_completed, tasks_failed, total_cost
            FROM agent_session
            ORDER BY start_time DESC
            LIMIT $1
        """, [limit]).fetchall()

        return [
            {
                "id": r[0],
                "agent_id": r[1],
                "start_time": str(r[2]) if r[2] else None,
                "end_time": str(r[3]) if r[3] else None,
                "status": r[4],
                "tasks_completed": r[5] or 0,
                "tasks_failed": r[6] or 0,
                "total_cost": float(r[7] or 0),
            }
            for r in rows
        ]

    async def get_tasks(self, days: int = 7, agent_id: str = None) -> list:
        """Get task metrics with filtering."""
        sql = """
            SELECT id, agent_id, task_type, status, duration_ms,
                   cost, tokens_used, started_at, completed_at
            FROM task_metrics
            WHERE started_at > CURRENT_TIMESTAMP - INTERVAL '1 day' * $1
        """
        params = [days]

        if agent_id:
            sql += " AND agent_id = $2"
            params.append(agent_id)

        sql += " ORDER BY started_at DESC LIMIT 100"

        rows = self.db.execute(sql, params).fetchall()

        return [
            {
                "id": r[0],
                "agent_id": r[1],
                "task_type": r[2],
                "status": r[3],
                "duration_ms": r[4] or 0,
                "cost": float(r[5] or 0),
                "tokens_used": r[6] or 0,
                "started_at": str(r[7]) if r[7] else None,
                "completed_at": str(r[8]) if r[8] else None,
            }
            for r in rows
        ]

    async def get_agents(self) -> list:
        """Get available agents and their status."""
        from pathlib import Path
        skills_dir = Path(".claude/skills")
        if not skills_dir.exists():
            return []

        agents = []
        for skill_dir in skills_dir.iterdir():
            if skill_dir.is_dir():
                agents.append({
                    "id": skill_dir.name,
                    "status": "available",
                    "path": str(skill_dir / "skill.md"),
                })

        # Add running agents from harness
        if self.harness and hasattr(self.harness, "_agents"):
            for agent_id in self.harness._agents.keys():
                for agent in agents:
                    if agent["id"] == agent_id:
                        agent["status"] = "running"
                        break

        return agents


dashboard = DashboardAPI()


@app.get("/api/stats")
async def get_stats(days: int = 7):
    """Get all stats from harness."""
    return await dashboard.get_stats(days=days)


@app.get("/api/sessions")
async def get_sessions(limit: int = 50):
    """Get active/completed sessions."""
    return await dashboard.get_sessions(limit=limit)


@app.get("/api/tasks")
async def get_tasks(days: int = 7, agent_id: Optional[str] = None):
    """Get task metrics with filtering."""
    return await dashboard.get_tasks(days=days, agent_id=agent_id)


@app.get("/api/agents")
async def get_agents():
    """Get available agents and their status."""
    return await dashboard.get_agents()


@app.websocket("/ws/events")
async def websocket_events(websocket: WebSocket):
    """WebSocket for real-time updates."""
    await websocket.accept()

    while True:
        # Send periodic updates
        try:
            stats = await dashboard.get_stats(days=1)
            await websocket.send_json({
                "type": "stats_update",
                "data": stats,
            })
        except Exception as e:
            logger.error(f"WebSocket send error: {e}")
            break

        await asyncio.sleep(5)  # Send updates every 5 seconds


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
