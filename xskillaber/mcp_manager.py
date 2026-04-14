"""MCP server connection management."""


from contextlib import AsyncExitStack
from typing import TYPE_CHECKING, Any

from loguru import logger

# Import ToolRegistry at runtime for runtime type checking
try:
    from senbot.agent.tools.registry import ToolRegistry
except ImportError:
    ToolRegistry = Any


class MCPConnectionManager:
    """
    Manages MCP server connections.
    
    Handles:
    - Lazy connection establishment
    - Connection lifecycle
    - Reconnection on failure
    """

    def __init__(self, mcp_servers: dict | None = None):
        self._mcp_servers = mcp_servers or {}
        self._mcp_stack: AsyncExitStack | None = None
        self._mcp_connected = False
        self._mcp_connecting = False

    @property
    def is_connected(self) -> bool:
        """Check if MCP servers are connected."""
        return self._mcp_connected

    @property
    def has_servers(self) -> bool:
        """Check if any MCP servers are configured."""
        return bool(self._mcp_servers)

    async def connect(self, tools: ToolRegistry) -> bool:
        """
        Connect to configured MCP servers (one-time, lazy).
        
        Returns True if connected successfully or already connected.
        """
        if self._mcp_connected or self._mcp_connecting or not self._mcp_servers:
            return self._mcp_connected
            
        self._mcp_connecting = True
        from senbot.agent.tools.mcp import connect_mcp_servers

        try:
            self._mcp_stack = AsyncExitStack()
            await self._mcp_stack.__aenter__()
            await connect_mcp_servers(self._mcp_servers, tools, self._mcp_stack)
            self._mcp_connected = True
            logger.info("MCP servers connected: {}", list(self._mcp_servers.keys()))
            return True
        except Exception as e:
            logger.error("Failed to connect MCP servers (will retry next message): {}", e)
            if self._mcp_stack:
                try:
                    await self._mcp_stack.aclose()
                except OSError:
                    pass
                self._mcp_stack = None
            return False
        finally:
            self._mcp_connecting = False

    async def disconnect(self) -> None:
        """Close MCP connections."""
        if self._mcp_stack:
            try:
                await self._mcp_stack.aclose()
            except (RuntimeError, BaseExceptionGroup):
                pass
            self._mcp_stack = None
        self._mcp_connected = False
        logger.info("MCP servers disconnected")
