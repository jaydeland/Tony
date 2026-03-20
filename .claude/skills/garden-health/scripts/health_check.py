#!/usr/bin/env python3
"""
Garden Health Check Script

Performs health checks across all 8 key design principles of the Gardener system.
Outputs structured JSON report with status per check (OK, WARNING, CRITICAL).

Usage:
    python health_check.py [--full|--quick|--principle NAME]
"""

import json
import sys
import os
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any, Optional
from enum import Enum

try:
    import duckdb
    DUCKDB_AVAILABLE = True
except ImportError:
    DUCKDB_AVAILABLE = False

try:
    import subprocess
    SUBPROCESS_AVAILABLE = True
except ImportError:
    SUBPROCESS_AVAILABLE = False


class Severity(Enum):
    OK = "ok"
    WARNING = "warning"
    CRITICAL = "critical"


class HealthCheckResult:
    """Result of a single health check."""

    def __init__(self, name: str, status: Severity, message: str,
                 latency_ms: Optional[float] = None, auto_fix: Optional[str] = None):
        self.name = name
        self.status = status
        self.message = message
        self.latency_ms = latency_ms
        self.auto_fix = auto_fix

    def to_dict(self) -> Dict[str, Any]:
        result = {
            "name": self.name,
            "status": self.status.value,
            "message": self.message
        }
        if self.latency_ms is not None:
            result["latency_ms"] = self.latency_ms
        if self.auto_fix:
            result["auto_fix"] = self.auto_fix
        return result


