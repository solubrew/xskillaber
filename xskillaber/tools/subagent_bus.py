"""SubagentBus management tools for ZMQ-based subagent interaction."""

from typing import Any, TYPE_CHECKING
from loguru import logger

from senbot.agent.tools.base import Tool

if TYPE_CHECKING:
    from senbot.agent.zmq_integration import ZMQManager


class SubagentStatusTool(Tool):
    """
    Tool to get SubagentBus status and health information.
    
    Returns:
        Dict with running status, socket health, subagent counts, and task counts
    """
    
    def __init__(self, zmq_manager: "ZMQManager | None" = None):
        self._zmq_manager = zmq_manager
    
    def set_zmq_manager(self, zmq_manager: "ZMQManager") -> None:
        """Set the ZMQ manager (for lazy initialization)."""
        self._zmq_manager = zmq_manager
    
    @property
    def name(self) -> str:
        return "subagent_status"
    
    @property
    def description(self) -> str:
        return (
            "Get the status and health of the SubagentBus. "
            "Returns information about running status, socket health, "
            "active subagents, pending/completed tasks, and port bindings."
        )
    
    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {},
            "required": [],
        }
    
    async def execute(self, **kwargs: Any) -> str:
        """Get SubagentBus status."""
        if not self._zmq_manager or not self._zmq_manager.enabled:
            return "SubagentBus is not enabled or not available."

        status = self._zmq_manager.get_subagent_status()
        if not status:
            return "SubagentBus is not available."

        # Check if there's an error
        if 'error' in status:
            output = [
                "## SubagentBus Status - ❌ ERROR",
                "",
                f"**Error**: {status['error']}",
                f"**Agent ID**: {status['agent_id']}",
                f"**Running**: {status['running']}",
                f"**ZMQ Enabled**: {status['enabled']}",
                "",
                "### Socket Status (Expected Configuration)",
            ]

            # Show expected ports even if SubagentBus failed to start
            if 'sockets' in status:
                for name, info in status['sockets'].items():
                    bound = "✅ Bound" if info['bound'] else "❌ Not bound"
                    output.append(f"- {name}: Port {info['port']} ({bound})")

            output.append("")
            output.append("**The SubagentBus may not be fully initialized.**")
            output.append("Check the logs for detailed error information.")

            return "\n".join(output)

        # Format status for display
        output = [
            "## SubagentBus Status",
            "",
            f"**Running**: {status['running']}",
            f"**Agent ID**: {status['agent_id']}",
            "",
            "### Socket Status",
        ]

        for name, info in status['sockets'].items():
            bound = "✅ Bound" if info['bound'] else "❌ Not bound"
            output.append(f"- {name}: Port {info['port']} ({bound})")

        output.append("")
        output.append("### Subagents")
        output.append(f"- Total: {status['subagents']['total']}")
        output.append(f"- Running: {status['subagents']['running']}")
        output.append(f"- Pending: {status['subagents']['pending']}")

        output.append("")
        output.append("### Tasks")
        output.append(f"- Total: {status['tasks']['total']}")
        output.append(f"- Pending: {status['tasks']['pending']}")
        output.append(f"- Completed: {status['tasks']['completed']}")
        output.append(f"- Failed: {status['tasks']['failed']}")

        output.append("")
        output.append(f"_Last updated: {status['timestamp']}_")

        return "\n".join(output)


