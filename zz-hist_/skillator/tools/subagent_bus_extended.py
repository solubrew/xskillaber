"""Extended SubagentBus tools including status reporting (Task #71)."""

from typing import Any, TYPE_CHECKING
from loguru import logger

from senbot.agent.tools.base import Tool

if TYPE_CHECKING:
    from senbot.agent.agent_loop import AgentLoop


class SubagentBusStatusReportTool(Tool):
    """
    Tool to get a comprehensive SubagentBus status report.

    This tool provides a detailed status report including:
    - Socket health
    - Running subagents
    - Task counts and status
    - Recent activity

    Returns:
        Formatted status report as string
    """

    def __init__(self, agent_loop: "AgentLoop | None" = None):
        self._agent_loop = agent_loop

    def set_agent_loop(self, agent_loop: "AgentLoop") -> None:
        """Set the agent loop reference (for lazy initialization)."""
        self._agent_loop = agent_loop

    @property
    def name(self) -> str:
        return "subagent_bus_status_report"

    @property
    def description(self) -> str:
        return (
            "Get a comprehensive status report for the SubagentBus system. "
            "Includes socket health, running subagents, task counts, and recent activity. "
            "Use this to monitor the ZMQ-based subagent delegation system."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {},
            "required": [],
        }

    async def execute(self, **kwargs: Any) -> str:
        """Get SubagentBus status report."""
        if not self._agent_loop:
            return "Agent loop not available."

        subagent_bus_manager = getattr(self._agent_loop, 'subagent_bus_manager', None)
        if not subagent_bus_manager:
            return "SubagentBusManager not available."

        try:
            return await subagent_bus_manager.get_status_report()
        except Exception as e:
            logger.error(f"Error generating SubagentBus status report: {e}")
            return f"Error generating status report: {str(e)}"
