# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
"""
---
<(META)>:
        docid:
        name:
        description: >
            Skills loader for agent capabilities.
        # FUTURE: Migrate to ladyol/agent/skills.py for production use
        # FUTURE: Import from ladyol.agent.skills import SkillsLoader
        version: 0.0.0.0.0.0
        authority: filesystem
        security: seclvl2
        <(WT)>: -32
"""

# -*- coding: utf-8 -*
# ======================================Standard Library Modules======================================================||
from os.path import dirname, join
import datetime as dt
import json
import os
import re
import shutil
from pathlib import Path

# ======================================3rd Party Library Modules=====================================================||
from loguru import logger

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor import kahndor
from kahndor.logma import Logma
from pycurity.pyhash import self_hashing_function
from senbot.config.schema import GlainConfig
from glain import ContextEngine

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", ".yaml")


# Default builtin skills directory (relative to this file)
BUILTIN_SKILLS_DIR = Path(__file__).parent.parent / "skills"


def get_file_hash(filepath: str) -> str:
    """Get SHA256 hash of file content for change detection using pycurity self-hashing function."""
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()
    return self_hashing_function(lambda: content)


class SkillsLoader:
    """
    Loader for agent skills.

    Skills are markdown files (SKILL.md) that teach the agent how to use
    specific tools or perform certain tasks.
    """

    def __init__(
        self,
        workspace: Path,
        builtin_skills_dir: Path | None = None,
        glain_config: GlainConfig | None = None,
    ):
        self.workspace = workspace
        self.workspace_skills = workspace / "skills"
        self.builtin_skills = builtin_skills_dir or BUILTIN_SKILLS_DIR
        self.glain_config = glain_config
        self._cache_skills: list[dict[str, str]] | None = None
        self._cache_metadata: dict[str, dict] = {}
        self._cache_summary: str | None = None
        self._skills_indexed = False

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
        if self._cache_skills is None:
            skills = []

            # Workspace skills (highest priority)
            if self.workspace_skills.exists():
                for skill_dir in self.workspace_skills.iterdir():
                    if skill_dir.is_dir():
                        skill_file = skill_dir / "SKILL.md"
                        if skill_file.exists():
                            skills.append({"name": skill_dir.name, "path": str(skill_file), "source": "workspace"})

            # Built-in skills
            if self.builtin_skills and self.builtin_skills.exists():
                for skill_dir in self.builtin_skills.iterdir():
                    if skill_dir.is_dir():
                        skill_file = skill_dir / "SKILL.md"
                        if skill_file.exists() and not any(s["name"] == skill_dir.name for s in skills):
                            skills.append({"name": skill_dir.name, "path": str(skill_file), "source": "builtin"})
            self._cache_skills = skills

        skills = self._cache_skills

        # Filter by requirements
        if filter_unavailable:
            return [s for s in skills if self._check_requirements(self._get_skill_meta(s["name"]))]
        return skills

    def load_skill(self, name: str) -> str | None:
        """
        Load a skill by name.

        Args:
            name: Skill name (directory name).

        Returns:
            Skill content or None if not found.
        """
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
            match = re.match(r"^---\n.*?\n---\n", content, re.DOTALL)
            if match:
                return content[match.end() :].strip()
        return content

    def _parse_senbot_metadata(self, raw: str) -> dict:
        """Parse skill metadata JSON from frontmatter (supports senbot and openclaw keys)."""
        try:
            data = json.loads(raw)
            return data.get("senbot", data.get("openclaw", {})) if isinstance(data, dict) else {}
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
        """Get senbot metadata for a skill (cached in frontmatter)."""
        meta = self.get_skill_metadata(name) or {}
        return self._parse_senbot_metadata(meta.get("metadata", ""))

    def get_always_skills(self) -> list[str]:
        """Get skills marked as always=true that meet requirements."""
        result = []
        for s in self.list_skills(filter_unavailable=True):
            meta = self.get_skill_metadata(s["name"]) or {}
            skill_meta = self._parse_senbot_metadata(meta.get("metadata", ""))
            if skill_meta.get("always") or meta.get("always"):
                result.append(s["name"])
        return result

    def get_skill_metadata(self, name: str) -> dict | None:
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

        self._cache_metadata[name] = metadata
        return metadata

    async def index_skills_to_glain(self) -> bool:
        """
        Index skills into Glain for similarity search.
        Only indexes skills that are new or have been modified since last index.

        Returns True if successful, False otherwise.
        """
        # try:
        # Import glain only when needed

        # Initialize Glain
        glain_db_path = self.glain_config.db_path or (self.workspace.parent / "glain.db")
        glain = ContextEngine(db_path=str(glain_db_path))

        # Get existing indexed skills from Glain using list_docs
        # (query with empty text doesn't work for fetching all)
        all_docs = glain.list_docs(limit=1000)
        indexed_skills: dict[str, dict] = {}
        for doc in all_docs:
            meta = doc.get("metadata", {})
            if meta.get("type") == "skill":
                name = meta.get("name")
                if name:
                    indexed_skills[name] = {
                        "indexed_at": meta.get("indexed_at", 0),
                        "content_hash": meta.get("content_hash", ""),
                    }

        logger.debug(f"Found {len(indexed_skills)} indexed skills in Glain: {list(indexed_skills.keys())}")

        # Get all skills
        skills = self.list_skills(filter_unavailable=False)

        # Track stats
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

            # Get stored hash for this skill
            stored_data = indexed_skills.get(name, {})
            stored_hash = stored_data.get("content_hash", "")

            # Skip if content hash unchanged (handles mtime edge cases)
            if stored_hash and current_hash == stored_hash:
                skipped_count += 1
                logger.debug(f"Skipping unchanged skill (hash match): {name}")
                continue

            # Load skill content
            content = self.load_skill(name)
            if not content:
                continue

            # Get metadata
            meta = self.get_skill_metadata(name)
            skill_meta = self._parse_senbot_metadata(meta.get("metadata", ""))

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

Full skill content available in SKILL.md at {path}"""

            # Add to Glain with metadata (including hash for robust change detection)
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

            indexed_count += 1
            logger.debug(f"Indexed skill '{name}' to Glain (mtime: {skill_mtime})")

        self._skills_indexed = True
        if indexed_count > 0 or skipped_count > 0:
            logger.info(f"Indexed {indexed_count} skills to Glain, skipped {skipped_count} unchanged")
        return True

        # except ImportError:
        #     logger.warning("Glain not available, skipping skill indexing")
        #     return False
        # except Exception as e:
        #     logger.error(f"Failed to index skills to Glain: {e}")
        #     return False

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
            use_hybrid: Whether to use hybrid search (vector + FTS5).

        Returns:
            List of skill names ranked by relevance.
        """
        # try:
        # Import glain only when needed
        from glain import ContextEngine

        if not self.glain_config or not self.glain_config.enabled:
            # Fallback to always skills
            return self.get_always_skills()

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

        # except ImportError:
        #     logger.warning("Glain not available, falling back to always skills")
        #     return self.get_always_skills()
        # except Exception as e:
        #     logger.error(f"Failed to query skills from Glain: {e}")
        #     # Fallback to always skills
        #     return self.get_always_skills()


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
