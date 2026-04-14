"""
Tool registry for dynamic tool management.

Provides a registry for registering, unregistering, and executing tools.
Supports both async and sync tools.
"""

from typing import Any, Callable, Optional

from skillator.tools.base import Tool, FunctionTool
from skillator.config import ConfigLoader, get_config


class ToolRegistry:
    """
    Registry for agent tools.
    
    Allows dynamic registration and execution of tools.
    Supports both async Tool implementations and FunctionTool wrappers.
    """
    
    def __init__(self, config_path: Optional[str] = None):
        """Initialize the tool registry.
        
        Args:
            config_path: Optional path to config.yaml for tool permissions/active status.
        """
        self._tools: dict[str, Tool] = {}
        self._config = ConfigLoader(config_path) if config_path else get_config(config_path)
        self._config.load()
    
    def register(self, tool: Tool) -> None:
        """
        Register a tool.
        
        Args:
            tool: Tool instance to register.
        """
        # Check if tool is active in config
        if not self._config.is_tool_active(tool.name):
            # Tool is disabled - skip registration but don't error
            return
            
        self._tools[tool.name] = tool
    
    def register_function(
        self, 
        func: Callable, 
        name: Optional[str] = None, 
        description: Optional[str] = None,
        parameter_schema: Optional[dict[str, Any]] = None
    ) -> FunctionTool:
        """
        Register a Python function as a tool.
        
        Args:
            func: The Python function to wrap as a tool.
            name: Optional tool name.
            description: Optional description.
            parameter_schema: Optional custom JSON schema.
            
        Returns:
            The created FunctionTool instance.
        """
        tool = FunctionTool(func, name, description, parameter_schema)
        self.register(tool)
        return tool
    
    def unregister(self, name: str) -> None:
        """
        Unregister a tool by name.
        
        Args:
            name: Tool name to unregister.
        """
        self._tools.pop(name, None)
    
    def get(self, name: str) -> Optional[Tool]:
        """
        Get a tool by name.
        
        Args:
            name: Tool name.
            
        Returns:
            Tool instance or None if not found.
        """
        return self._tools.get(name)
    
    def has(self, name: str) -> bool:
        """
        Check if a tool is registered.
        
        Args:
            name: Tool name.
            
        Returns:
            True if tool is registered.
        """
        return name in self._tools
    
    def get_definitions(self) -> list[dict[str, Any]]:
        """
        Get all tool definitions in OpenAI function calling format.
        
        Returns:
            List of tool schema definitions.
        """
        return [tool.to_schema() for tool in self._tools.values()]
    
    async def execute(self, name: str, params: dict[str, Any]) -> str:
        """
        Execute a tool by name with given parameters.
        
        Args:
            name: Tool name.
            params: Tool parameters.
            
        Returns:
            Tool execution result as string.
            
        Raises:
            KeyError: If tool not found.
        """
        tool = self._tools.get(name)
        if not tool:
            return f"Error: Tool '{name}' not found"

        try:
            errors = tool.validate_params(params)
            if errors:
                return f"Error: Invalid parameters for tool '{name}': " + "; ".join(errors)
            return await tool.execute(**params)
        except Exception as e:
            return f"Error executing {name}: {str(e)}"
    
    @property
    def tool_names(self) -> list[str]:
        """Get list of registered tool names."""
        return list(self._tools.keys())
    
    def __len__(self) -> int:
        return len(self._tools)
    
    def __contains__(self, name: str) -> bool:
        return name in self._tools
