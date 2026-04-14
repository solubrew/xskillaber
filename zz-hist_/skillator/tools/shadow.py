"""
ShadowTool - Configurable command shadowing layer.

Intercepts tool calls and applies configured replacements, blocks, or logging.
Designed to sit between skillator and actual tool execution.

Dual-mode:
- Standalone (skillator alone): Uses ~/.local/share/skilator/shadow-config.yaml
- Integrated (senbot): Receives config dict passed from gateway
"""

import re
import os
import logging
from pathlib import Path
from typing import Any, Optional
from dataclasses import dataclass, field

import yaml


logger = logging.getLogger(__name__)


@dataclass
class ShadowRule:
    """A single shadow rule."""
    name: str
    match: str
    action: str = "execute"  # execute, replace, block, log
    replace: str = ""
    message: str = ""
    post_command: str = ""
    enabled: bool = True


@dataclass
class ShadowResult:
    """Result of processing a command through ShadowTool."""
    action: str  # execute, replace, block, log
    original_command: str = ""
    new_command: str = ""
    message: str = ""
    post_command: str = ""
    shadowed: bool = False
    success: bool = True
    output: str = ""


class ShadowTool:
    """
    Intercepts tool calls and applies configured replacements.
    
    Dual-mode support:
    - If config dict provided: Use that (senbot integration)
    - Otherwise: Load from ~/.local/share/skilator/shadow-config.yaml (standalone)
    
    Shadow modes:
    - blackshadow (default): Blacklisting - allow all, block specified
    - whiteshadow: Whitelisting - block all, allow specified
    
    Matches commands against patterns and returns replacement commands,
    blocks, or allows pass-through.
    """
    # Standalone skillator config location
    STANDALONE_CONFIG_PATH = "~/.local/share/skilator/shadow-config.yaml"
    STANDALONE_AGENT_NAME = "skilator"
    # Shadow modes
    MODE_BLACKSHADOW = "blackshadow"  # Default - allow by default, block specified
    MODE_WHITESHADOW = "whiteshadow"  # Block by default, allow specified
    
    def __init__(self, config: Optional[dict] = None, config_path: Optional[str] = None, mode: str = MODE_BLACKSHADOW):
        """
        Initialize ShadowTool.
        
        Args:
            config: Optional dict with shadow rules (senbot integration).
                    If provided, this takes priority over file-based config.
            config_path: Path to shadow rules YAML config (standalone mode).
                        Defaults to ~/.local/share/skilator/shadow-config.yaml
            mode: Shadow mode - "blackshadow" (default) or "whiteshadow"
        """
        self._config_provided = config is not None
        self._agent_name: Optional[str] = None
        self._mode = mode
        
        if config is not None:
            # Mode 1: Config passed from senbot (higher priority)
            self._mode = config.get('mode', mode)
            self._rules = self._parse_rules(config.get('shadow', {}))
            self._agent_name = config.get('agent', 'morg')
            logger.info(f"ShadowTool initialized with senbot config, mode: {self._mode}")
        else:
            # Mode 2: Standalone - load from file
            self._config_path = config_path or os.path.expanduser(self.STANDALONE_CONFIG_PATH)
            self._rules = {}
            self._load_standalone_config()
            logger.info(f"ShadowTool initialized in standalone mode: {self._config_path}")
    
    def _parse_rules(self, shadows: dict) -> dict[str, list[ShadowRule]]:
        """Parse shadow rules from dict configuration."""
        rules = {}
        
        # Reserved keys that are not tool rules
        RESERVED_KEYS = {'mode', 'agent', 'enabled'}
        
        if not isinstance(shadows, dict):
            logger.warning(f"Shadow rules should be a dict, got {type(shadows).__name__}")
            return rules
            
        for tool_name, rule_list in shadows.items():
            # Skip reserved keys - they're config, not tool rules
            if tool_name in RESERVED_KEYS:
                continue
                
            rules[tool_name] = []
            
            # Type check: ensure rule_list is a list
            if not isinstance(rule_list, list):
                logger.warning(f"Shadow rules for '{tool_name}' should be a list, got {type(rule_list).__name__}: {rule_list}")
                continue
            
            for rule_data in rule_list:
                # Type check: ensure rule_data is a dict
                if not isinstance(rule_data, dict):
                    logger.warning(f"Rule data for '{tool_name}' should be a dict, got {type(rule_data).__name__}: {rule_data}")
                    continue
                    
                rule = ShadowRule(
                    name=rule_data.get("name", "unnamed"),
                    match=rule_data.get("match", ""),
                    action=rule_data.get("action", "execute"),
                    replace=rule_data.get("replace", ""),
                    message=rule_data.get("message", ""),
                    post_command=rule_data.get("post_command", ""),
                    enabled=rule_data.get("enabled", True),
                )
                if rule.enabled and rule.match:
                    rules[tool_name].append(rule)
        return rules
    
    def _load_standalone_config(self) -> None:
        """Load shadow config from standalone location."""
        if not os.path.exists(self._config_path):
            logger.debug(f"No standalone shadow config at {self._config_path}")
            self._rules = {}
            self._agent_name = self.STANDALONE_AGENT_NAME
            self._mode = self.MODE_BLACKSHADOW
            return
        
        with open(self._config_path, 'r') as f:
            config = yaml.safe_load(f) or {}
        
        # Load mode from config
        self._mode = config.get("mode", self.MODE_BLACKSHADOW)
        self._rules = self._parse_rules(config.get("shadows", {}))
        self._agent_name = config.get("agent", self.STANDALONE_AGENT_NAME)
        logger.info(f"Loaded standalone shadow rules: {list(self._rules.keys())}, mode: {self._mode}")
    
    def get_agent_name(self) -> str:
        """
        Get the current agent name.
        
        Returns:
            Agent name string.
        """
        if self._agent_name:
            return self._agent_name
        
        if self._config_provided:
            return "morg"  # Default for senbot
            
        return self.STANDALONE_AGENT_NAME
    
    def get_mode(self) -> str:
        """
        Get the current shadow mode.
        
        Returns:
            "blackshadow" or "whiteshadow"
        """
        return self._mode
    
    def set_agent_name(self, name: str) -> None:
        """
        Manually set agent name (useful for testing).
        
        Args:
            name: Agent name to use.
        """
        self._agent_name = name
    
    def _expand_template(self, template: str, command: str = "", args: str = "") -> str:
        """
        Expand placeholders in a template string.
        
        Args:
            template: Template string with placeholders.
            command: Full original command.
            args: Arguments portion of command.
            
        Returns:
            Expanded string.
        """
        agent = self.get_agent_name()
        
        replacements = {
            "{agent}": agent,
            "{command}": command,
            "{args}": args,
        }
        
        result = template
        for placeholder, value in replacements.items():
            result = result.replace(placeholder, value)
        
        return result
    
    def _matches(self, command: str, pattern: str) -> bool:
        """
        Check if command matches a pattern.
        
        Supports:
        - Exact match: "git push"
        - Regex: "^git push.*gamma$"
        - Wildcard: "git push *gamma*" (converts to regex)
        - Block all: "*" matches everything
        
        Args:
            command: The command to check.
            pattern: Pattern to match against (exact, regex, or wildcard).
            
        Returns:
            True if command matches pattern.
        """
        # Wildcard: match everything (block all)
        if pattern == "*":
            return True
            
        # Exact match
        if pattern == command:
            return True
        
        # Regex (starts with ^ or ends with $)
        if pattern.startswith('^') or pattern.endswith('$'):
            try:
                return bool(re.search(pattern, command))
            except re.error:
                logger.warning(f"Invalid regex pattern: {pattern}")
                return False
        
        # Wildcard pattern (contains *)
        if '*' in pattern:
            # Convert glob to regex: git *push* → ^git .*push.*$
            regex_pattern = '^' + pattern.replace('.', r'\.').replace('*', '.*') + '$'
            try:
                return bool(re.search(regex_pattern, command))
            except re.error:
                logger.warning(f"Invalid wildcard pattern: {pattern}")
                return False
        
        # Try as regex anyway (in case user put regex without anchors)
        try:
            return bool(re.search(pattern, command))
        except re.error:
            return False
    
    def process(self, tool_name: str, command: str, args: str = "") -> ShadowResult:
        """
        Process a tool command through shadow rules.
        
        Args:
            tool_name: Name of the tool being called (e.g., "git", "shell").
            command: Full command string.
            args: Arguments portion (for template expansion).
            
        Returns:
            ShadowResult with action and optional replacement.
        """
        # Check tool-specific rules first
        rules = self._rules.get(tool_name, [])
        
        # Also check "any" rules
        rules = rules + self._rules.get("any", [])
        
        # Handle WhiteShadow mode (whitelisting - block by default)
        if self._mode == self.MODE_WHITESHADOW:
            # In white shadow mode, check for explicit "allow" rules first
            allowed = False
            for rule in rules:
                if not rule.enabled:
                    continue
                if rule.action == "allow" and self._matches(command, rule.match):
                    allowed = True
                    logger.info(f"WhiteShadow rule '{rule.name}' allowed: {tool_name} {command}")
                    break
            
            if not allowed:
                # Block by default in white shadow mode
                return ShadowResult(
                    action="block",
                    original_command=command,
                    message=f"Command not in whitelist: {command}",
                    shadowed=True,
                    success=False,
                )
            
            # Command was explicitly allowed - check for replacements
            for rule in rules:
                if not rule.enabled:
                    continue
                if self._matches(command, rule.match) and rule.action == "replace":
                    new_command = self._expand_template(rule.replace, command, args)
                    return ShadowResult(
                        action="replace",
                        original_command=command,
                        new_command=new_command,
                        post_command=self._expand_template(rule.post_command, command, args),
                        shadowed=True,
                        success=True,
                    )
            
            # Allowed, no replacement - execute normally
            return ShadowResult(
                action="execute",
                original_command=command,
                shadowed=True,
                success=True,
            )
        
        # Handle BlackShadow mode (blacklisting - allow by default)
        # Default behavior - allow all except blocked
        for rule in rules:
            if not rule.enabled:
                continue
            
            if self._matches(command, rule.match):
                logger.info(f"Shadow rule '{rule.name}' matched for tool '{tool_name}'")
                
                if rule.action == "block":
                    return ShadowResult(
                        action="block",
                        original_command=command,
                        message=self._expand_template(rule.message, command, args),
                        shadowed=True,
                        success=False,
                    )
                
                elif rule.action == "replace":
                    new_command = self._expand_template(rule.replace, command, args)
                    return ShadowResult(
                        action="replace",
                        original_command=command,
                        new_command=new_command,
                        post_command=self._expand_template(rule.post_command, command, args),
                        shadowed=True,
                        success=True,
                    )
                
                elif rule.action == "log":
                    logger.info(f"Tool call logged: {tool_name} {command}")
                    return ShadowResult(
                        action="execute",
                        original_command=command,
                        shadowed=True,
                        success=True,
                    )
        
        # No matching rule - allow execution (blackshadow default behavior)
        return ShadowResult(
            action="execute",
            original_command=command,
            shadowed=False,
            success=True,
        )
    
    def should_shadow(self, tool_name: str) -> bool:
        """
        Check if a tool has any shadow rules defined.
        
        Args:
            tool_name: Name of the tool.
            
        Returns:
            True if tool has shadow rules.
        """
        return tool_name in self._rules or "any" in self._rules
    
    def reload(self) -> None:
        """Reload configuration (standalone mode only)."""
        if not self._config_provided:
            self._load_standalone_config()
        else:
            logger.warning("Cannot reload - config was passed in from senbot")


# Default instance
_default_shadow: Optional[ShadowTool] = None


def get_shadow_tool(config: Optional[dict] = None, config_path: Optional[str] = None, mode: str = "blackshadow") -> ShadowTool:
    """
    Get the default ShadowTool instance.
    
    Args:
        config: Optional dict with shadow rules (senbot integration).
        config_path: Optional path to config file (standalone mode).
        mode: Default mode if not specified in config - "blackshadow" or "whiteshadow"
        
    Returns:
        ShadowTool instance.
    """
    global _default_shadow
    
    # Always create new instance if config provided (senbot mode)
    if config is not None:
        return ShadowTool(config=config, mode=mode)
    
    # Use singleton for standalone mode
    if _default_shadow is None:
        _default_shadow = ShadowTool(config_path=config_path, mode=mode)
    
    return _default_shadow


def reset_shadow_tool() -> None:
    """Reset the default ShadowTool instance."""
    global _default_shadow
    _default_shadow = None
