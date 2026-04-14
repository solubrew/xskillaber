"""
Skills loader for agent capabilities.

Skills are markdown files (SKILL.md) that teach the agent how to use
specific tools or perform certain tasks.
"""

import json
import os
import re
import shutil
from pathlib import Path
from typing import Optional

from skillator.config import ConfigLoader, get_config


class SkillsLoader:
    """
    Loader for agent skills.
    
    Skills are markdown files (SKILL.md) that teach the agent how to use
    specific tools or perform certain tasks.
    """
    
    def __init__(
        self, 
        workspace: Path, 
        builtin_skills_dir: Optional[Path] = None,
        cache_enabled: bool = True,
        config_path: Optional[str] = None
    ):
        """
        Initialize the skills loader.
        
        Args:
            workspace: Path to the workspace directory.
            builtin_skills_dir: Optional path to builtin skills directory.
            cache_enabled: Whether to cache loaded skills.
            config_path: Optional path to config.yaml for skill permissions/active status.
        """
        self.workspace = workspace
        self.workspace_skills = workspace / "skills" if workspace else None
        self.builtin_skills = builtin_skills_dir
        self.cache_enabled = cache_enabled
        self._cache_skills: Optional[list[dict[str, str]]] = None
        self._cache_metadata: dict[str, dict] = {}
        self._cache_summary: Optional[str] = None
        self._config = ConfigLoader(config_path) if config_path else get_config(config_path)
        self._config.load()
    
    def _clear_cache(self):
        """Clear the skills cache."""
        self._cache_skills = None
        self._cache_metadata = {}
        self._cache_summary = None
    
    def list_skills(self, filter_unavailable: bool = True) -> list[dict[str, str]]:
        """
        List all available skills.
        
        Args:
            filter_unavailable: If True, filter out skills with unmet requirements.
            
        Returns:
            List of skill info dicts with 'name', 'path', 'source'.
        """
        if self._cache_skills is None or not self.cache_enabled:
            skills = []
            
            # Workspace skills (highest priority)
            if self.workspace_skills and self.workspace_skills.exists():
                for skill_dir in self.workspace_skills.iterdir():
                    if skill_dir.is_dir():
                        skill_file = skill_dir / "SKILL.md"
                        if skill_file.exists():
                            # Check if skill is active in config
                            if not self._config.is_skill_active(skill_dir.name):
                                continue
                            skills.append({
                                "name": skill_dir.name, 
                                "path": str(skill_file), 
                                "source": "workspace"
                            })
            
            # Built-in skills
            if self.builtin_skills and self.builtin_skills.exists():
                for skill_dir in self.builtin_skills.iterdir():
                    if skill_dir.is_dir():
                        skill_file = skill_dir / "SKILL.md"
                        if skill_file.exists() and not any(s["name"] == skill_dir.name for s in skills):
                            # Check if skill is active in config
                            if not self._config.is_skill_active(skill_dir.name):
                                continue
                            skills.append({
                                "name": skill_dir.name, 
                                "path": str(skill_file), 
                                "source": "builtin"
                            })
            
            if self.cache_enabled:
                self._cache_skills = skills
            else:
                return skills
        
        skills = self._cache_skills
        
        # Filter by requirements
        if filter_unavailable:
            return [s for s in skills if self._check_requirements(self._get_skill_meta(s["name"]))]
        return skills
    
    def load_skill(self, name: str) -> Optional[str]:
        """
        Load a skill by name.
        
        Args:
            name: Skill name (directory name).
            
        Returns:
            Skill content or None if not found.
        """
        # Check workspace first
        if self.workspace_skills:
            workspace_skill = self.workspace_skills / name / "SKILL.md"
            if workspace_skill.exists():
                return workspace_skill.read_text(encoding="utf-8")
        
        # Check built-in
        if self.builtin_skills:
            builtin_skill = self.builtin_skills / name / "SKILL.md"
            if builtin_skill.exists():
                return builtin_skill.read_text(encoding="utf-8")
        
        return None
    
    def load_skills_for_context(self, skill_names: list[str]) -> str:
        """
        Load specific skills for inclusion in agent context.
        
        Args:
            skill_names: List of skill names to load.
            
        Returns:
            Formatted skills content.
        """
        parts = []
        for name in skill_names:
            content = self.load_skill(name)
            if content:
                content = self._strip_frontmatter(content)
                parts.append(f"### Skill: {name}\n\n{content}")
        
        return "\n\n---\n\n".join(parts) if parts else ""
    
    def build_skills_summary(self, max_skills: int = 0) -> str:
        """
        Build a summary of all skills (name, description, path, availability).
        
        This is used for progressive loading - the agent can read the full
        skill content using read_file when needed.
        
        Args:
            max_skills: Maximum number of skills to include (0 = all).
            
        Returns:
            XML-formatted skills summary.
        """
        if self._cache_summary and max_skills == 0 and self.cache_enabled:
            return self._cache_summary
        
        all_skills = self.list_skills(filter_unavailable=False)
        if not all_skills:
            return ""
        
        # Limit skills if max_skills is set
        if max_skills > 0:
            all_skills = all_skills[:max_skills]
        
        def escape_xml(s: str) -> str:
            return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        
        lines = ["<skills>"]
        for s in all_skills:
            name = escape_xml(s["name"])
            path = s["path"]
            desc = escape_xml(self._get_skill_description(s["name"]))
            skill_meta = self._get_skill_meta(s["name"])
            available = self._check_requirements(skill_meta)
            
            lines.append(f'  <skill available="{str(available).lower()}">')
            lines.append(f"    <name>{name}</name>")
            lines.append(f"    <description>{desc}</description>")
            lines.append(f"    <location>{path}</location>")
            
            # Show missing requirements for unavailable skills
            if not available:
                missing = self._get_missing_requirements(skill_meta)
                if missing:
                    lines.append(f"    <requires>{escape_xml(missing)}</requires>")
            
            lines.append(f"  </skill>")
        lines.append("</skills>")
        
        summary = "\n".join(lines)
        if max_skills == 0 and self.cache_enabled:
            self._cache_summary = summary
        return summary
    
    def _get_missing_requirements(self, skill_meta: dict) -> str:
        """Get a description of missing requirements."""
        missing = []
        requires = skill_meta.get("requires", {})
        for b in requires.get("bins", []):
            if not shutil.which(b):
                missing.append(f"CLI: {b}")
        for env in requires.get("env", []):
            if not os.environ.get(env):
                missing.append(f"ENV: {env}")
        return ", ".join(missing)
    
    def _get_skill_description(self, name: str) -> str:
        """Get the description of a skill from its frontmatter."""
        meta = self.get_skill_metadata(name)
        if meta and meta.get("description"):
            return meta["description"]
        return name  # Fallback to skill name
    
    def _strip_frontmatter(self, content: str) -> str:
        """Remove YAML frontmatter from markdown content."""
        if content.startswith("---"):
            # Match frontmatter: --- followed by content followed by --- on its own line
            match = re.match(r"^---\n.*?\n---\n", content, re.DOTALL)
            if match:
                return content[match.end():].strip()
        return content
    
    def _parse_skillator_metadata(self, raw: str) -> dict:
        """Parse skill metadata JSON from frontmatter (supports senbot and openclaw keys)."""
        try:
            data = json.loads(raw)
            return data.get("skillator", data.get("senbot", data.get("openclaw", {}))) if isinstance(data, dict) else {}
        except (json.JSONDecodeError, TypeError):
            return {}
    
    def _check_requirements(self, skill_meta: dict) -> bool:
        """Check if skill requirements are met (bins, env vars)."""
        requires = skill_meta.get("requires", {})
        for b in requires.get("bins", []):
            if not shutil.which(b):
                return False
        for env in requires.get("env", []):
            if not os.environ.get(env):
                return False
        return True
    
    def _get_skill_meta(self, name: str) -> dict:
        """Get skill metadata from frontmatter."""
        meta = self.get_skill_metadata(name) or {}
        return self._parse_skillator_metadata(meta.get("metadata", ""))
    
    def get_always_skills(self) -> list[str]:
        """Get skills marked as always=true that meet requirements."""
        result = []
        for s in self.list_skills(filter_unavailable=True):
            meta = self.get_skill_metadata(s["name"]) or {}
            skill_meta = self._parse_skillator_metadata(meta.get("metadata", ""))
            if skill_meta.get("always") or meta.get("always"):
                result.append(s["name"])
        return result
    
    def get_skill_metadata(self, name: str) -> Optional[dict]:
        """
        Get metadata from a skill's frontmatter.
        
        Args:
            name: Skill name.
            
        Returns:
            Metadata dict or None.
        """
        if name in self._cache_metadata:
            return self._cache_metadata[name]
        
        content = self.load_skill(name)
        if not content:
            return None
        
        metadata = {}
        if content.startswith("---"):
            match = re.match(r"^---\n(.*?)\n---", content, re.DOTALL)
            if match:
                # Simple YAML parsing
                for line in match.group(1).split("\n"):
                    if ":" in line:
                        key, value = line.split(":", 1)
                        metadata[key.strip()] = value.strip().strip("\"'")
        
        if self.cache_enabled:
            self._cache_metadata[name] = metadata
        return metadata
