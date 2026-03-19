"""
Input sources for TheGardener.
Each input source polls its platform and yields Signals.
"""

from abc import ABC, abstractmethod
from typing import AsyncGenerator
from dataclasses import dataclass, field
from datetime import datetime
import asyncio
import sys

from thegardener.core import Signal, SignalSource, SignalType


class InputSource(ABC):
    """Base class for input sources."""

    @abstractmethod
    async def poll(self) -> AsyncGenerator[Signal, None]:
        """Poll for new signals. Yield each Signal found."""
        ...

    @abstractmethod
    async def connect(self):
        """Initialize connection to the source."""
        ...

    async def disconnect(self):
        """Cleanup connection to the source."""
        pass


class GitHubInput(InputSource):
    """
    GitHub input source - polls issues and PRs.

    Uses gh CLI for GitHub operations.
    """

    def __init__(
        self,
        repo: str,
        poll_interval: int = 60,
        watch_issues: bool = True,
        watch_prs: bool = True,
    ):
        self.repo = repo
        self.poll_interval = poll_interval
        self.watch_issues = watch_issues
        self.watch_prs = watch_prs
        self._last_issue_id: int = 0
        self._last_pr_id: int = 0

    async def connect(self):
        """Verify gh CLI is authenticated."""
        import subprocess
        result = subprocess.run(
            ["gh", "auth", "status"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError("GitHub CLI not authenticated. Run: gh auth login")
        # Get initial state
        await self._update_last_ids()

    async def _update_last_ids(self):
        """Update the last seen issue/PR IDs."""
        import subprocess

        if self.watch_issues:
            result = subprocess.run(
                ["gh", "issue", "list", "--limit", "1", "--json", "number"],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0 and result.stdout.strip():
                import json
                issues = json.loads(result.stdout)
                if issues:
                    self._last_issue_id = max(self._last_issue_id, issues[0]["number"])

        if self.watch_prs:
            result = subprocess.run(
                ["gh", "pr", "list", "--limit", "1", "--json", "number"],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0 and result.stdout.strip():
                import json
                prs = json.loads(result.stdout)
                if prs:
                    self._last_pr_id = max(self._last_pr_id, prs[0]["number"])

    async def poll(self) -> AsyncGenerator[Signal, None]:
        """Poll for new issues and PRs."""
        import subprocess
        import json

        if self.watch_issues:
            result = subprocess.run(
                [
                    "gh", "issue", "list",
                    "--repo", self.repo,
                    "--limit", "50",
                    "--json", "number,title,body,labels,state",
                    "--search", f"created:>={datetime.now().isoformat()[:10]}",
                ],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0 and result.stdout.strip():
                issues = json.loads(result.stdout)
                for issue in issues:
                    if issue["number"] > self._last_issue_id:
                        self._last_issue_id = issue["number"]
                        yield Signal(
                            id=f"github-issue-{issue['number']}",
                            source=SignalSource.GITHUB,
                            type=SignalType.ISSUE,
                            content=f"Issue #{issue['number']}: {issue['title']}\n\n{issue['body'] or ''}",
                            metadata={
                                "issue_number": issue["number"],
                                "labels": [l["name"] for l in issue.get("labels", [])],
                                "state": issue["state"],
                            },
                        )

        if self.watch_prs:
            result = subprocess.run(
                [
                    "gh", "pr", "list",
                    "--repo", self.repo,
                    "--limit", "50",
                    "--json", "number,title,body,labels,state",
                ],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0 and result.stdout.strip():
                prs = json.loads(result.stdout)
                for pr in prs:
                    if pr["number"] > self._last_pr_id:
                        self._last_pr_id = pr["number"]
                        yield Signal(
                            id=f"github-pr-{pr['number']}",
                            source=SignalSource.GITHUB,
                            type=SignalType.PR,
                            content=f"PR #{pr['number']}: {pr['title']}\n\n{pr['body'] or ''}",
                            metadata={
                                "pr_number": pr["number"],
                                "labels": [l["name"] for l in pr.get("labels", [])],
                                "state": pr["state"],
                            },
                        )


class WhatsAppInput(InputSource):
    """
    WhatsApp input source - receives messages via Neonize.

    Note: Requires WhatsApp connection setup via Neonize library.
    """

    def __init__(
        self,
        poll_interval: int = 5,
        allowed_jids: list[str] = None,
    ):
        self.poll_interval = poll_interval
        self.allowed_jids = allowed_jids or []
        self._message_queue: asyncio.Queue = asyncio.Queue()
        self._client = None

    async def connect(self):
        """Initialize WhatsApp client via Neonize."""
        try:
            from neonize.aioze.client import NewAClient
            from neonize.aioze.events import MessageEv

            self._client = NewAClient("thegardener")

            @self._client.event(MessageEv)
            async def on_message(client, event):
                if event.Message.conversation:
                    sender = str(event.Message远.sender)
                    if not self.allowed_jids or sender in self.allowed_jids:
                        await self._message_queue.put(Signal(
                            id=f"whatsapp-{event.Message远.id}",
                            source=SignalSource.WHATSAPP,
                            type=SignalType.MESSAGE,
                            content=event.Message.conversation,
                            metadata={
                                "from": sender,
                                "timestamp": str(event.Message远.timestamp),
                            },
                        ))

            await self._client.connect()

        except ImportError:
            raise RuntimeError(
                "Neonize not installed. Run: pip install neonize"
            )

    async def poll(self) -> AsyncGenerator[Signal, None]:
        """Poll message queue for new WhatsApp messages."""
        while not self._message_queue.empty():
            yield await self._message_queue.get()

    async def disconnect(self):
        """Disconnect WhatsApp client."""
        if self._client:
            await self._client.disconnect()


class CLIInput(InputSource):
    """
    CLI input source - accepts commands via terminal input.
    Useful for testing or manual trigger.
    """

    def __init__(self):
        self._queue: asyncio.Queue = asyncio.Queue()
        self._running = False

    async def connect(self):
        """Start CLI input loop."""
        self._running = True

    async def poll(self) -> AsyncGenerator[Signal, None]:
        """Poll stdin for CLI input."""
        # First yield any queued items
        while not self._queue.empty():
            yield await self._queue.get()

        # Then poll stdin for new input
        try:
            loop = asyncio.get_event_loop()
            line = await loop.run_in_executor(
                None, sys.stdin.readline
            )
            if line.strip():
                yield Signal(
                    id=f"cli-{int(datetime.now().timestamp())}",
                    source=SignalSource.CLI,
                    type=SignalType.COMMAND,
                    content=line.strip(),
                )
        except Exception as e:
            # Ignore stdin errors (e.g., when not running interactively)
            pass

    def submit(self, content: str):
        """Submit a command to the CLI input source."""
        asyncio.create_task(self._queue.put(Signal(
            id=f"cli-{datetime.now().timestamp()}",
            source=SignalSource.CLI,
            type=SignalType.COMMAND,
            content=content,
        )))

    async def disconnect(self):
        self._running = False
