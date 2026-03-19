"""
Output channels for TheGardener.

Outputs publish work products to external channels like GitHub Pages, RSS, or other platforms.
"""

from abc import ABC, abstractmethod
from typing import AsyncGenerator, Optional
from pathlib import Path
import subprocess
import logging

logger = logging.getLogger("thegardener.outputs")


class Output(ABC):
    """Base class for output channels."""

    @abstractmethod
    async def publish(self, content: str, metadata: dict) -> str:
        """Publish content, return URL."""
        pass


class GitHubPagesOutput(Output):
    """
    GitHub Pages output - publishes to gh-pages branch.

    Commits documentation files to the docs/ directory in the repository.
    """

    def __init__(
        self,
        branch: str = "gh-pages",
        docs_dir: str = "docs",
    ):
        self.branch = branch
        self.docs_dir = Path(docs_dir)
        self.docs_dir.mkdir(parents=True, exist_ok=True)

    async def publish(self, content: str, metadata: dict) -> str:
        """Publish content to GitHub Pages."""
        path = metadata.get("path", "index.md")
        full_path = self.docs_dir / path

        # Create parent directories
        full_path.parent.mkdir(parents=True, exist_ok=True)

        # Write content
        full_path.write_text(content)

        # Commit and push
        try:
            subprocess.run(["git", "add", str(full_path)], check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", f"Publish: {metadata.get('title', path)}"],
                check=True,
                capture_output=True,
            )
            subprocess.run(["git", "push", "origin", self.branch], check=True, capture_output=True)

            url = f"https://github.com/{self._get_repo()}/blob/{self.branch}/{path}"
            logger.info(f"Published to GitHub Pages: {url}")
            return url

        except subprocess.CalledProcessError as e:
            logger.error(f"Failed to publish to GitHub Pages: {e}")
            raise RuntimeError(f"GitHub Pages publish failed: {e.stderr.decode()}")

    def _get_repo(self) -> str:
        """Get repo name from git remote."""
        try:
            result = subprocess.run(
                ["git", "config", "--get", "remote.origin.url"],
                capture_output=True,
                text=True,
                check=True,
            )
            url = result.stdout.strip()
            # Parse owner/repo from URL
            if url.startswith("https://github.com/"):
                return url.replace("https://github.com/", "").replace(".git", "")
            elif url.startswith("git@github.com:"):
                return url.replace("git@github.com:", "").replace(".git", "")
            return "unknown/repo"
        except subprocess.CalledProcessError:
            return "unknown/repo"


class DailyBlogOutput(Output):
    """
    Daily blog output - appends to daily blog file.

    Maintains a chronological log of daily work summaries.
    """

    def __init__(self, blog_dir: str = "blog"):
        self.blog_dir = Path(blog_dir)
        self.blog_dir.mkdir(parents=True, exist_ok=True)

    async def publish(self, content: str, metadata: dict) -> str:
        """Append content to daily blog."""
        from datetime import datetime

        date = metadata.get("date", datetime.now().strftime("%Y-%m-%d"))
        blog_file = self.blog_dir / f"{date}.md"

        # Append to blog file
        with open(blog_file, "a") as f:
            f.write(f"\n\n---\n\n{content}\n")

        url = f"{blog_file}"
        logger.info(f"Appended to daily blog: {url}")
        return url


class ConsoleOutput(Output):
    """
    Console output - prints to stdout.

    Useful for debugging and development.
    """

    async def publish(self, content: str, metadata: dict) -> str:
        """Print content to console."""
        print("=" * 80)
        print(f"Output: {metadata.get('title', 'Untitled')}")
        print("=" * 80)
        print(content)
        print("=" * 80)
        return "console://output"
