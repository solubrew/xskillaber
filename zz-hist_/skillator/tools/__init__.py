"""Tools module for xskillaber."""

from xskillaber.tools.base import Tool, FunctionTool
from xskillaber.tools.registry import ToolRegistry
from xskillaber.tools.mcp import MCPToolWrapper, connect_mcp_servers, MCPServerConfig
from xskillaber.tools.web import MinimaxSearchTool, ZaiSearchTool, ZaiWebFetchTool
from xskillaber.tools.shadow import ShadowTool, ShadowResult, ShadowRule, get_shadow_tool, reset_shadow_tool

__all__ = [
    "Tool",
    "FunctionTool",
    "ToolRegistry",
    "MCPToolWrapper",
    "connect_mcp_servers",
    "MCPServerConfig",
    "MinimaxSearchTool",
    "ZaiSearchTool",
    "ZaiWebFetchTool",
    "ShadowTool",
    "ShadowResult",
    "ShadowRule",
    "get_shadow_tool",
    "reset_shadow_tool",
]
