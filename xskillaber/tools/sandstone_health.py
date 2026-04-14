"""
SandstoneHealthTool - Tool to verify Sandstone session management health (Task P2-1).
"""

from typing import Any, TYPE_CHECKING
from loguru import logger

from .base import Tool

if TYPE_CHECKING:
    from senbot.session.sandstone_manager import SandstoneSessionManager


class SandstoneHealthTool(Tool):
    """
    Tool to verify Sandstone session management health.

    This tool checks:
    - Glain DB connectivity
    - Vector index status
    - Cache status
    - Session limits and activity
    """

    @property
    def name(self) -> str:
        return "sandstone_health"

    @property
    def description(self) -> str:
        return (
            "Verify Sandstone session management health. "
            "Checks Glain DB connectivity, vector index status, and session activity. "
            "Use this to diagnose issues with conversation persistence and long-term memory."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "verbose": {
                    "type": "boolean",
                    "default": False,
                    "description": "Whether to return detailed health information",
                }
            },
            "required": [],
        }

    def __init__(self, sandstone_manager: "SandstoneSessionManager | None" = None):
        """
        Initialize SandstoneHealthTool.

        Args:
            sandstone_manager: SandstoneSessionManager instance
        """
        self.sandstone_manager = sandstone_manager
        logger.debug("SandstoneHealthTool initialized")

    async def execute(self, verbose: bool = False, **kwargs: Any) -> str:
        """Execute the Sandstone health check."""
        if not self.sandstone_manager:
            return "Error: Sandstone manager not initialized"

        try:
            if verbose:
                status = await self.sandstone_manager.get_sandstone_status()
            else:
                status = await self.sandstone_manager.verify_sandstone_health()

            # Format the output
            lines = ["### Sandstone Health Report ###"]

            if status.get("status") == "ok":
                lines.append("✅ Overall Status: OK")
            else:
                lines.append(f"❌ Overall Status: {status.get('status', 'Unknown')}")

            if "health" in status:
                health = status["health"]
                glain_ok = health.get("glain_ok", False)
                lines.append(f"{'✅' if glain_ok else '❌'} Glain DB: {'Connected' if glain_ok else 'Disconnected'}")

                index_ok = health.get("index_ok", False)
                lines.append(f"{'✅' if index_ok else '❌'} Vector Index: {'Ready' if index_ok else 'Error/Missing'}")

                if "error" in health and health["error"]:
                    lines.append(f"⚠️ Error: {health['error']}")

            if verbose:
                lines.append("\n**Details:**")
                if "config" in status:
                    conf = status["config"]
                    lines.append(f"- Workspace: {conf.get('workspace')}")
                    lines.append(f"- Glain DB: {conf.get('glain_db')}")

                if "stats" in status:
                    stats = status["stats"]
                    lines.append(f"- Active Sessions: {stats.get('active_sessions', 0)}")
                    lines.append(f"- Cached Sessions: {stats.get('cached_sessions', 0)}")

            return "\n".join(lines)

        except Exception as e:
            logger.error(f"SandstoneHealthTool error: {e}")
            return f"Error performing health check: {str(e)}"