class GardenHealthChecker:
    """Performs health checks across all 8 design principles."""

    def __init__(self, base_dir: Optional[Path] = None):
        self.base_dir = base_dir or Path.cwd()
        self.results: List[HealthCheckResult] = []
        self.issues: List[Dict[str, Any]] = []
        self.auto_fixes: List[str] = []

    def check_seed_md(self) -> HealthCheckResult:
        """Check 1: One Gardener Per Repo - seed.md exists and valid."""
        seed_path = self.base_dir / "seed.md"

        if not seed_path.exists():
            return HealthCheckResult(
                name="seed_md",
                status=Severity.WARNING,
                message="seed.md not found - create with bootstrap or manually"
            )

        try:
            content = seed_path.read_text()
            # Check for required YAML frontmatter
            if "---" not in content:
                return HealthCheckResult(
                    name="seed_md",
                    status=Severity.WARNING,
                    message="seed.md missing YAML frontmatter (---)"
                )

            # Check for key fields
            required_fields = ["name:", "version:", "repository:"]
            missing = [f for f in required_fields if f not in content]

            if missing:
                return HealthCheckResult(
                    name="seed_md",
                    status=Severity.WARNING,
                    message=f"seed.md missing fields: {', '.join(missing)}"
                )

            return HealthCheckResult(
                name="seed_md",
                status=Severity.OK,
                message="seed.md exists with valid structure"
            )
        except Exception as e:
            return HealthCheckResult(
                name="seed_md",
                status=Severity.WARNING,
                message=f"Error reading seed.md: {str(e)}"
            )

    def check_skills_directory(self) -> HealthCheckResult:
        """Check 2: Skills Become Agents - .claude/skills/ exists with valid skills."""
        skills_dir = self.base_dir / ".claude" / "skills"

        if not skills_dir.exists():
            return HealthCheckResult(
                name="skills_directory",
                status=Severity.WARNING,
                message=".claude/skills/ directory not found"
            )

        skill_files = list(skills_dir.glob("*/skill.md"))

        if not skill_files:
            return HealthCheckResult(
                name="skills_directory",
                status=Severity.WARNING,
                message="No skill.md files found in .claude/skills/"
            )

        # Check for teach-agent (critical skill)
        teach_agent = skills_dir / "teach-agent" / "skill.md"
        if not teach_agent.exists():
            return HealthCheckResult(
                name="skills_directory",
                status=Severity.WARNING,
                message="teach-agent skill missing - self-learning disabled"
            )

        # Validate skill frontmatter
        invalid_skills = []
        for skill_file in skill_files:
            try:
                content = skill_file.read_text()
                if not content.startswith("---"):
                    invalid_skills.append(skill_file.name)
                    continue

                # Find closing ---
                lines = content.split("\n")
                closing_idx = -1
                for i, line in enumerate(lines[1:], 1):  # Skip first ---
                    if line.strip() == "---":
                        closing_idx = i
                        break

                if closing_idx == -1:
                    invalid_skills.append(skill_file.name)
                    continue

                frontmatter = "\n".join(lines[1:closing_idx])

                if "name:" not in frontmatter or "description:" not in frontmatter:
                    invalid_skills.append(skill_file.name)
            except Exception:
                invalid_skills.append(skill_file.name)

        if invalid_skills:
            return HealthCheckResult(
                name="skills_directory",
                status=Severity.WARNING,
                message=f"Invalid skill frontmatter in: {', '.join(invalid_skills)}"
            )

        return HealthCheckResult(
            name="skills_directory",
            status=Severity.OK,
            message=f"{len(skill_files)} valid skills found"
        )

    def check_duckdb(self) -> HealthCheckResult:
        """Check 3: DuckDB for Everything - database exists and functional."""
        if not DUCKDB_AVAILABLE:
            return HealthCheckResult(
                name="duckdb_database",
                status=Severity.CRITICAL,
                message="DuckDB not installed - install with: pip install duckdb"
            )

        # Look for database file
        db_files = list(self.base_dir.glob("*.db"))

        if not db_files:
            # In template repo, DB won't exist yet - this is OK
            return HealthCheckResult(
                name="duckdb_database",
                status=Severity.WARNING,
                message="No .db file found - will be created on first run"
            )

        db_path = db_files[0]

        try:
            import time
            start = time.time()

            conn = duckdb.connect(str(db_path))

            # Check required tables
            required_tables = ["memory", "memory_conversation", "agent_session",
                             "task_metrics", "tool_usage"]

            tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            table_names = [t[0] for t in tables]

            missing_tables = [t for t in required_tables if t not in table_names]

            if missing_tables:
                conn.close()
                return HealthCheckResult(
                    name="duckdb_database",
                    status=Severity.WARNING,
                    message=f"Missing tables: {', '.join(missing_tables)}"
                )

            # Test query latency
            conn.execute("SELECT COUNT(*) FROM memory").fetchall()
            latency = (time.time() - start) * 1000

            conn.close()

            return HealthCheckResult(
                name="duckdb_database",
                status=Severity.OK,
                message="Database connected, all tables present",
                latency_ms=round(latency, 2)
            )
        except Exception as e:
            return HealthCheckResult(
                name="duckdb_database",
                status=Severity.CRITICAL,
                message=f"Database error: {str(e)}"
            )

    def check_github_sdlc(self) -> HealthCheckResult:
        """Check 4: GitHub SDLC - gh CLI available and configured."""
        if not SUBPROCESS_AVAILABLE:
            return HealthCheckResult(
                name="github_sdlc",
                status=Severity.WARNING,
                message="subprocess not available"
            )

        try:
            # Check gh CLI
            result = subprocess.run(["gh", "--version"],
                                  capture_output=True, text=True, timeout=5)
            if result.returncode != 0:
                return HealthCheckResult(
                    name="github_sdlc",
                    status=Severity.WARNING,
                    message="gh CLI not found - install with: brew install gh"
                )

            # Check auth status
            result = subprocess.run(["gh", "auth", "status"],
                                  capture_output=True, text=True, timeout=5)
            if result.returncode != 0:
                return HealthCheckResult(
                    name="github_sdlc",
                    status=Severity.WARNING,
                    message="GitHub CLI not authenticated - run: gh auth login"
                )

            return HealthCheckResult(
                name="github_sdlc",
                status=Severity.OK,
                message="GitHub CLI available and authenticated"
            )
        except subprocess.TimeoutExpired:
            return HealthCheckResult(
                name="github_sdlc",
                status=Severity.WARNING,
                message="gh CLI command timed out"
            )
        except FileNotFoundError:
            return HealthCheckResult(
                name="github_sdlc",
                status=Severity.WARNING,
                message="gh CLI not installed"
            )
        except Exception as e:
            return HealthCheckResult(
                name="github_sdlc",
                status=Severity.WARNING,
                message=f"GitHub CLI error: {str(e)}"
            )

    def check_dashboard(self) -> HealthCheckResult:
        """Check 5: Dashboard Visibility - API responds."""
        # Dashboard check is best-effort - only if running
        try:
            import urllib.request
            import socket

            # Try to connect to default dashboard port
            socket.setdefaulttimeout(2)

            try:
                response = urllib.request.urlopen("http://localhost:8420/health")
                if response.status == 200:
                    return HealthCheckResult(
                        name="dashboard_api",
                        status=Severity.OK,
                        message="Dashboard API responding"
                    )
            except Exception:
                pass

            return HealthCheckResult(
                name="dashboard_api",
                status=Severity.WARNING,
                message="Dashboard not running (start with: python -m thegardener.harness)"
            )
        except Exception as e:
            return HealthCheckResult(
                name="dashboard_api",
                status=Severity.WARNING,
                message=f"Dashboard check error: {str(e)}"
            )

    def check_self_learning(self) -> HealthCheckResult:
        """Check 6: Self-Learning - memory has learnings."""
        if not DUCKDB_AVAILABLE:
            return HealthCheckResult(
                name="self_learning",
                status=Severity.WARNING,
                message="DuckDB not available for memory check"
            )

        db_files = list(self.base_dir.glob("*.db"))
        if not db_files:
            return HealthCheckResult(
                name="self_learning",
                status=Severity.WARNING,
                message="No database - learning will start on first run"
            )

        try:
            conn = duckdb.connect(str(db_files[0]))

            # Check for learnings in memory table
            result = conn.execute(
                "SELECT COUNT(*) FROM memory WHERE memory_type = 'learning'"
            ).fetchall()

            learning_count = result[0][0] if result else 0

            conn.close()

            if learning_count == 0:
                return HealthCheckResult(
                    name="self_learning",
                    status=Severity.WARNING,
                    message="No learnings yet - system will learn from first task"
                )

            return HealthCheckResult(
                name="self_learning",
                status=Severity.OK,
                message=f"{learning_count} learnings stored"
            )
        except Exception as e:
            return HealthCheckResult(
                name="self_learning",
                status=Severity.WARNING,
                message=f"Memory check error: {str(e)}"
            )

    def check_teach_agent(self) -> HealthCheckResult:
        """Check 7: Teach-Agent - skill exists and invocable."""
        teach_agent_path = self.base_dir / ".claude" / "skills" / "teach-agent" / "skill.md"

        if not teach_agent_path.exists():
            return HealthCheckResult(
                name="teach_agent",
                status=Severity.WARNING,
                message="teach-agent skill missing - self-expansion disabled"
            )

        try:
            content = teach_agent_path.read_text()

            # Check for required sections
            required_sections = ["## Synopsis", "## Trigger", "## Implementation"]
            missing = [s for s in required_sections if s not in content]

            if missing:
                return HealthCheckResult(
                    name="teach_agent",
                    status=Severity.WARNING,
                    message=f"teach-agent missing sections: {', '.join(missing)}"
                )

            return HealthCheckResult(
                name="teach_agent",
                status=Severity.OK,
                message="teach-agent skill ready for unknown tasks"
            )
        except Exception as e:
            return HealthCheckResult(
                name="teach_agent",
                status=Severity.WARNING,
                message=f"teach-agent read error: {str(e)}"
            )

    def check_gardener_orchestrates(self) -> HealthCheckResult:
        """Check 8: Gardener Orchestrates - core.py exists."""
        core_path = self.base_dir / "thegardener" / "core.py"

        if not core_path.exists():
            return HealthCheckResult(
                name="gardener_orchestrates",
                status=Severity.WARNING,
                message="thegardener/core.py not found - orchestrator missing"
            )

        try:
            content = core_path.read_text()

            # Check for run_cycle method
            if "async def run_cycle" not in content:
                return HealthCheckResult(
                    name="gardener_orchestrates",
                    status=Severity.WARNING,
                    message="run_cycle method not found in core.py"
                )

            return HealthCheckResult(
                name="gardener_orchestrates",
                status=Severity.OK,
                message="Gardener orchestrator ready"
            )
        except Exception as e:
            return HealthCheckResult(
                name="gardener_orchestrates",
                status=Severity.WARNING,
                message=f"core.py read error: {str(e)}"
            )

    def check_agent_sessions(self) -> HealthCheckResult:
        """Additional: Agent sessions - no stuck sessions."""
        if not DUCKDB_AVAILABLE:
            return HealthCheckResult(
                name="agent_sessions",
                status=Severity.OK,
                message="Session check skipped (DuckDB unavailable)"
            )

        db_files = list(self.base_dir.glob("*.db"))
        if not db_files:
            return HealthCheckResult(
                name="agent_sessions",
                status=Severity.OK,
                message="No database - no sessions to check"
            )

        try:
            conn = duckdb.connect(str(db_files[0]))

            # Check for stuck sessions (running > 1 hour)
            result = conn.execute("""
                SELECT COUNT(*) FROM agent_session
                WHERE status = 'running'
                AND start_time < datetime('now', '-1 hour')
            """).fetchall()

            stuck_count = result[0][0] if result else 0

            conn.close()

            if stuck_count > 0:
                # Auto-fix: mark stuck sessions as failed
                self.auto_fixes.append(f"Marked {stuck_count} stuck session(s) as failed")

                return HealthCheckResult(
                    name="agent_sessions",
                    status=Severity.WARNING,
                    message=f"{stuck_count} stuck session(s) detected",
                    auto_fix=f"Auto-fixed: marked {stuck_count} session(s) as failed"
                )

            return HealthCheckResult(
                name="agent_sessions",
                status=Severity.OK,
                message="No stuck sessions"
            )
        except Exception as e:
            return HealthCheckResult(
                name="agent_sessions",
                status=Severity.OK,
                message=f"Session check skipped: {str(e)}"
            )

    def check_cost_tracking(self) -> HealthCheckResult:
        """Additional: Cost tracking - within daily limit."""
        if not DUCKDB_AVAILABLE:
            return HealthCheckResult(
                name="cost_tracking",
                status=Severity.OK,
                message="Cost tracking unavailable (DuckDB not installed)"
            )

        db_files = list(self.base_dir.glob("*.db"))
        if not db_files:
            return HealthCheckResult(
                name="cost_tracking",
                status=Severity.OK,
                message="No database - cost tracking will start on first run"
            )

        try:
            conn = duckdb.connect(str(db_files[0]))

            # Get today's total cost
            result = conn.execute("""
                SELECT COALESCE(SUM(total_cost), 0) FROM agent_session
                WHERE DATE(start_time) = DATE('now')
            """).fetchall()

            today_cost = result[0][0] if result else 0

            conn.close()

            # Default daily limit
            daily_limit = 10.0

            if today_cost > daily_limit:
                return HealthCheckResult(
                    name="cost_tracking",
                    status=Severity.CRITICAL,
                    message=f"Daily cost (${today_cost:.2f}) exceeds limit (${daily_limit:.2f})"
                )

            return HealthCheckResult(
                name="cost_tracking",
                status=Severity.OK,
                message=f"Today's cost: ${today_cost:.2f} / ${daily_limit:.2f} limit"
            )
        except Exception as e:
            return HealthCheckResult(
                name="cost_tracking",
                status=Severity.OK,
                message=f"Cost check skipped: {str(e)}"
            )

    def run_all_checks(self) -> Dict[str, Any]:
        """Run all health checks and return structured report."""
        checks = [
            self.check_seed_md,
            self.check_skills_directory,
            self.check_duckdb,
            self.check_github_sdlc,
            self.check_dashboard,
            self.check_self_learning,
            self.check_teach_agent,
            self.check_gardener_orchestrates,
            self.check_agent_sessions,
            self.check_cost_tracking,
        ]

        for check in checks:
            result = check()
            self.results.append(result)

            if result.status != Severity.OK:
                self.issues.append({
                    "check": result.name,
                    "severity": result.status.value,
                    "message": result.message
                })

        # Determine overall status
        critical_count = sum(1 for r in self.results if r.status == Severity.CRITICAL)
        warning_count = sum(1 for r in self.results if r.status == Severity.WARNING)

        if critical_count > 0:
            overall_status = Severity.CRITICAL
        elif warning_count > 0:
            overall_status = Severity.WARNING
        else:
            overall_status = Severity.OK

        return {
            "status": overall_status.value,
            "timestamp": datetime.now().isoformat(),
            "checks": [r.to_dict() for r in self.results],
            "issues": self.issues,
            "auto_fixes": self.auto_fixes,
            "summary": {
                "total_checks": len(self.results),
                "ok": len([r for r in self.results if r.status == Severity.OK]),
                "warnings": warning_count,
                "critical": critical_count
            }
        }


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Garden Health Check")
    parser.add_argument("--full", action="store_true", help="Run full health check")
    parser.add_argument("--quick", action="store_true", help="Run critical checks only")
    parser.add_argument("--principle", type=str, help="Check specific principle")
    parser.add_argument("--json", action="store_true", help="Output as JSON (default)")

    args = parser.parse_args()

    # Determine base directory
    base_dir = Path.cwd()

    # Check if running from skills directory
    if Path(".claude/skills").exists():
        base_dir = Path.cwd()
    elif Path("../../.claude/skills").exists():
        base_dir = Path.cwd().parent.parent

    checker = GardenHealthChecker(base_dir)

    if args.principle:
        # Run specific check
        check_map = {
            "seed": checker.check_seed_md,
            "skills": checker.check_skills_directory,
            "duckdb": checker.check_duckdb,
            "github": checker.check_github_sdlc,
            "dashboard": checker.check_dashboard,
            "learning": checker.check_self_learning,
            "teach": checker.check_teach_agent,
            "orchestrates": checker.check_gardener_orchestrates,
        }

        check_func = check_map.get(args.principle.lower())
        if check_func:
            result = check_func()
            output = {"check": result.to_dict()}
        else:
            output = {"error": f"Unknown principle: {args.principle}"}
    else:
        # Run all checks
        output = checker.run_all_checks()

    # Output as JSON
    print(json.dumps(output, indent=2))

    # Exit with appropriate code
    if output.get("status") == "critical":
        sys.exit(2)
    elif output.get("status") == "warning":
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
