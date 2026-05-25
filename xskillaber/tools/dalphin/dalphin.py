# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
"""
---
<(META)>:
    docid:
    name:
    description: >
        DalphinTool — DevOps & environment-awareness tool for senbot.

        Wraps the `dalphin` module to give the agent full visibility into:
        - Workspace and project locations (agent-aware, follows --name)
        - Python environments in /home/solubrew/ENVs/
        - Symlink health
        - Backup / rclone sync status
        - Credential/pycurity key listing
    version: 0.0.0.0.0.0
    authority: filesystem
    security: seclvl2
    <(WT)>: -32
"""

# -*- coding: utf-8 -*
# ======================================Standard Library Modules======================================================||
from os.path import abspath, dirname, join
import datetime as dt
import json
from pathlib import Path
from typing import Any

# ======================================3rd Party Library Modules=====================================================||

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor import kahndor
from kahndor.logma import Logma
from xskillaber.tools.base import Tool
from xskillaber.tools.mixins import ToolValidationMixin, ToolSchemaMixin

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
PXCFG = join(here, "_data_", "dalphin.yaml")


class DalphinTool(Tool, ToolValidationMixin, ToolSchemaMixin):
    """DevOps & environment-awareness tool powered by dalphin."""

    def __init__(self, workspace: Path | None = None):
        super().__init__()
        # workspace is the agent's workspace dir (e.g. ~/.senbot/workspace or ~/.mybot/workspace)
        self._workspace = Path(workspace).expanduser().resolve() if workspace else None

    # ------------------------------------------------------------------
    # Tool abstract properties
    # ------------------------------------------------------------------

    @property
    def name(self) -> str:
        return "dalphin"

    @property
    def description(self) -> str:
        return (
            "DevOps and environment-awareness tool. "
            "Use it to discover projects, inspect Python environments, check symlinks, "
            "view backup/sync status, list credentials, and get the full map of "
            "workspace and import-file management locations.\n\n" + _ACTIONS
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": (
                        "Action to perform. One of: info, agent, discover, "
                        "envs_list, envs_info, envs_rebuild, symlinks_list, "
                        "symlinks_check, sync_status, backup_create, "
                        "credentials_list, workspace_paths."
                    ),
                },
                "env": {
                    "type": "string",
                    "description": "Environment name (required for envs_info, envs_rebuild).",
                },
                "agent": {
                    "type": "string",
                    "description": "Override agent detection ('arthr' or 'gwen').",
                },
            },
            "required": ["action"],
        }

    async def execute(self, **kwargs: Any) -> str:
        action = kwargs.get("action", "").strip()
        if not action:
            return "❌ dalphin: 'action' parameter is required.\n\n" + _ACTIONS

        try:
            # Pop action from kwargs to avoid duplicate argument error
            kwargs.pop("action", None)
            return await self._dispatch(action, **kwargs)
        except ImportError:
            return "❌ dalphin module not found. " "Install it with: pip install dalphin"
        except Exception as exc:
            return f"❌ dalphin error ({action}): {exc}"

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _agent_name(self, kwargs: dict) -> str | None:
        """Return explicit agent override or derive from workspace path."""
        if "agent" in kwargs:
            return kwargs["agent"]
        if self._workspace:
            # ~/.mybot/workspace → agent name is "mybot" (without dot)
            name = self._workspace.parent.name.lstrip(".")
            if name not in ("senbot", ""):
                return name
        return None

    def _get_workspace_paths(self, agent_override: str | None = None) -> dict:
        import dalphin

        if agent_override:
            # Patch dalphin's workspace resolution to honour --name
            home = Path.home()
            dot_name = agent_override if agent_override.startswith(".") else f".{agent_override}"
            workspace_root = home / dot_name
            return {
                "agent": agent_override,
                "workspace_root": workspace_root,
                "projects_dir": workspace_root / "workspace" / "projects",
                "skills_dir": workspace_root / "workspace" / "skills",
                "config_file": workspace_root / "config.json",
            }
        return dalphin.get_workspace_paths()

    async def _dispatch(self, action: str, **kw) -> str:
        import dalphin

        agent_override = self._agent_name(kw)

        # ── workspace_paths ───────────────────────────────────────────
        if action == "workspace_paths":
            paths = self._get_workspace_paths(agent_override)
            result = {k: str(v) for k, v in paths.items()}
            # Enrich with senbot workspace if available
            if self._workspace:
                result["senbot_workspace"] = str(self._workspace)
                result["senbot_data_dir"] = str(self._workspace.parent)
                result["senbot_sessions_dir"] = str(self._workspace.parent / "sessions")
                result["senbot_pycurity_dir"] = str(self._workspace.parent / "pycurity")
                result["senbot_media_dir"] = str(self._workspace.parent / "media")
                result["senbot_skills_dir"] = str(self._workspace / "skills")
                result["senbot_memory_dir"] = str(self._workspace / "memory")
            return json.dumps(result, indent=2)

        # ── agent ─────────────────────────────────────────────────────
        if action == "agent":
            paths = self._get_workspace_paths(agent_override)
            result = {k: str(v) for k, v in paths.items()}
            return json.dumps(result, indent=2)

        # ── info ──────────────────────────────────────────────────────
        if action == "info":
            info = dalphin.get_system_info(agent_override)
            info = {k: str(v) if isinstance(v, Path) else v for k, v in info.items()}
            if self._workspace:
                info["senbot_workspace"] = str(self._workspace)
                info["senbot_data_dir"] = str(self._workspace.parent)
            return json.dumps(info, indent=2)

        # ── discover ──────────────────────────────────────────────────
        if action == "discover":
            projects = dalphin.discover_projects(agent_override)
            return json.dumps(projects, indent=2)

        # ── envs_list ─────────────────────────────────────────────────
        if action == "envs_list":
            envs = dalphin.list_environments()
            return json.dumps(envs, indent=2)

        # ── envs_info ─────────────────────────────────────────────────
        if action == "envs_info":
            env = kw.get("env")
            if not env:
                return "❌ envs_info requires env=<name>"
            packages = dalphin.get_env_packages(env)
            shown = packages[:30]
            extra = len(packages) - 30
            lines = [f"Environment: {env}", f"Packages ({len(packages)}):"]
            lines += [f"  {p}" for p in shown]
            if extra > 0:
                lines.append(f"  ... and {extra} more")
            return "\n".join(lines)

        # ── envs_rebuild ──────────────────────────────────────────────
        if action == "envs_rebuild":
            env = kw.get("env")
            if not env:
                return "❌ envs_rebuild requires env=<name>"
            ok = dalphin.rebuild_environment(env)
            return f"✅ Rebuild succeeded for '{env}'" if ok else f"❌ Rebuild failed for '{env}'"

        # ── symlinks_list ─────────────────────────────────────────────
        if action == "symlinks_list":
            syms = dalphin.find_symlinks(agent_override)
            return json.dumps(syms, indent=2)

        # ── symlinks_check ────────────────────────────────────────────
        if action == "symlinks_check":
            result = dalphin.check_symlinks(agent_override)
            return json.dumps(result, indent=2)

        # ── sync_status ───────────────────────────────────────────────
        if action == "sync_status":
            return json.dumps(dalphin.get_sync_status(), indent=2)

        # ── backup_create ─────────────────────────────────────────────
        if action == "backup_create":
            ok = dalphin.create_backup()
            return "✅ Backup dry-run completed." if ok else "❌ Backup dry-run failed."

        # ── credentials_list ──────────────────────────────────────────
        if action == "credentials_list":
            creds = dalphin.list_credentials()
            return json.dumps(creds, indent=2)

        return f"❌ Unknown action '{action}'.\n\n" + _ACTIONS


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
