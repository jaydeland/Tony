"""
TheGardener - Main Entry Point

Usage:
    from thegardener import AgentHarness, TheGardener

    # Create harness with shared memory
    harness = AgentHarness()

    # Create TheGardener orchestrator
    gardener = harness.create_gardener()

    # Or get an agent from a skill
    gsd_agent = harness.get_or_create_agent("gsd-2")
    result = gsd_agent("Fix issue #42")

    # Run TheGardener loop
    await gardener.run()

    # Shutdown
    harness.shutdown()
"""

from thegardener.core import (
    TheGardener,
    Signal,
    SignalSource,
    SignalType,
    ActionResult,
    TaskClassifier,
    SkillLoader,
)
from thegardener.agent import (
    AgentWithMemory,
    AgentConfig,
    MemoryType,
)
from thegardener.harness import (
    AgentHarness,
    HarnessConfig,
    ConfigLoader,
    SkillLoader,
)
from thegardener.inputs import (
    InputSource,
    GitHubInput,
    WhatsAppInput,
    CLIInput,
)
from thegardener.outputs import (
    Output,
    GitHubPagesOutput,
    DailyBlogOutput,
    ConsoleOutput,
)

# Dashboard is core but optional - only import if FastAPI is installed
try:
    from thegardener.dashboard.api import DashboardAPI
    _DASHBOARD_AVAILABLE = True
except ImportError:
    DashboardAPI = None
    _DASHBOARD_AVAILABLE = False

__all__ = [
    # Core
    "TheGardener",
    "Signal",
    "SignalSource",
    "SignalType",
    "ActionResult",
    "TaskClassifier",
    "SkillLoader",
    # Agent with Memory
    "AgentWithMemory",
    "AgentConfig",
    "MemoryType",
    # Harness
    "AgentHarness",
    "HarnessConfig",
    "ConfigLoader",
    # Inputs
    "InputSource",
    "GitHubInput",
    "WhatsAppInput",
    "CLIInput",
    # Outputs
    "Output",
    "GitHubPagesOutput",
    "DailyBlogOutput",
    "ConsoleOutput",
    # Dashboard (available if FastAPI installed)
    "DashboardAPI",
]
