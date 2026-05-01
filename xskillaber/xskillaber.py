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
from __future__ import annotations
from os.path import dirname, join
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Optional, Dict
from os.path import abspath, dirname, join
import datetime as dt

# ======================================3rd Party Library Modules=====================================================||

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor import kahndor
from kahndor.logma import Logma
from ladyol.utils.schema import GlainConfig
from glain import ContextEngine

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", ".yaml")


def get_file_hash(filepath: str) -> str:
    """Get SHA256 hash of file content."""
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()
    return hashlib.sha256(content.encode()).hexdigest()


class SkillsLoader:
    """
    Loader for agent skills.

    Skills are markdown files (SKILL.md) that teach the agent how to use
    specific tools or perform certain tasks.

    Production workflow:
    1. On startup: Index all skills to Glain (with content hash tracking)
    2. On query: Check Glain first for relevant skills
    3. Cache skill summary in Glain for faster retrieval
    """

    def __init__(self, workspace: Path, builtin_skills_dir: Optional[Path] = None, memory_manager=None):
        self.workspace = workspace
        self.workspace_skills = workspace / "skills"
        self.builtin_skills = builtin_skills_dir
        self.memory_manager = memory_manager
        self._cache_skills: Optional[list[dict[str, str]]] = None
        self._cache_metadata: dict[str, dict] = {}
        self._cache_summary: Optional[str] = None
        self._skills_indexed = False
        self._glain_indexed_hashes: dict[str, str] = {}  # Track what's indexed

    @classmethod
    def load_policy(cls, policy: Dict):
        """initialize skills loader from policy dictionary"""
        return cls(
            workspace=Path(policy["workspace"]),
            builtin_skills_dir=Path(policy["builtin_skills_dir"]),
            memory_manager=policy["memory_manager"],
        )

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
        # Try to get from Glain cache first (production)
        if max_skills == 0:
            glain_summary = self._get_summary_from_glain()
            if glain_summary:
                self._cache_summary = glain_summary
                return glain_summary

        if self._cache_summary and max_skills == 0:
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
        if max_skills == 0:
            self._cache_summary = summary
            # Cache to Glain for next time
            self._cache_summary_to_glain(summary)
        return summary

    def list_skills(self, filter_unavailable: bool = True) -> list[dict[str, str]]:
        """
        List all available skills.

        Args:
            filter_unavailable: If True, filter out skills with unmet requirements.

        Returns:
            List of skill info dicts with 'name', 'path', 'source'.
        """
        if self._cache_skills is None:
            skills = []

            # Workspace skills (highest priority)
            if self.workspace_skills.exists():
                for skill_dir in self.workspace_skills.iterdir():
                    if skill_dir.is_dir():
                        skill_file = skill_dir / "SKILL.md"
                        if skill_file.exists():
                            skills.append(
                                {
                                    "name": skill_dir.name,
                                    "path": str(skill_file),
                                    "source": "workspace",
                                }
                            )

            # Built-in skills
            if self.builtin_skills and self.builtin_skills.exists():
                for skill_dir in self.builtin_skills.iterdir():
                    if skill_dir.is_dir():
                        skill_file = skill_dir / "SKILL.md"
                        if skill_file.exists() and not any(s["name"] == skill_dir.name for s in skills):
                            skills.append(
                                {
                                    "name": skill_dir.name,
                                    "path": str(skill_file),
                                    "source": "builtin",
                                }
                            )
            self._cache_skills = skills

        skills = self._cache_skills

        # Filter by requirements
        if filter_unavailable:
            return [s for s in skills if self._check_requirements(self._get_skill_meta(s["name"]))]
        return skills

    def load_skill(self, name: str) -> Optional[str]:
        """
        Load a skill by name.

        Production: Check Glain first, fall back to filesystem.

        Args:
            name: Skill name (directory name).

        Returns:
            Skill content or None if not found.
        """
        # Try Glain first (production path)
        glain_content = self._load_skill_from_glain(name)
        if glain_content:
            return glain_content

        # Fallback to filesystem
        # Check workspace first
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

    def _cache_summary_to_glain(self, summary: str) -> None:
        """Cache skills summary to Glain."""
        try:
            from glain import ContextEngine

            if not self.glain_config or not self.glain_config.enabled:
                return

            glain_db_path = self.glain_config.db_path or (self.workspace.parent / "glain.db")
            glain = ContextEngine(db_path=str(glain_db_path))

            glain.add_context(
                text=summary,
                metadata={"type": "skills_summary"},
            )
        except Exception:
            pass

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

    def _clear_cache(self):
        """Clear the skills cache."""
        self._cache_skills = None
        self._cache_metadata = {}
        self._cache_summary = None

    def get_always_skills(self) -> list[str]:
        """Get skills marked as always=true that meet requirements."""
        result = []
        for s in self.list_skills(filter_unavailable=True):
            meta = self.get_skill_metadata(s["name"]) or {}
            skill_meta = self._parse_metadata(meta.get("metadata", ""))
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
                # Simple parsing
                for line in match.group(1).split("\n"):
                    if ":" in line:
                        key, value = line.split(":", 1)
                        metadata[key.strip()] = value.strip().strip("\"'")

        self._cache_metadata[name] = metadata
        return metadata

    async def index_skills_to_glain(self) -> bool:
        """
        Index skills into Glain for similarity search.

        Uses content hash to avoid re-indexing unchanged skills.
        Only indexes on first startup or when content changes.

        Returns True if successful, False otherwise.
        """
        # Initialize Glain
        glain_db_path = self.glain_config.db_path or (self.workspace.parent / "glain.db")
        glain = ContextEngine(db_path=str(glain_db_path))

        # Get all skills
        skills = self.list_skills(filter_unavailable=False)

        indexed_count = 0
        skipped_count = 0

        for skill_info in skills:
            name = skill_info["name"]
            path = skill_info["path"]
            source = skill_info["source"]

            # Get file modification time and content hash
            try:
                skill_mtime = os.path.getmtime(path)
                current_hash = get_file_hash(path)
            except OSError:
                skill_mtime = 0
                current_hash = ""

            # Skip if already indexed with same hash
            if self._glain_indexed_hashes.get(name) == current_hash:
                skipped_count += 1
                continue

            # Load skill content
            content = self.load_skill(name)
            if not content:
                continue

            # Get metadata
            meta = self.get_skill_metadata(name)
            skill_meta = self._parse_metadata(meta.get("metadata", ""))

            # Build skill description for Glain
            description = meta.get("description") or skill_meta.get("description") or ""
            capabilities = skill_meta.get("capabilities", [])
            category = meta.get("category") or skill_meta.get("category") or "general"
            always = skill_meta.get("always", False)

            # Create skill document for Glain
            skill_doc = f"""Skill: {name}
Description: {description}
Capabilities: {', '.join(capabilities) if capabilities else 'General capabilities'}
Category: {category}
Source: {source}
Always Active: {always}

{content}"""

            # Add to Glain with metadata
            glain.add_context(
                text=skill_doc,
                metadata={
                    "type": "skill",
                    "name": name,
                    "category": category,
                    "capabilities": capabilities,
                    "source": source,
                    "always": always,
                    "available": self._check_requirements(skill_meta),
                    "indexed_at": skill_mtime,
                    "content_hash": current_hash,
                },
            )

            # Update hash tracker
            self._glain_indexed_hashes[name] = current_hash
            indexed_count += 1
            logger.debug(f"Indexed skill '{name}' to Glain")

        self._skills_indexed = True
        logma.info(f"Indexed {indexed_count} new skills to Glain, skipped {skipped_count} unchanged")
        return True

    async def query_relevant_skills(
        self,
        query_context: str,
        top_k: int = 5,
        use_hybrid: bool = True,
    ) -> list[str]:
        """
        Query Glain for relevant skills based on context.

        Args:
            query_context: The query text to search for relevant skills.
            top_k: Maximum number of skills to return.
            use_hybrid: Whether to use hybrid search.

        Returns:
            List of skill names ranked by relevance.
        """
        try:
            from glain import ContextEngine

            if not self.glain_config or not self.glain_config.enabled:
                raise ImportError("Glain not enabled")

            # Initialize Glain
            glain_db_path = self.glain_config.db_path or (self.workspace.parent / "glain.db")
            glain = ContextEngine(db_path=str(glain_db_path))

            # Query Glain for skills
            results = glain.query(
                query_text=query_context,
                metadata_filter={"type": "skill"},
                use_hybrid=use_hybrid,
                use_overlay=False,
            )

            # Extract skill names from results
            relevant_skills = []
            for result in results:
                skill_name = result.get("metadata", {}).get("name")
                if skill_name and skill_name not in relevant_skills:
                    relevant_skills.append(skill_name)
                    if len(relevant_skills) >= top_k:
                        break

            logger.debug(f"Found {len(relevant_skills)} relevant skills for query: {query_context[:50]}...")
            return relevant_skills

        except ImportError:
            logger.warning("Glain not available, falling back to always skills")
            return self.get_always_skills()
        except Exception as e:
            logger.error(f"Failed to query skills from Glain: {e}")
            return self.get_always_skills()

    def _get_skill_meta(self, name: str) -> dict:
        """Get metadata for a skill (cached in frontmatter)."""
        meta = self.get_skill_metadata(name) or {}
        return self._parse_metadata(meta.get("metadata", ""))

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

    def _load_skill_from_glain(self, name: str) -> Optional[str]:
        """Load skill content from Glain if available."""
        try:
            from glain import ContextEngine

            if not self.glain_config or not self.glain_config.enabled:
                return None

            glain_db_path = self.glain_config.db_path or (self.workspace.parent / "glain.db")
            glain = ContextEngine(db_path=str(glain_db_path))

            results = glain.query(
                query_text=f"skill {name}",
                metadata_filter={"type": "skill", "name": name},
                use_hybrid=False,  # Exact match
                use_overlay=False,
            )

            if results:
                # Extract full content from Glain
                for r in results:
                    if r.get("metadata", {}).get("name") == name:
                        return r.get("text", "")
        except Exception:
            pass
        return None

    def _get_summary_from_glain(self) -> Optional[str]:
        """Get cached skills summary from Glain."""
        try:
            from glain import ContextEngine

            if not self.glain_config or not self.glain_config.enabled:
                return None

            glain_db_path = self.glain_config.db_path or (self.workspace.parent / "glain.db")
            glain = ContextEngine(db_path=str(glain_db_path))

            results = glain.query(
                query_text="skills summary",
                metadata_filter={"type": "skills_summary"},
                use_hybrid=False,
                use_overlay=False,
            )

            if results:
                return results[0].get("text", "")
        except Exception:
            pass
        return None

    def _strip_frontmatter(self, content: str) -> str:
        """Remove YAML frontmatter from markdown content."""
        if content.startswith("---"):
            match = re.match(r"^---\n.*?\n---\n", content, re.DOTALL)
            if match:
                return content[match.end() :].strip()
        return content

    def _parse_metadata(self, raw: str) -> dict:
        """Parse skill metadata JSON from frontmatter."""
        try:
            data = json.loads(raw)
            return data.get("ladyol", data.get("senbot", {})) if isinstance(data, dict) else {}
        except (json.JSONDecodeError, TypeError):
            return {}


