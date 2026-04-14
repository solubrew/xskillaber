"""Skillator Configuration System."""
import json
import os
from pathlib import Path
from typing import Any, Optional

import yaml


class ConfigLoader:
    """Loads and manages skillator configuration from YAML files."""
    
    DEFAULT_CONFIG = {
        "version": "1.0",
        "tools": {},
        "skills": {},
        "mcp_servers": {}
    }
    
    def __init__(self, config_path: Optional[str] = None):
        """Initialize config loader.
        
        Args:
            config_path: Path to external config file. If None, uses default.
        """
        self.config_path = config_path
        self._config = None
    
    def _load_yaml(self, path: str) -> dict:
        """Load configuration from YAML file.
        
        Args:
            path: Path to YAML config file.
            
        Returns:
            Configuration dictionary.
        """
        with open(path, 'r') as f:
            return yaml.safe_load(f) or self.DEFAULT_CONFIG
    
    def _load_json(self, path: str) -> dict:
        """Load configuration from JSON file, extract skillator values.
        
        If skillator config exists in JSON, extracts it and creates
        a skillator_config.yaml file. Otherwise uses the full JSON.
        
        Args:
            path: Path to JSON config file.
            
        Returns:
            Skillator configuration dictionary.
        """
        with open(path, 'r') as f:
            full_config = json.load(f)
        
        # Extract skillator section if exists
        if 'skillator' in full_config:
            skillator_config = full_config['skillator']
        else:
            # Use full config but restructure for skillator format
            skillator_config = {
                "version": "1.0",
                "tools": full_config.get('tools', {}),
                "skills": full_config.get('skills', {}),
                "mcp_servers": full_config.get('mcp_servers', {})
            }
        
        # Create skillator_config.yaml from JSON values
        config_dir = os.path.dirname(path)
        yaml_path = os.path.join(config_dir, 'skillator_config.yaml')
        
        with open(yaml_path, 'w') as f:
            yaml.dump(skillator_config, f, default_flow_style=False)
        
        return skillator_config
    
    def load(self, path: Optional[str] = None) -> dict:
        """Load configuration from file.
        
        Detects file type:
        - .yaml/.yml: Uses same file (shared with senbot)
        - .json: Extracts skillator values, creates skillator_config.yaml
        
        Args:
            path: Optional path to config file. Overrides instance path.
            
        Returns:
            Configuration dictionary.
        """
        config_path = path or self.config_path
        
        if config_path and os.path.exists(config_path):
            ext = os.path.splitext(config_path)[1].lower()
            
            if ext in ('.yaml', '.yml'):
                # Use same YAML file - shared with senbot
                self._config = self._load_yaml(config_path)
            elif ext == '.json':
                # Extract skillator values, create skillator_config.yaml
                self._config = self._load_json(config_path)
            else:
                # Default to YAML
                self._config = self._load_yaml(config_path)
        else:
            self._config = self.DEFAULT_CONFIG.copy()
        
        return self._config
    
    def get(self, key: str, default: Any = None) -> Any:
        """Get a config value.
        
        Args:
            key: Dot-separated key path (e.g., 'tools.web_search.active')
            default: Default value if key not found
            
        Returns:
            Config value or default.
        """
        if self._config is None:
            self.load()
        
        keys = key.split('.')
        value = self._config
        
        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
            else:
                return default
            
            if value is None:
                return default
        
        return value
    
    def is_tool_active(self, tool_name: str) -> bool:
        """Check if a tool is active.
        
        Args:
            tool_name: Name of the tool.
            
        Returns:
            True if tool is active, False otherwise.
        """
        return self.get(f"tools.{tool_name}.active", True)
    
    def is_skill_active(self, skill_name: str) -> bool:
        """Check if a skill is active.
        
        Args:
            skill_name: Name of the skill.
            
        Returns:
            True if skill is active, False otherwise.
        """
        return self.get(f"skills.{skill_name}.active", True)
    
    def is_mcp_active(self, mcp_name: str) -> bool:
        """Check if an MCP server is active.
        
        Args:
            mcp_name: Name of the MCP server.
            
        Returns:
            True if MCP is active, False otherwise.
        """
        return self.get(f"mcp_servers.{mcp_name}.active", False)
    
    def get_tool_permissions(self, tool_name: str) -> list:
        """Get permissions for a tool.
        
        Args:
            tool_name: Name of the tool.
            
        Returns:
            List of permissions.
        """
        return self.get(f"tools.{tool_name}.permissions", [])
    
    def get_skill_permissions(self, skill_name: str) -> list:
        """Get permissions for a skill.
        
        Args:
            skill_name: Name of the skill.
            
        Returns:
            List of permissions.
        """
        return self.get(f"skills.{skill_name}.permissions", [])
    
    def get_mcp_config(self, mcp_name: str) -> dict:
        """Get MCP server configuration.
        
        Args:
            mcp_name: Name of the MCP server.
            
        Returns:
            MCP server configuration dict.
        """
        return self.get(f"mcp_servers.{mcp_name}", {})


# Default loader instance
_default_loader: Optional[ConfigLoader] = None


def get_config(path: Optional[str] = None) -> ConfigLoader:
    """Get the default config loader.
    
    Args:
        path: Optional path to config file.
        
    Returns:
        ConfigLoader instance.
    """
    global _default_loader
    
    if _default_loader is None:
        _default_loader = ConfigLoader(path)
        _default_loader.load()
    
    return _default_loader


def reset_config():
    """Reset the default config loader."""
    global _default_loader
    _default_loader = None
