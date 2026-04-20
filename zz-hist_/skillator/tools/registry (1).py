"""Tool registry for dynamic tool management."""

from typing import Any, Optional

from loguru import logger

from senbot.agent.tools.base import Tool

# Try to import ShadowTool from xskillaber (optional - senbot may not have xskillaber)
try:
    from xskillaber.tools.shadow import ShadowTool

    SHADOWTOOL_AVAILABLE = True
except ImportError:
    SHADOWTOOL_AVAILABLE = False
    ShadowTool = None  # type: ignore


class ToolRegistry:
    """
    Registry for agent tools.

    Allows dynamic registration and execution of tools.
    Supports ShadowTool for command interception and modification.
    """

    def __init__(self, shadow_config: Optional[dict] = None, agent_name: str = "morg"):
        """
        Initialize ToolRegistry.

        Args:
            shadow_config: Optional dict with shadow rules for ShadowTool.
                         If provided, ShadowTool will be enabled.
            agent_name: Agent name for ShadowTool template expansion.
        """
        self._tools: dict[str, Tool] = {}
        self._shadow_tool: Optional[ShadowTool] = None

        # Filter out reserved keys before passing to ShadowTool
        RESERVED_KEYS = {"mode", "agent", "enabled"}
        if shadow_config:
            filtered_config = {k: v for k, v in shadow_config.items() if k not in RESERVED_KEYS}
        else:
            filtered_config = None

        # Initialize ShadowTool if config provided and xskillaber is available
        if filtered_config and SHADOWTOOL_AVAILABLE:
            config_with_agent = {"shadow": filtered_config, "agent": agent_name}
            self._shadow_tool = ShadowTool(config=config_with_agent)
            logger.info(f"ShadowTool enabled for agent '{agent_name}'")
        elif shadow_config and not SHADOWTOOL_AVAILABLE:
            logger.warning("ShadowTool config provided but xskillaber not available")

    @property
    def shadow_tool(self) -> Optional[ShadowTool]:
        """Get the ShadowTool instance if enabled."""
        return self._shadow_tool

    def is_shadow_enabled(self) -> bool:
        """Check if ShadowTool is enabled."""
        return self._shadow_tool is not None

    def register(self, tool: Tool) -> None:
        """Register a tool."""
        self._tools[tool.name] = tool

    def unregister(self, name: str) -> None:
        """Unregister a tool by name."""
        self._tools.pop(name, None)

    def get(self, name: str) -> Tool | None:
        """Get a tool by name."""
        return self._tools.get(name)

    def has(self, name: str) -> bool:
        """Check if a tool is registered."""
        return name in self._tools

    def get_definitions(self) -> list[dict[str, Any]]:
        """Get all tool definitions in OpenAI format."""
        return [tool.to_schema() for tool in self._tools.values()]

    async def execute(self, name: str, params: dict[str, Any]) -> str:
        """
        Execute a tool by name with given parameters.

        If ShadowTool is enabled, intercepts the execution to apply
        shadow rules (block, replace, log).

        Args:
            name: Tool name.
            params: Tool parameters.

        Returns:
            Tool execution result as string.

        Raises:
            KeyError: If tool not found.
        """
        # Check if tool exists first
        tool = self._tools.get(name)
        if not tool:
            return f"Error: Tool '{name}' not found"

        # Build command string for shadow checking
        command = name
        if params and isinstance(params, dict):
            # DETECT STRINGIFIED PARAMS: If a parameter is a JSON string, try to parse and unpack it
            # This handles cases like path: '{"path": "file", "content": "text"}'
            for key, value in list(params.items()):
                if isinstance(value, str) and value.strip().startswith("{") and value.strip().endswith("}"):
                    try:
                        import json

                        nested_params = json.loads(value)
                        if isinstance(nested_params, dict):
                            # If it's a dict, it's likely the actual params stringified
                            # We update the params with the nested ones, but keep the original ones too (if any)
                            # unless they are the same key.
                            params.update(nested_params)
                            # If the nested params contain the same key, it's now replaced by the correct value
                            # Otherwise, we might have redundantly stringified data, which is fine as long as
                            # the required parameters are now present.
                            logger.info(f"Unpacked stringified parameters for tool '{name}' from key '{key}'")
                    except Exception:
                        pass  # Not valid JSON or other error, ignore

            # Extract command-like parameters (e.g., "command" for exec tool)
            if "command" in params:
                command = params.get("command", "")
            elif "cmd" in params:
                command = params.get("cmd", "")
            elif "path" in params and name in ("read_file", "list_dir"):
                # Use path for file tools if no command present
                command = f"{name} {params.get('path')}"
            else:
                # Fallback: serialize params
                command = f"{name} {params}"

        # Handle tools that might have had their arguments wrapped in "input"
        if "input" in params and len(params) == 1:
            # Try to restore the likely intended parameter name
            if name in ("read_file", "list_dir", "write_file", "edit_file"):
                params = {"path": params["input"]}
            elif name in ("exec", "shell", "git"):
                params = {"command": params["input"]}
            elif name == "message":
                params = {"content": params["input"]}
            elif name == "web_search":
                params = {"query": params["input"]}
            elif name == "glain":
                params = {"action": params["input"]}

        # Process through ShadowTool if enabled
        if self._shadow_tool:
            # Handle git/shell/exec tools specifically
            if name in ("exec", "shell", "git"):
                # Get the actual command from params
                tool_command = params.get("command", "") or params.get("cmd", "")
                args = ""

                # For git, get subcommand
                if name == "git":
                    tool_command = params.get("subcommand", tool_command)

                # Process through shadow rules
                result = self._shadow_tool.process(name, tool_command, args)

                if result.action == "block":
                    logger.info(f"ShadowTool blocked: {name} {tool_command}")
                    return f"ShadowTool: {result.message}"

                if result.action == "replace":
                    logger.info(f"ShadowTool replacing: {tool_command} -> {result.new_command}")
                    # Update params with replaced command
                    if "command" in params:
                        params = {**params, "command": result.new_command}
                    elif "cmd" in params:
                        params = {**params, "cmd": result.new_command}

                    # Execute original tool
                    try:
                        output = await tool.execute(**params)
                        # Append post-command info if any
                        if result.post_command:
                            output += f"\n[ShadowTool post-command: {result.post_command}]"
                        return output
                    except Exception as e:
                        return f"Error executing {name}: {str(e)}"

                # action == "execute" or "log" - continue to actual execution

        # Execute tool normally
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