class ShadowTool:
    """
    Intercepts tool calls and applies configured replacements.

    Dual-mode support:
    - If config dict provided: Use that (senbot integration)
    - Otherwise: Load from ~/.local/share/xskillaber/shadow-config.yaml (standalone)

    Shadow modes:
    - blackshadow (default): Blacklisting - allow all, block specified
    - whiteshadow: Whitelisting - block all, allow specified

    Matches commands against patterns and returns replacement commands,
    blocks, or allows pass-through.
    """

    # Standalone xskillaber config location
    STANDALONE_CONFIG_PATH = "~/.local/share/xskillaber/shadow-config.yaml"
    STANDALONE_AGENT_NAME = "xskillaber"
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
                        Defaults to ~/.local/share/xskillaber/shadow-config.yaml
            mode: Shadow mode - "blackshadow" (default) or "whiteshadow"
        """
        self._config_provided = config is not None
        self._agent_name: Optional[str] = None
        self._mode = mode

        if config is not None:
            # Mode 1: Config passed from senbot (higher priority)
            self._mode = config.get("mode", mode)
            self._rules = self._parse_rules(config.get("shadow", {}))
            self._agent_name = config.get("agent", "morg")
            logma.info(f"ShadowTool initialized with senbot config, mode: {self._mode}")
        else:
            # Mode 2: Standalone - load from file
            self._config_path = config_path or os.path.expanduser(self.STANDALONE_CONFIG_PATH)
            self._rules = {}
            self._load_standalone_config()
            logma.info(f"ShadowTool initialized in standalone mode: {self._config_path}")

    def _parse_rules(self, shadows: dict) -> dict[str, list[ShadowRule]]:
        """Parse shadow rules from dict configuration."""
        rules = {}

        # Reserved keys that are not tool rules
        RESERVED_KEYS = {"mode", "agent", "enabled"}

        if not isinstance(shadows, dict):
            logma.warning(f"Shadow rules should be a dict, got {type(shadows).__name__}")
            return rules

        for tool_name, rule_list in shadows.items():
            # Skip reserved keys - they're config, not tool rules
            if tool_name in RESERVED_KEYS:
                continue

            rules[tool_name] = []

            # Type check: ensure rule_list is a list
            if not isinstance(rule_list, list):
                logma.warning(
                    f"Shadow rules for '{tool_name}' should be a list, got {type(rule_list).__name__}: {rule_list}"
                )
                continue

            for rule_data in rule_list:
                # Type check: ensure rule_data is a dict
                if not isinstance(rule_data, dict):
                    logma.warning(
                        f"Rule data for '{tool_name}' should be a dict, got {type(rule_data).__name__}: {rule_data}"
                    )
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
            logma.debug(f"No standalone shadow config at {self._config_path}")
            self._rules = {}
            self._agent_name = self.STANDALONE_AGENT_NAME
            self._mode = self.MODE_BLACKSHADOW
            return

        with open(self._config_path, "r") as f:
            config = yaml.safe_load(f) or {}

        # Load mode from config
        self._mode = config.get("mode", self.MODE_BLACKSHADOW)
        self._rules = self._parse_rules(config.get("shadows", {}))
        self._agent_name = config.get("agent", self.STANDALONE_AGENT_NAME)
        logma.info(f"Loaded standalone shadow rules: {list(self._rules.keys())}, mode: {self._mode}")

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
        if pattern.startswith("^") or pattern.endswith("$"):
            try:
                return bool(re.search(pattern, command))
            except re.error:
                logma.warning(f"Invalid regex pattern: {pattern}")
                return False

        # Wildcard pattern (contains *)
        if "*" in pattern:
            # Convert glob to regex: git *push* → ^git .*push.*$
            regex_pattern = "^" + pattern.replace(".", r"\.").replace("*", ".*") + "$"
            try:
                return bool(re.search(regex_pattern, command))
            except re.error:
                logma.warning(f"Invalid wildcard pattern: {pattern}")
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
                    logma.info(f"WhiteShadow rule '{rule.name}' allowed: {tool_name} {command}")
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
                logma.info(f"Shadow rule '{rule.name}' matched for tool '{tool_name}'")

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
                    logma.info(f"Tool call logged: {tool_name} {command}")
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
            logma.warning("Cannot reload - config was passed in from senbot")


# Default instance
_default_shadow: Optional[ShadowTool] = None


def get_shadow_tool(
    config: Optional[dict] = None, config_path: Optional[str] = None, mode: str = "blackshadow"
) -> ShadowTool:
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


class RedundancyChecker:
    """
    Checks for redundant tool calls.

    Detects when the same tool with the same arguments
    is called multiple times in succession.
    """

    def __init__(self, max_repeats: int = 2):
        """
        Initialize redundancy checker.

        Args:
            max_repeats: Maximum allowed repeats before marking as redundant
        """
        self.max_repeats = max_repeats

    def is_redundant(self, messages: list[dict], tool_name: str, tool_args: dict[str, Any]) -> bool:
        """
        Check if the same tool call with same args was just made.

        Args:
            messages: Conversation history
            tool_name: Name of the tool being called
            tool_args: Arguments to the tool

        Returns:
            True if the call is redundant
        """
        count = 0
        for msg in reversed(messages):
            if msg["role"] == "user":
                break
            if msg["role"] == "assistant" and msg.get("tool_calls"):
                for tc in msg["tool_calls"]:
                    func = tc.get("function", {})
                    if func.get("name") == tool_name:
                        try:
                            # Handle both dict and string arguments
                            raw_args = func.get("arguments", "{}")
                            if isinstance(raw_args, str):
                                prev_args = json.loads(raw_args)
                            else:
                                prev_args = raw_args

                            if prev_args == tool_args:
                                count += 1
                        except (json.JSONDecodeError, TypeError):
                            pass
            if count >= self.max_repeats:
                logma.debug(f"Detected redundant tool call: {tool_name} with args {tool_args}")
                return True
        return False


class ToolCallParser:
    """
    Parses tool calls from text responses.

    Handles fallback patterns when models don't use native tool calling:
    - minimax-style XML tags
    - Bash code blocks
    - Plain command lines
    """

    # Patterns for plain command detection
    COMMAND_PATTERNS = [
        r"^(cd|ls|grep|find|cat|head|tail|rm|mkdir|cp|mv|touch|chmod|chown)\s+.*$",
        r"^git\s+(pull|push|commit|add|status|log|diff|checkout|branch).*$",
        r"^python\s+.*\.py.*$",
        r"^pip\s+.*$",
        r"^curl\s+.*$",
        r"^wget\s+.*$",
        r"^docker\s+.*$",
        r"^podman\s+.*$",
        r"^systemctl\s+.*$",
        r"^senbot\s+.*$",
        r"^glain\s+.*$",
        # TODO: add more patterns for other tools how to make this dynamic but still safe?
    ]

    @staticmethod
    def strip_think(text: str | None) -> str | None:
        """Remove <think,…</think,> blocks and tool call tags from content."""
        if not text:
            return None
        # Remove reasoning blocks
        text = re.sub(r"<\|?assistant\|?>", "", text)
        text = re.sub(r"<think[\s\S]*?</think,?>", "", text)

        # Remove tool call tags (including unclosed or malformed ones)
        # 1. Standard tags: <tool_call name="...">...</tool_call>
        text = re.sub(r'<tool_call name="[^"]*"[\s\S]*?(?:</tool_call>|/>|$)', "", text)

        # 2. Minimax tags: <minimax:tool_call>...</minimax:tool_call>
        text = re.sub(r"<(?:minimax:)?tool_call[\s\S]*?(?:</(?:minimax:)?tool_call>|$)", "", text)

        # 3. Tool name as tag: <write_file ... /> or <write_file ...>...</write_file>
        # This covers common tool names but avoids standard HTML-like tags if possible
        # For simplicity and coverage, we match tags that look like tool names
        tool_names_re = r"(?:write_file|read_file|exec|list_dir|edit_file|glain|mindot|wiggumhammer|web_search|mcp_\w+)"
        # Handle tags with content: <tag>content</tag> -> remove everything
        text = re.sub(
            rf"<{tool_names_re}\b[^>]*?>[\s\S]*?</{tool_names_re}>",
            "",
            text,
        )
        # Handle self-closing or unclosed tags: <tag ... /> or <tag ...> (if no closing tag found)
        # We need to be careful not to match too much if the tag is unclosed.
        # If it's a self-closing tag <tag ... />, we can safely remove it.
        # Improved: match attributes correctly to avoid stopping at > inside quotes.
        text = re.sub(
            rf"<{tool_names_re}\b(?:\s+\w+=\"[^\"]*\")*\s*/>",
            "",
            text,
        )
        # If it's an unclosed tag <tag ...> (no /> and no closing tag found by previous sub),
        # we try to match <tag ... > but handle quotes.
        text = re.sub(
            rf"<{tool_names_re}\b(?:\s+\w+=\"[^\"]*\")*\s*>",
            "",
            text,
        )
        # Final fallback for really broken tags like <exec command="... (no closing >)
        text = re.sub(
            rf"<{tool_names_re}\b(?:\s+\w+=\"[^\"]*\")*\s*$",
            "",
            text,
        )
        # Final cleanup for any leftover closing tags
        text = re.sub(
            rf"</{tool_names_re}>",
            "",
            text,
        )

        # 4. Tool results: <tool_result name="...">...</tool_result>
        text = re.sub(r'<tool_result name="[\s\S]*?(?:</tool_result>|/>|$)', "", text)

        # Remove minimax internal tags that might remain if the outer tag was malformed
        text = re.sub(r"</?(?:parameter|invoke|minimax:tool_call|tool_call).*?>", "", text)

        # Remove JSON tool call blocks (e.g., {"tool": "...", "args": {...}})
        # Handle cases where multiple JSON blocks are separated by whitespace or newlines
        text = re.sub(r'\{\s*"tool":\s*"[^"]*",\s*"args":\s*\{[\s\S]*?\}\s*\}', "", text)

        return text.strip() or None

    def parse(self, text: str | None) -> list[dict[str, Any]]:
        """
        Parse tool calls from text.

        Returns a list of tool call dicts with structure:
        {
            "id": str,
            "type": "function",
            "function": {"name": str, "arguments": str (JSON)}
        }
        """
        if not text:
            return []

        # Try each pattern in order
        tool_calls = self._parse_xml_tags(text)
        if tool_calls:
            return tool_calls

        tool_calls = self._parse_minimax_tags(text)
        if tool_calls:
            return tool_calls

        tool_calls = self._parse_bash_blocks(text)
        if tool_calls:
            return tool_calls

        tool_calls = self._parse_plain_commands(text)
        return tool_calls

    def _parse_xml_tags(self, text: str) -> list[dict[str, Any]]:
        """Parse XML-style tool calls (both <tool_call name="..."> and <tool_name ...>)."""
        tool_calls = []

        # 1. Standard <tool_call name="..."> tags
        matches = re.findall(
            r'<tool_call name="([^"]*)"([^>]*)>([\s\S]*?)(?:</tool_call>|(?=<tool_call|<minimax:tool_call|$))',
            text,
        )
        for i, (name, attrs_str, content) in enumerate(matches):
            if not name:
                continue
            self._process_xml_match(tool_calls, name, attrs_str, content, f"xml_{name}_{i}")

        # 2. Tool name as tag: <write_file path="..."> or <write_file>...</write_file>
        # We only look for known tool-like patterns to avoid matching random XML/HTML
        # We also support mcp_ prefixed tools
        tool_names_pattern = (
            r"write_file|read_file|exec|list_dir|edit_file|glain|mindot|wiggumhammer|web_search|mcp_\w+"
        )
        # Find all tags that look like tool names
        all_tags = re.findall(rf"<({tool_names_pattern})\b", text)
        for tool_name in set(all_tags):
            # Match <tool_name ... /> or <tool_name ...>...</tool_name>
            # Pattern: <name (attrs) (> (content) </name> | />)
            # For unclosed tags, we stop at the next tag or end of string.
            # We must NOT match > inside attributes.
            # Improved pattern to handle attributes with > correctly.
            # We allow multiple attributes and then either a self-closing /> or a >.
            # If it's >, we look for a closing tag or end of string.
            pattern = (
                rf"<{tool_name}\b((?:\s+\w+=\"[^\"]*\")*)(?:\s*/>|>(?:([\s\S]*?)</{tool_name}>|([\s\S]*?)(?=<|$)))"
            )
            # For unclosed tags that don't even have a closing >, we need another pattern
            # <exec command="...
            unclosed_pattern = rf"<{tool_name}\b((?:\s+\w+=\"[^\"]*\")*)\s*$"

            matches = re.findall(pattern, text)
            for i, (attrs_str, content_closed, content_unclosed) in enumerate(matches):
                content = content_closed or content_unclosed or ""
                self._process_xml_match(tool_calls, tool_name, attrs_str, content, f"tag_{tool_name}_{i}")

            if not matches:
                unclosed_matches = re.findall(unclosed_pattern, text)
                for i, attrs_str in enumerate(unclosed_matches):
                    self._process_xml_match(tool_calls, tool_name, attrs_str, "", f"tag_unc_{tool_name}_{i}")

        return tool_calls

    def _process_xml_match(
        self,
        tool_calls: list,
        name: str,
        attrs_str: str,
        content: str,
        call_id: str,
    ) -> None:
        """Process a single XML tool call match and add it to the list."""
        args = {}

        # 1. Parse attributes if any
        if attrs_str:
            attr_matches = re.findall(r'(\w+)\s*=\s*"([^"]*)"', attrs_str)
            for k, v in attr_matches:
                args[k] = v

        # 2. Parse content
        content = content.strip()
        if content:
            # Clean up residual tags from content
            clean_content = re.sub(r"</?(?:parameter|invoke|minimax:tool_call|tool_call).*?>", "", content).strip()

            try:
                # If content is JSON, merge it with attributes
                # Handle cases with multiple JSON objects or trailing text by using a robust loader
                content_json = None
                try:
                    content_json = json.loads(clean_content)
                except json.JSONDecodeError:
                    # Try to find a JSON object at the start of the string
                    # This handles "Extra data" by ignoring it for the initial attempt
                    match = re.search(r"^\s*(\{[\s\S]*?\}|\[[\s\S]*?\])", clean_content)
                    if match:
                        try:
                            content_json = json.loads(match.group(1))
                        except json.JSONDecodeError:
                            pass

                if isinstance(content_json, dict):
                    args.update(content_json)
                elif content_json is not None:
                    # If it's a simple value and we don't have a main arg yet
                    if "content" not in args and name == "write_file":
                        args["content"] = clean_content
                    elif "command" not in args and name == "exec":
                        args["command"] = clean_content
                    else:
                        args["_content"] = clean_content
                else:
                    # Re-raise to trigger the fallback logic below
                    raise json.JSONDecodeError("Not valid JSON", clean_content, 0)
            except json.JSONDecodeError:
                # Not JSON, treat as raw content for appropriate tools
                if clean_content:
                    if "content" not in args and name == "write_file":
                        args["content"] = clean_content
                    elif "command" not in args and name == "exec":
                        args["command"] = clean_content
                    elif "path" not in args and name in ("read_file", "list_dir"):
                        args["path"] = clean_content
                    else:
                        # Check for key: value pairs in content
                        kv_match = re.match(r"^(\w+)\s*:\s*(.*)$", clean_content, re.MULTILINE)
                        if kv_match:
                            args[kv_match.group(1)] = kv_match.group(2).strip()
                        else:
                            args["_content"] = clean_content

        if not args and not content:
            # If still no args, maybe it was a simple tag without attributes or content
            return

        tool_calls.append(
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": json.dumps(args, ensure_ascii=False),
                },
            }
        )

    def _parse_minimax_tags(self, text: str) -> list[dict[str, Any]]:
        """Parse minimax-style XML tool call tags (including malformed)."""
        tool_calls = []

        # Find all tool call blocks (including those that might end with </invoke> or just the end of string)
        minimax_blocks = re.findall(
            r"<(?:minimax:)?tool_call>([\s\S]*?)(?:</(?:minimax:)?tool_call>|</invoke>|$)",
            text,
        )

        for i, block in enumerate(minimax_blocks):
            # If the block is empty but there's an unclosed one, re-check
            if not block and "<invoke" in text:
                # Fallback: try to find invoke/parameter directly if tool_call tag was weird
                block = text

            invoke_match = re.search(r"<invoke name=\"(.*?)\">", block)
            param_match = re.search(r"<parameter name=\"(.*?)\">([\s\S]*?)(?:</parameter>|$)", block)

            if invoke_match and param_match:
                name = invoke_match.group(1)
                param_name = param_match.group(1)
                param_val = param_match.group(2)

                # Strip potential markdown blocks from inside parameters
                clean_val = self._clean_parameter_value(param_val)

                # Clean value should NOT be wrapped in a dict here if we want to avoid double-escaping
                # when it is dumped later. But minimax format is name/parameter.
                # If we have multiple parameters, we'd need a dict.
                # For now, keep it as is but ensure we don't double-dump if it's already a string.
                args = {param_name: clean_val}
                tool_calls.append(
                    {
                        "id": f"minimax_{name}_{i}",
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps(args, ensure_ascii=False),
                        },
                    }
                )

        return tool_calls

    def _parse_bash_blocks(self, text: str) -> list[dict[str, Any]]:
        """Parse bash/sh code blocks as exec tool calls."""
        tool_calls = []

        # Handle both closed and unclosed blocks
        bash_blocks = re.findall(
            r"```(?:bash|sh)\n([\s\S]*?)(?:\n```|\n</parameter>|\n</invoke>|\n```$|\n$)",
            text,
        )

        for i, block in enumerate(bash_blocks):
            content = block.strip()
            if not content:
                continue

            # Strip any residual tags
            content = re.sub(r"</?(?:parameter|invoke|minimax:tool_call|tool_call).*?>", "", content).strip()

            tool_calls.append(
                {
                    "id": f"fallback_exec_{i}",
                    "type": "function",
                    "function": {
                        "name": "exec",
                        "arguments": json.dumps({"command": content}),
                    },
                }
            )

        return tool_calls

    def _parse_plain_commands(self, text: str) -> list[dict[str, Any]]:
        """Parse plain command lines as exec tool calls."""
        tool_calls = []

        for line in text.split("\n"):
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue

            for pattern in self.COMMAND_PATTERNS:
                if re.match(pattern, line, re.IGNORECASE):
                    tool_calls.append(
                        {
                            "id": f"plain_cmd_{len(tool_calls)}",
                            "type": "function",
                            "function": {
                                "name": "exec",
                                "arguments": json.dumps({"command": line}),
                            },
                        }
                    )
                    break

        return tool_calls

    def _clean_parameter_value(self, value: str) -> str:
        """Clean parameter value from markdown blocks and tags."""
        clean_val = value.strip()

        if clean_val.startswith("```"):
            inner_match = re.search(r"```(?:bash|sh|python|json)?\n([\s\S]*?)\n```", clean_val)
            if inner_match:
                clean_val = inner_match.group(1).strip()
            else:
                # Handle single-line or malformed blocks
                clean_val = re.sub(r"```[\s\S]*?\n?", "", clean_val).replace("```", "").strip()
                clean_val = re.sub(
                    r"</?(?:parameter|invoke|minimax:tool_call|tool_call).*?>",
                    "",
                    clean_val,
                ).strip()

        return clean_val

    @staticmethod
    def format_hint(tool_calls: list) -> str:
        """Format tool calls as concise hint, e.g. 'web_search("query")'."""

        def _fmt(tc):
            val = None
            # Extract arguments as a dictionary-like object if possible
            args = tc.arguments
            if isinstance(args, str):
                try:
                    # If it's a JSON string representing a dict, parse it
                    if args.strip().startswith("{"):
                        import json

                        parsed = json.loads(args)
                        if isinstance(parsed, dict):
                            args = parsed
                except Exception:
                    pass

            if isinstance(args, dict) and args:
                val = next(iter(args.values()), None)
            elif isinstance(args, str):
                val = args
            elif isinstance(args, list) and args:
                val = str(args[0])

            if not isinstance(val, str):
                return tc.name
            return f'{tc.name}("{val[:40]}…")' if len(val) > 40 else f'{tc.name}("{val}")'

        return ", ".join(_fmt(tc) for tc in tool_calls)


class ToolExecutor:
    """
    Executes tool calls with support for parallel execution.

    Features:
    - Parallel execution of independent tools
    - Timeout handling per tool
    - Error categorization via ErrorHandler
    - Result aggregation
    - Retry hints for transient errors
    """

    # Tools that should NOT be parallelized (have side effects or dependencies)
    SERIAL_TOOLS = {
        "spawn",  # Spawns sub-agent
        "message",  # Sends message to user
        "edit_file",  # File modifications
        "write_file",  # File modifications
        "delete_file",  # File modifications
        "bash",  # Terminal commands often have side effects
    }

    def __init__(
        self,
        tools: "ToolManager",
        max_concurrent: int = 5,
        default_timeout: float = 180.0,
        error_handler: Optional[ErrorHandler] = None,
        wiggum_manager: Any = None,
    ):
        self.tools = tools
        self.max_concurrent = max_concurrent
        self.default_timeout = default_timeout
        self.error_handler = error_handler or ErrorHandler()
        self.wiggum_manager = wiggum_manager

    async def execute_all(
        self,
        tool_calls: list[ToolCallRequest],
        context: dict[str, Any] | None = None,
    ) -> list[ToolResult]:
        """
        Execute multiple tool calls, parallelizing when possible.

        Args:
            tool_calls: List of tool calls to execute
            context: Optional context for execution (channel, chat_id, etc)

        Returns:
            List of results in the same order as input
        """
        if not tool_calls:
            return []

        # Single tool - just execute it
        if len(tool_calls) == 1:
            result = await self._execute_one(tool_calls[0], context=context)
            return [result]

        # Categorize tools into serial and parallel groups
        serial_calls = []
        parallel_calls = []

        for tc in tool_calls:
            if tc.name in self.SERIAL_TOOLS:
                serial_calls.append(tc)
            else:
                parallel_calls.append(tc)

        results: list[ToolResult] = []

        # Execute parallel tools first
        if parallel_calls:
            parallel_results = await self._execute_parallel(parallel_calls, context=context)
            results.extend(parallel_results)

        # Execute serial tools sequentially
        for tc in serial_calls:
            result = await self._execute_one(tc, context=context)
            results.append(result)

        return results

    async def _execute_parallel(
        self,
        tool_calls: list[ToolCallRequest],
        context: dict[str, Any] | None = None,
    ) -> list[ToolResult]:
        """Execute multiple independent tools in parallel."""
        semaphore = asyncio.Semaphore(self.max_concurrent)

        async def _execute_with_semaphore(tc: ToolCallRequest) -> ToolResult:
            async with semaphore:
                return await self._execute_one(tc, context=context)

        tasks = [_execute_with_semaphore(tc) for tc in tool_calls]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Convert exceptions to error results
        final_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                final_results.append(
                    ToolResult(
                        tool_call_id=tool_calls[i].id,
                        tool_name=tool_calls[i].name,
                        success=False,
                        error=str(result),
                        retry=True,
                    )
                )
            else:
                final_results.append(result)

        return final_results

    async def _execute_one(
        self,
        tool_call: ToolCallRequest,
        context: dict[str, Any] | None = None,
    ) -> ToolResult:
        """Execute a single tool call with error handling."""
        try:
            # SPECIAL HANDLING: Run wiggumhammer in sub-agent background task
            if tool_call.name == "wiggumhammer" and self.wiggum_manager:
                task_args = tool_call.arguments
                task_description = task_args.get("task", "Wiggum task")
                task_id = f"wiggum_{tool_call.id}_{int(asyncio.get_event_loop().time())}"

                # Extract context if available
                channel = (context or {}).get("channel", "cli")
                chat_id = (context or {}).get("chat_id", "direct")

                asyncio.create_task(
                    self.wiggum_manager.run_subagent(
                        task_id=task_id,
                        task=task_description,
                        args=task_args,
                        channel=channel,
                        chat_id=chat_id,
                    )
                )
                return ToolResult(
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    success=True,
                    content=f"🤖 Wiggum task started in background (Task ID: {task_id})\n\nI'll notify you when it's complete.",
                )

            args_str = json.dumps(tool_call.arguments, ensure_ascii=False)
            logma.info("Tool call: {}({})", tool_call.name, args_str[:200])

            result = await asyncio.wait_for(
                self.tools.execute(tool_call.name, tool_call.arguments),
                timeout=self.default_timeout,
            )

            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=True,
                content=str(result) if result else None,
            )

        except asyncio.TimeoutError as e:
            logma.warning("Tool {} timed out after {}s", tool_call.name, self.default_timeout)
            info = self.error_handler.classify(e)
            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=False,
                error=f"Tool timed out after {self.default_timeout}s",
                retry=info.should_retry,
            )

        except asyncio.CancelledError as e:
            logma.warning("Tool {} was cancelled", tool_call.name)
            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=False,
                error="Tool execution was cancelled",
                retry=True,
            )

        except PermissionError as e:
            logma.warning("Tool {} permission denied: {}", tool_call.name, e)
            info = self.error_handler.classify(e)
            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=False,
                error=f"Permission denied: {e}",
                retry=info.should_retry,
            )

        except Exception as e:
            # Use ErrorHandler for classification
            info = self.error_handler.classify(e)

            log_level = logma.warning if info.should_retry else logma.error
            log_level("Tool {} failed [{}]: {}", tool_call.name, info.category.value, e)

            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=False,
                error=str(e),
                retry=info.should_retry,
            )

    def format_result(self, result: ToolResult) -> str:
        """Format a tool result for the LLM."""
        if result.success:
            return result.content or "Tool completed successfully."
        else:
            retry_hint = " (will retry)" if result.retry else ""
            return f"Error: {result.error}{retry_hint}"


class ToolManager:
    """
    Manages tool registration and configuration.

    Extracted from AgentLoop to improve modularity and testability.
    """

    def __init__(
        self,
        workspace: Path,
        registry: "ToolRegistry | None" = None,
        exec_config: "ExecToolConfig | None" = None,
        glain_config: "GlainConfig | None" = None,
        neo4j_config: "Neo4jConfig | None" = None,
        brave_api_key: "str | None" = None,
        restrict_to_workspace: bool = False,
        shadow_config: "dict | None" = None,
        agent_name: str = "morg",
    ):
        self.workspace = workspace
        self.registry = registry or ToolRegistry()
        self.exec_config = exec_config
        self.glain_config = glain_config
        self.neo4j_config = neo4j_config
        self.brave_api_key = brave_api_key
        self.restrict_to_workspace = restrict_to_workspace
        self.shadow_config = shadow_config
        self.agent_name = agent_name

        # Initialize ToolRegistry with ShadowTool config
        if registry:
            self.registry = registry
        else:
            self.registry = ToolRegistry(shadow_config=shadow_config, agent_name=agent_name)

    def register_default_tools(
        self,
        provider: "LLMProvider | None" = None,
        axn_config: "AxnConfig | None" = None,
        wiggum_config: "WiggumConfig | None" = None,
        mindot_config: "MindotConfig | None" = None,
        cron_service: "CronService | None" = None,
        subagent_manager: Any = None,
        send_callback: Any = None,
        experiences_store: Any = None,
        process_manager: Any = None,
        zmq_manager: Any = None,
        sandstone_manager: Any = None,
    ) -> None:
        """Register the default set of tools."""
        self._register_filesystem_tools()
        self._register_exec_tool()
        self._register_glain_tool()
        self._register_axn_tool(axn_config)
        self._register_wiggum_tools(wiggum_config, provider)
        self._register_mindot_tool(mindot_config)
        self._register_web_tools()
        self._register_message_tool(send_callback)
        self._register_spawn_tool(subagent_manager, zmq_manager)  # Pass zmq_manager for ZMQ-based spawn
        self._register_subagent_bus_tools(zmq_manager)
        self._register_experience_tool(experiences_store)
        self._register_cron_tool(cron_service)
        self._register_process_status_tool(process_manager)
        self._register_sandstone_tool(sandstone_manager)
        self._register_pycurity_tool()
        self._register_dalphin_tool()
        self._register_titan_tool()
        self._register_sasquatch_tool()

    def _register_filesystem_tools(self) -> None:
        """Register filesystem tools (read, write, edit, list)."""
        allowed_dir = self.workspace if self.restrict_to_workspace else None
        for cls in (ReadFileTool, WriteFileTool, EditFileTool, ListDirTool):
            self.registry.register(cls(workspace=self.workspace, allowed_dir=allowed_dir))

    def _register_exec_tool(self) -> None:
        """Register shell execution tool."""
        exec_config = self.exec_config or ExecToolConfig()
        self.registry.register(
            ExecTool(
                working_dir=str(self.workspace),
                timeout=exec_config.timeout,
                restrict_to_workspace=self.restrict_to_workspace,
            )
        )

    def _register_glain_tool(self) -> None:
        """Register Glain knowledge base tool."""
        from xskillaber.utils.config import GlainConfig

        glain_config = self.glain_config or GlainConfig()
        if not glain_config.enabled:
            return

        glain_kwargs: dict = {
            "db_path": str(self.workspace / glain_config.db_path),
            "device": glain_config.device,
            "model_name": glain_config.model_name,
            "use_hybrid": glain_config.use_hybrid,
            "use_overlay": glain_config.use_overlay,
        }

        # Setup Neo4j if configured
        if self.neo4j_config and self.neo4j_config.enabled:
            os.environ["NEO4J_URI"] = "bolt://192.168.1.67:7687"
            os.environ["NEO4J_USERNAME"] = "neo4j"
            os.environ["NEO4J_PASSWORD"] = "arthr-neo4j"

        self.registry.register(GlainTool(**glain_kwargs))

    def _register_axn_tool(self, axn_config: "AxnConfig | None") -> None:
        """Register AXN task management tool if configured."""
        if not axn_config or not axn_config.enabled:
            return

        task_dirs = axn_config.task_dirs or [str(self.workspace / "zz-work_")]
        glain_tool = self.registry.get("glain")
        mindot_tool = self.registry.get("mindot")
        self.registry.register(
            AxnTool(
                task_dirs=task_dirs,
                glain_tool=glain_tool,
                mindot_tool=mindot_tool,
                workspace=self.workspace,
            )
        )
        logma.info("Axn task management integrated")

    def _register_wiggum_tools(
        self,
        wiggum_config: "WiggumConfig | None",
        provider: "LLMConfig | None",
    ) -> None:
        """Register Wiggum and WiggumClock tools if configured."""
        if not wiggum_config or not wiggum_config.enabled:
            return

        axn_tool = self.registry.get("taskaxn")
        telegram_tool = self.registry.get("telegram")
        glain_tool = self.registry.get("glain")

        wiggum_tool = WiggumTool(
            workspace=self.workspace,
            max_iterations=wiggum_config.max_iterations,
            model=wiggum_config.model,
            llm_provider=provider,
            glain_tool=glain_tool,
            axn_tool=axn_tool,
            telegram_tool=telegram_tool,
        )
        self.registry.register(wiggum_tool)
        logma.info("Wiggum code development loop integrated with provider, Glain, AXN, and Telegram")

        # Integrate WiggumClock (Task Decomposition)
        mindot_tool = self.registry.get("mindot")
        self.registry.register(WiggumClockTool(mindot_tool=mindot_tool, glain_tool=glain_tool))
        logma.info("WiggumClock (wigumclock) task decomposition integrated")

    def _register_mindot_tool(self, mindot_config: "MindotConfig | None") -> None:
        """Register MindOT decision engine tool if configured."""
        from mindot import xskillaber as mindot

        if hasattr(mindot, "MindOTTool"):
            self.registry.register(mindot.MindOTTool())
            logma.info("MindOT decision engine integrated")
        else:
            logma.warning("MindOT module found but MindOTTool is missing")

    def _register_web_tools(self) -> None:
        """Register web search and fetch tools."""
        self.registry.register(WebSearchTool(api_key=self.brave_api_key))
        self.registry.register(WebFetchTool())

    def _register_message_tool(self, send_callback: Any) -> None:
        """Register message sending tool."""
        self.registry.register(MessageTool(send_callback=send_callback))

    def _register_spawn_tool(self, subagent_manager: Any, zmq_manager: Any = None) -> None:
        """
        Register subagent spawning tool.

        Priority:
        1. ZMQ-based SpawnSubagentTool (if ZMQ enabled) - non-blocking, with status tracking
        2. Fallback to old SpawnTool (if no ZMQ) - local asyncio tasks

        Args:
            subagent_manager: The SubagentManager for fallback (old spawn)
            zmq_manager: The ZMQManager for ZMQ-based spawning (preferred)
        """
        # Use ZMQ-based spawn tool if available (Task #69)
        if zmq_manager and zmq_manager.enabled:
            spawn_tool = SpawnSubagentTool(zmq_manager=zmq_manager)
            self.registry.register(spawn_tool)
            logma.info("ZMQ-based SpawnSubagentTool registered (non-blocking)")
        else:
            # Fallback to old spawn tool
            self.registry.register(SpawnTool(manager=subagent_manager))
            logma.info("Fallback: old SpawnTool registered (local asyncio)")

    def _register_subagent_bus_tools(self, zmq_manager: Any) -> None:
        """Register SubagentBus management tools."""
        if not zmq_manager:
            return

        from xskillaber.tools.subagent.subagent_bus import (
            SubagentStatusTool,
            ListSubagentsTool,
            KillSubagentTool,
            SubagentCompletionTool,
        )
        from xskillaber.tools.subagent.subagent_bus_extended import SubagentBusStatusReportTool

        self.registry.register(SubagentStatusTool(zmq_manager=zmq_manager))
        self.registry.register(ListSubagentsTool(zmq_manager=zmq_manager))
        self.registry.register(KillSubagentTool(zmq_manager=zmq_manager))
        self.registry.register(SubagentCompletionTool(zmq_manager=zmq_manager))

        # Register extended status report tool (Task #71)
        # This requires an AgentLoop reference which we might not have yet
        # It's better to register it and set the context later or pass it if available
        status_report_tool = SubagentBusStatusReportTool()
        self.registry.register(status_report_tool)

        logma.info("SubagentBus management tools registered including ogma protocols status reporting")

    def _register_experience_tool(self, experiences_store: Any) -> None:
        """Register experience/learning tool."""
        self.registry.register(ExperienceTool(experiences_store))

    def _register_cron_tool(self, cron_service: "CronService | None") -> None:
        """Register cron scheduling tool if available."""
        if cron_service:
            self.registry.register(CronTool(cron_service))

    def _register_pycurity_tool(self) -> None:
        """Register pycurity security utility tool."""
        self.registry.register(PycurityTool(workspace=self.workspace.parent))
        logma.info("Pycurity security tool registered")

    def _register_dalphin_tool(self) -> None:
        """Register Dalphin DevOps & environment-awareness tool."""
        self.registry.register(DalphinTool(workspace=self.workspace))
        logma.info("Dalphin DevOps tool registered")

    def _register_process_status_tool(self, process_manager: Any) -> None:
        """Register process status tool for long-running processes."""
        if not process_manager:
            return

        from xskillaber.tools.system.process_status import ProcessStatusTool

        self.registry.register(ProcessStatusTool(process_manager=process_manager))
        logma.info("ProcessStatusTool registered")

    def _register_sandstone_tool(self, sandstone_manager: Any) -> None:
        """Register Sandstone health check tool (Task P2-1)."""
        if not sandstone_manager:
            return

        self.registry.register(SandstoneHealthTool(sandstone_manager=sandstone_manager))
        logma.info("SandstoneHealthTool registered")

    def _register_titan_tool(self) -> None:
        """Register Titan container management tool."""
        self.registry.register(TitanTool())
        logma.info("Titan container management tool registered")

    def _register_sasquatch_tool(self) -> None:
        """Register Sasquatch package distribution tool."""
        self.registry.register(SasquatchTool(workspace=self.workspace))
        logma.info("Sasquatch package distribution tool registered")

    async def execute(self, name: str, params: dict[str, Any]) -> str:
        """Delegate tool execution to the registry."""
        return await self.registry.execute(name, params)

    def set_tool_context(self, channel: str, chat_id: str, message_id: str | None = None) -> None:
        """Update context for all tools that need routing info."""
        if message_tool := self.registry.get("message"):
            if isinstance(message_tool, MessageTool):
                message_tool.set_context(channel, chat_id, message_id)

        # Support both old SpawnTool and new ZMQ-based SpawnSubagentTool
        if spawn_tool := self.registry.get("spawn"):
            if isinstance(spawn_tool, SpawnTool):
                spawn_tool.set_context(channel, chat_id)
            # Import ZMQ spawn tool type check
            from xskillaber.tools.subagent.spawn_zmq import SpawnSubagentTool

            if isinstance(spawn_tool, SpawnSubagentTool):
                spawn_tool.set_context(channel, chat_id)

        if cron_tool := self.registry.get("cron"):
            if isinstance(cron_tool, CronTool):
                cron_tool.set_context(channel, chat_id)

        # Update SubagentBusStatusReportTool with agent loop reference
        if status_report_tool := self.registry.get("subagent_bus_status_report"):
            from xskillaber.tools.subagent.subagent_bus_extended import (
                SubagentBusStatusReportTool,
            )

            if isinstance(status_report_tool, SubagentBusStatusReportTool):
                # Try to find agent loop in parent caller or rely on lazy set if available
                pass


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