class ListSubagentsTool(Tool):
    """
    Tool to list all subagents and their status.
    
    Returns:
        List of subagents with ID, name, capabilities, and status
    """
    
    def __init__(self, zmq_manager: "ZMQManager | None" = None):
        self._zmq_manager = zmq_manager
    
    def set_zmq_manager(self, zmq_manager: "ZMQManager") -> None:
        """Set the ZMQ manager (for lazy initialization)."""
        self._zmq_manager = zmq_manager
    
    @property
    def name(self) -> str:
        return "list_subagents"
    
    @property
    def description(self) -> str:
        return (
            "List all registered subagents and their status. "
            "Returns subagent IDs, names, capabilities, and current status."
        )
    
    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "filter_status": {
                    "type": "string",
                    "description": "Optional filter by status: pending, running, completed, failed, stopped",
                    "enum": ["pending", "running", "completed", "failed", "stopped"],
                },
            },
            "required": [],
        }
    
    async def execute(self, filter_status: str | None = None, **kwargs: Any) -> str:
        """List subagents with optional status filter."""
        if not self._zmq_manager or not self._zmq_manager.enabled:
            return "SubagentBus is not enabled or not available."
        
        from ogma.protocols.subagent_bus import SubagentStatus
        
        subagents = self._zmq_manager.list_subagents()
        
        # Filter by status if requested
        if filter_status:
            try:
                status_enum = SubagentStatus(filter_status)
                subagents = [s for s in subagents if s.status == status_enum]
            except ValueError:
                return f"Invalid status filter: {filter_status}. Valid values: pending, running, completed, failed, stopped"
        
        if not subagents:
            if filter_status:
                return f"No subagents found with status '{filter_status}'."
            return "No subagents registered."
        
        # Format output
        output = [f"## Subagents ({len(subagents)} total)", ""]
        
        for subagent in subagents:
            output.append(f"### {subagent.name}")
            output.append(f"- **ID**: {subagent.id}")
            output.append(f"- **Status**: {subagent.status.value}")
            output.append(f"- **Capabilities**: {', '.join(subagent.capabilities)}")
            output.append(f"- **Created**: {subagent.created_at}")
            if subagent.started_at:
                output.append(f"- **Started**: {subagent.started_at}")
            if subagent.stopped_at:
                output.append(f"- **Stopped**: {subagent.stopped_at}")
            output.append("")
        
        return "\n".join(output)


class KillSubagentTool(Tool):
    """
    Tool to stop/kill a subagent.

    Args:
        subagent_id: The ID of the subagent to stop

    Returns:
        Success message or error
    """

    def __init__(self, zmq_manager: "ZMQManager | None" = None):
        self._zmq_manager = zmq_manager

    def set_zmq_manager(self, zmq_manager: "ZMQManager") -> None:
        """Set the ZMQ manager (for lazy initialization)."""
        self._zmq_manager = zmq_manager

    @property
    def name(self) -> str:
        return "kill_subagent"

    @property
    def description(self) -> str:
        return (
            "Stop/kill a running subagent by its ID. "
            "Use 'list_subagents' to see available subagent IDs."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "subagent_id": {
                    "type": "string",
                    "description": "The ID of the subagent to stop",
                },
            },
            "required": ["subagent_id"],
        }

    async def execute(self, subagent_id: str, **kwargs: Any) -> str:
        """Kill a subagent."""
        if not self._zmq_manager or not self._zmq_manager.enabled:
            return "SubagentBus is not enabled or not available."

        if not subagent_id:
            return "Error: subagent_id is required."

        # Find subagent to show confirmation
        subagents = self._zmq_manager.list_subagents()
        target = None
        for s in subagents:
            if s.id == subagent_id or s.id.startswith(subagent_id):
                target = s
                break

        if not target:
            return f"Subagent with ID '{subagent_id}' not found."

        # Stop the subagent
        success = self._zmq_manager.kill_subagent(subagent_id)

        if success:
            logger.info(f"Killed subagent {target.name} (ID: {target.id})")
            return f"✅ Subagent '{target.name}' (ID: {target.id}) has been stopped."
        else:
            return f"❌ Failed to stop subagent '{target.name}' (ID: {target.id})."


class SubagentCompletionTool(Tool):
    """
    Tool to get summary of recently completed subagents.

    Returns:
        Formatted summary of completed subagents with status, task IDs, and timestamps
    """

    def __init__(self, zmq_manager: "ZMQManager | None" = None):
        self._zmq_manager = zmq_manager

    def set_zmq_manager(self, zmq_manager: "ZMQManager") -> None:
        """Set the ZMQ manager (for lazy initialization)."""
        self._zmq_manager = zmq_manager

    @property
    def name(self) -> str:
        return "subagent_completion_summary"

    @property
    def description(self) -> str:
        return (
            "Get a summary of recently completed subagents. "
            "Shows task labels, completion status, task IDs, and timestamps."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {},
            "required": [],
        }

    async def execute(self, **kwargs: Any) -> str:
        """Get subagent completion summary."""
        if not self._zmq_manager or not self._zmq_manager.enabled:
            return "SubagentBus is not enabled or not available."

        return self._zmq_manager.get_subagent_completion_summary()
