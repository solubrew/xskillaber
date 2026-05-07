"""MCP client: connects to MCP servers and wraps their tools as native tools."""

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
"""
---
<(META)>:
	docid:
	name:
	description: >
	version: 0.0.0.0.0.0
	authority: filesystem
	security: seclvl2
	<(WT)>: -32
"""
# -*- coding: utf-8 -*
# ======================================Standard Library Modules======================================================||
from os.path import abspath, dirname, join
import datetime as dt
import asyncio
from contextlib import AsyncExitStack
from typing import Any

# ======================================3rd Party Library Modules=====================================================||
import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp import types
from mcp.client.streamable_http import streamable_http_client

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor import kahndor
from kahndor.logma import Logma
from xskillaber.tools.base import Tool
from xskillaber.tools.registry import ToolRegistry
from contextlib import AsyncExitStack

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
PXCFG = join(here, "_data_", "mcp.yaml")


class MCPManager:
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
        from xskillaber.mcp.mcp import connect_mcp_servers

        try:
            self._mcp_stack = AsyncExitStack()
            await self._mcp_stack.__aenter__()
            await connect_mcp_servers(self._mcp_servers, tools, self._mcp_stack)
            self._mcp_connected = True
            logma.info(f"MCP servers connected: {list(self._mcp_servers.keys())}")
            return True
        except Exception as e:
            logma.error("Failed to connect MCP servers (will retry next message): {}", e)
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
        logma.info("MCP servers disconnected")


class MCPToolWrapper(Tool):
    """Wraps a single MCP server tool as a Tool."""

    def __init__(self, session, server_name: str, tool_def, tool_timeout: int = 180):
        self._session = session
        self._original_name = tool_def.name
        self._name = f"mcp_{server_name}_{tool_def.name}"
        self._description = tool_def.description or tool_def.name
        self._parameters = tool_def.inputSchema or {"type": "object", "properties": {}}
        self._tool_timeout = tool_timeout

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return self._description

    @property
    def parameters(self) -> dict[str, Any]:
        return self._parameters

    async def execute(self, **kwargs: Any) -> str:

        try:
            result = await asyncio.wait_for(
                self._session.call_tool(self._original_name, arguments=kwargs),
                timeout=self._tool_timeout,
            )
        except asyncio.TimeoutError:
            logma.warning("MCP tool '{}' timed out after {}s", self._name, self._tool_timeout)
            return f"(MCP tool call timed out after {self._tool_timeout}s)"
        except asyncio.CancelledError:
            logma.warning("MCP tool '{}' was cancelled", self._name)
            return f"(MCP tool call was cancelled)"
        parts = []
        for block in result.content:
            if isinstance(block, types.TextContent):
                parts.append(block.text)
            else:
                parts.append(str(block))
        return "\n".join(parts) or "(no output)"


async def connect_mcp_servers(mcp_servers: dict, registry: ToolRegistry, stack: AsyncExitStack) -> None:
    """Connect to configured MCP servers and register their tools."""

    for name, cfg in mcp_servers.items():
        try:
            if cfg.command:
                params = StdioServerParameters(command=cfg.command, args=cfg.args, env=cfg.env or None)
                read, write = await stack.enter_async_context(stdio_client(params))
            elif cfg.url:
                if cfg.headers:
                    http_client = await stack.enter_async_context(
                        httpx.AsyncClient(headers=cfg.headers, follow_redirects=True)
                    )
                    read, write, _ = await stack.enter_async_context(
                        streamable_http_client(cfg.url, http_client=http_client)
                    )
                else:
                    read, write, _ = await stack.enter_async_context(streamable_http_client(cfg.url))
            else:
                logma.warning("MCP server '{}': no command or url configured, skipping", name)
                continue
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            tools = await session.list_tools()
            for tool_def in tools.tools:
                wrapper = MCPToolWrapper(session, name, tool_def, tool_timeout=cfg.tool_timeout)
                registry.register(wrapper)
                logma.debug("MCP: registered tool '{}' from server '{}'", wrapper.name, name)
            logma.info("MCP server '{}': connected, {} tools registered", name, len(tools.tools))
        except Exception as e:
            logma.error("MCP server '{}': failed to connect: {}", name, e)


class MCPServerConfig:
    """MCP server connection configuration (stdio or HTTP)."""

    def __init__(
        self,
        command: str = "",
        args: list[str] = None,
        env: dict[str, str] = None,
        url: str = "",
        headers: dict[str, str] = None,
        tool_timeout: int = 30,
    ):
        self.command = command
        self.args = args or []
        self.env = env or {}
        self.url = url
        self.headers = headers or {}
        self.tool_timeout = tool_timeout


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
