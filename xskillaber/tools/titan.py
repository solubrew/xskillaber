"""
Titan Tool - Container Management for senbot.

Provides Docker container lifecycle management (start, stop, restart, etc.)
and container inspection capabilities.

Integration:
    Uses Titan's Container class for Docker operations.
    All blocking operations are wrapped in asyncio.to_thread().

Usage:
    tool = TitanTool()
    result = await tool.execute(action="list")
    result = await tool.execute(action="start", container_name="ollama")
"""

import asyncio
import json
from typing import Any, Optional

from xskillaber.tools.base import Tool


class TitanTool(Tool):
    """Tool for managing Docker containers via Titan.

    Provides a unified interface for container lifecycle management
    including create, start, stop, restart, remove, logs, inspect,
    stats, and exec operations.

    Attributes:
        name: Tool identifier ("titan")
        description: Human-readable description

    Example:
        >>> tool = TitanTool()
        >>> await tool.execute(action="list")
        'Running: [ollama, postgres]\\nAll: [ollama, postgres, redis]'
    """

    @property
    def name(self) -> str:
        """Return tool name."""
        return "titan"

    @property
    def description(self) -> str:
        """Return tool description."""
        return (
            "Manage Docker containers: start, stop, restart, remove, list, "
            "inspect, get logs, and execute commands in containers. "
            "Requires Titan to be installed in the Python environment."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        """Return JSON schema for tool parameters."""
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list",
                        "start",
                        "stop",
                        "restart",
                        "remove",
                        "logs",
                        "inspect",
                        "stats",
                        "exists",
                        "is_running",
                        "create",
                        "exec",
                    ],
                    "description": "Container action to perform",
                },
                "container_name": {
                    "type": "string",
                    "description": "Name of the container",
                },
                "image": {
                    "type": "string",
                    "description": "Docker image for create action",
                },
                "command": {
                    "type": "string",
                    "description": "Command to execute (for exec action)",
                },
                "detach": {
                    "type": "boolean",
                    "default": False,
                    "description": "Run container in detached mode",
                },
                "force": {
                    "type": "boolean",
                    "default": False,
                    "description": "Force action (for remove)",
                },
                "tail": {
                    "type": "integer",
                    "default": 100,
                    "description": "Number of log lines to retrieve",
                },
                "timeout": {
                    "type": "integer",
                    "default": 10,
                    "description": "Timeout for stop/restart",
                },
            },
            "required": ["action"],
        }

    def _import_titan(self) -> Any:
        """Import Titan Container class.

        Returns:
            Container class from titan.containers

        Raises:
            ImportError: If Titan is not installed
        """
        try:
            from titan.containers import Container

            return Container
        except ImportError:
            raise ImportError(
                "Titan not installed. Install with: pip install morg-titan"
            )

    def _list_containers(
        self, container_class: Any, all_containers: bool = False
    ) -> list[str]:
        """List containers (blocking call).

        Args:
            container_class: Titan Container class
            all_containers: Include stopped containers

        Returns:
            List of container names
        """
        containers = container_class.listContainers(all=all_containers)
        return [c.name for c in containers]

    async def execute(
        self,
        action: str,
        container_name: Optional[str] = None,
        image: Optional[str] = None,
        command: Optional[str] = None,
        detach: bool = False,
        force: bool = False,
        tail: int = 100,
        timeout: int = 10,
        **kwargs,
    ) -> str:
        """Execute Titan container action.

        Args:
            action: Action to perform (list, start, stop, etc.)
            container_name: Name of container (required for most actions)
            image: Docker image (required for create)
            command: Command to execute (required for exec)
            detach: Run in detached mode (for create)
            force: Force action (for remove)
            tail: Number of log lines (for logs)
            timeout: Timeout in seconds (for stop/restart)

        Returns:
            Result string from the operation

        Raises:
            ImportError: If Titan is not installed
            ValueError: If required parameters are missing
            RuntimeError: If the operation fails
        """
        Container = self._import_titan()

        # Actions that don't require container_name
        if action == "list":
            all_containers = await asyncio.to_thread(
                self._list_containers, Container, all_containers=False
            )
            running = await asyncio.to_thread(
                self._list_containers, Container, all_containers=True
            )
            return f"Running: {all_containers}\nAll: {running}"

        # Validate container_name for other actions
        if not container_name:
            raise ValueError(f"container_name required for action: {action}")

        # Create container instance
        container = Container(name=container_name)

        # Execute action with proper async wrapping
        if action == "exists":
            result = await asyncio.to_thread(container.exists)
            return str(result)

        if action == "is_running":
            result = await asyncio.to_thread(container.is_running)
            return str(result)

        if action == "start":
            result = await asyncio.to_thread(container.start)
            return f"Started: {result}"

        if action == "stop":
            result = await asyncio.to_thread(container.stop, timeout=timeout)
            return f"Stopped: {result}"

        if action == "restart":
            result = await asyncio.to_thread(container.restart, timeout=timeout)
            return f"Restarted: {result}"

        if action == "remove":
            result = await asyncio.to_thread(container.remove, force=force)
            return f"Removed: {result}"

        if action == "logs":
            result = await asyncio.to_thread(container.logs, tail=tail)
            return result or "No logs available"

        if action == "inspect":
            result = await asyncio.to_thread(container.inspect)
            return json.dumps(result, indent=2)

        if action == "stats":
            result = await asyncio.to_thread(container.stats, stream=False)
            return json.dumps(result, indent=2)

        if action == "create":
            if not image:
                raise ValueError("image required for create action")
            created = await asyncio.to_thread(
                Container.create,
                name=container_name,
                image=image,
                command=command,
                detach=detach,
            )
            return f"Created: {created.name if created else 'Failed'}"

        if action == "exec":
            if not command:
                raise ValueError("command required for exec action")
            result = await asyncio.to_thread(container.exec_run, command)
            if result:
                return result.output.decode("utf-8")
            return "Execution failed"

        return f"Unknown action: {action}"


async def quick_container(action: str, name: str, **kwargs) -> str:
    """Quick container operation helper.

    Convenience function for simple container operations.

    Args:
        action: Action to perform
        name: Container name
        **kwargs: Additional arguments

    Returns:
        Result string from operation
    """
    tool = TitanTool()
    return await tool.execute(action=action, container_name=name, **kwargs)
