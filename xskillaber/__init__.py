"""
Skillator - Unified Tool and Skill System for AI Agents.

This package provides:
- Tool: Abstract base class for agent tools
- FunctionTool: Create tools from Python functions
- ToolRegistry: Dynamic tool management
- SkillsLoader: Load and manage skill markdown files
"""

__version__ = "0.1.0"

from skillator.tools import Tool, FunctionTool, ShadowTool
from skillator.tools.registry import ToolRegistry
from skillator.skills import SkillsLoader

__all__ = [
    "Tool",
    "FunctionTool", 
    "ShadowTool",
    "ToolRegistry",
    "SkillsLoader",
]
