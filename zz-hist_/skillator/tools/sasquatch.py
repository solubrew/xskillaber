"""
Sasquatch Tool - Package Distribution for senbot.

Provides package build, push, and pull capabilities using Sasquatch's
GitLocal distribution for seamless integration with GitVein repositories.

Integration:
    Uses Sasquatch's GitLocalDistribution for package management.
    All blocking git/build operations are wrapped in asyncio.to_thread().

Usage:
    tool = SasquatchTool()
    result = await tool.execute(action="clone", repo="senbot")
    result = await tool.execute(action="push_to_head", repo="senbot")
    result = await tool.execute(action="build", repo="senbot", distribution="wheel")
"""

import asyncio
import importlib.util
import os
from pathlib import Path
from typing import Any, Optional

from senbot.agent.tools.base import Tool


# Default GitVein fileserver path
DEFAULT_FILESERVER = "file:///mnt/overse/SBST01/vein"
DEFAULT_WORKING_BRANCH = "gamma"


def _get_default_workspace(agent: str | None = None) -> Path:
    """Get default workspace based on agent name.
    
    Uses dynamic workspace resolution via dalphin when available,
    falls back to environment-based derivation.
    
    Args:
        agent: Agent name passed via --caller argument. If provided, overrides env var.
        
    Returns:
        Path to the agent's workspace projects directory
    """
    # Try dynamic resolution via dalphin first (CODING_STANDARDS compliant)
    try:
        from dalphin import get_workspace_paths
        paths = get_workspace_paths(agent)
        return paths.get("projects_dir")
    except ImportError:
        pass
    
    # Fallback: derive from environment variable or parameter
    agent_name = agent or os.environ.get('SENBOT_AGENT_NAME', 'orin')
    
    # Try to get from environment variable if set
    env_workspace = os.environ.get(f'{agent_name.upper()}_WORKSPACE')
    if env_workspace:
        return Path(env_workspace) / "projects"
    
    # Final fallback - this is the hardcoded part we can't avoid without dalphin
    return Path(f"/home/solubrew/.{agent_name}/workspace/projects")


def _get_gitlocal_path(workspace: Path, agent: str | None = None) -> Path:
    """Get the path to sasquatch gitlocal module.
    
    Uses dynamic workspace resolution to find gitlocal.py across
    known agent workspaces.
    
    Args:
        workspace: The primary workspace Path object
        agent: Agent name to derive fallback workspace paths
        
    Returns:
        Path to gitlocal.py
        
    Raises:
        ImportError: If Sasquatch GitLocal is not found in any location
    """
    # Build list of workspaces to search using dynamic resolution
    agent_workspaces: list[Path] = []
    
    # Primary workspace (where the agent is running)
    if workspace:
        agent_workspaces.append(workspace)
    
    # Try dynamic resolution via dalphin for additional workspaces
    try:
        from dalphin import get_workspace_paths
        
        # Add known agent workspaces dynamically
        known_agents = ['morg', 'orin', 'arthr', 'gwen']
        for known_agent in known_agents:
            # Skip if same as primary
            if workspace and str(workspace) == f"/home/solubrew/.{known_agent}/workspace/projects":
                continue
            # Try to get workspace path for each known agent
            try:
                paths = get_workspace_paths(known_agent)
                ws = paths.get("projects_dir")
                if ws and ws not in agent_workspaces:
                    agent_workspaces.append(ws)
            except OSError:
                pass
    except ImportError:
        # Fallback to hardcoded paths if dalphin not available
        known_agents = ['morg', 'orin', 'arthr', 'gwen']
        for known_agent in known_agents:
            ws = Path(f"/home/solubrew/.{known_agent}/workspace/projects")
            if ws not in agent_workspaces:
                agent_workspaces.append(ws)
    
    # Search all workspaces for gitlocal.py
    for ws in agent_workspaces:
        local_path = ws / "sasquatch" / "sasquatch" / "distribution" / "gitlocal.py"
        if local_path.exists():
            return local_path
    
    # Final fallback: try to import installed package (may fail due to dependency issues)
    try:
        import sasquatch
        pkg_path = Path(sasquatch.__file__).parent / "distribution" / "gitlocal.py"
        if pkg_path.exists():
            return pkg_path
    except ImportError:
        pass
    
    # Construct search paths for error message
    searched = [str(ws / "sasquatch/sasquatch/distribution/gitlocal.py") for ws in agent_workspaces]
    raise ImportError(f"Sasquatch GitLocal not found. Searched: {searched}")


class SasquatchTool(Tool):
    """Tool for package distribution via Sasquatch GitLocal.
    
    Provides a unified interface for package distribution using the
    GitLocal workflow with GitVein repositories.
    
    Attributes:
        name: Tool identifier ("sasquatch")
        description: Human-readable description
        fileserver: GitVein fileserver URL
        workspace: Local workspace path for repositories
        working_branch: Development branch
        head_branch: Integration/release branch
    
    Example:
        >>> tool = SasquatchTool(workspace=Path("/home/solubrew/.orin/workspace/projects"))
        >>> await tool.execute(action="clone", repo="senbot")
        'Cloned senbot to /home/solubrew/.orin/workspace/projects/senbot'
    """

    def __init__(self, workspace: Path | None = None, agent: str | None = None):
        """Initialize SasquatchTool with dynamic settings.
        
        Args:
            workspace: Optional workspace path. If not provided, derives from
                      SENBOT_AGENT_NAME environment variable or defaults to ~/.orin/
            agent: Agent name from --caller argument. If provided, overrides
                  environment variable and is used to derive workspace path.
        """
        self.fileserver = DEFAULT_FILESERVER
        self.agent = agent  # Store agent for workspace derivation
        self.workspace = workspace or _get_default_workspace(agent)
        self.working_branch = DEFAULT_WORKING_BRANCH
        self.head_branch = "gamma"  # Integration branch

    @property
    def name(self) -> str:
        """Return tool name."""
        return "sasquatch"

    @property
    def description(self) -> str:
        """Return tool description."""
        return (
            "Package distribution tool using Sasquatch GitLocal workflow. "
            "Clone repos from GitVein, build/push/pull packages, manage versions. "
            "Use 'clone' to pull from fileserver, 'push' to publish to gamma, "
            "'pull' to sync from gamma, 'build' to create wheel/sdist."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        """Return JSON schema for tool parameters."""
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "clone", "sync", "push", "pull", "build",
                        "get_version", "status", "commit"
                    ],
                    "description": "Distribution action to perform"
                },
                "agent": {
                    "type": "string",
                    "description": "Agent name (e.g., 'morg', 'arthr'). REQUIRED - enforces branch workflow."
                },
                "repo": {
                    "type": "string",
                    "description": "Repository name (e.g., 'senbot', 'titan', 'sasquatch')"
                },
                "branch": {
                    "type": "string",
                    "description": "Git branch to use (default: <agent>-ws)"
                },
                "distribution": {
                    "type": "string",
                    "enum": ["wheel", "sdist", "both"],
                    "default": "wheel",
                    "description": "Package type to build"
                },
                "message": {
                    "type": "string",
                    "description": "Commit message for commit action"
                },
                "force": {
                    "type": "boolean",
                    "default": False,
                    "description": "Force push/overwrite"
                }
            },
            "required": ["action", "agent"]
        }

    def _import_gitlocal(self) -> Any:
        """Import GitLocalDistribution class.
        
        Loads the module directly to avoid full sasquatch dependency chain.
        
        Returns:
            GitLocalDistribution class
            
        Raises:
            ImportError: If Sasquatch GitLocal is not available
        """
        gitlocal_path = _get_gitlocal_path(self.workspace, self.agent)
        
        try:
            spec = importlib.util.spec_from_file_location("gitlocal_module", gitlocal_path)
            if spec is None or spec.loader is None:
                raise ImportError(f"Cannot load spec from {gitlocal_path}")
            
            gitlocal_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(gitlocal_module)
            
            return gitlocal_module.GitLocalDistribution(
                fileserver=self.fileserver,
                working_dir=str(self.workspace),
                working_branch=self.working_branch,
                head_branch=self.head_branch
            )
        except FileNotFoundError:
            raise ImportError(
                f"Sasquatch GitLocal not found at {gitlocal_path}. "
                "Ensure sasquatch is cloned to projects/."
            )
        except Exception as e:
            raise ImportError(f"Failed to load Sasquatch GitLocal: {e}")

    def _validate_repo(self, repo: Optional[str], repo_path: Optional[Path]) -> None:
        """Validate repository parameters.
        
        Args:
            repo: Repository name
            repo_path: Full path to repository
            
        Raises:
            ValueError: If repository is not found or path doesn't exist
        """
        if not repo:
            raise ValueError("repo parameter is required")
        
        if repo_path and not repo_path.exists():
            raise ValueError(
                f"Repository not found at {repo_path}. Use 'clone' action first."
            )

    async def execute(
        self,
        action: str,
        agent: str,
        repo: Optional[str] = None,
        branch: Optional[str] = None,
        distribution: str = "wheel",
        message: Optional[str] = None,
        force: bool = False,
        **kwargs
    ) -> str:
        """Execute Sasquatch distribution action.
        
        Args:
            action: Action to perform (clone, push, pull, build, etc.)
            agent: Agent name (REQUIRED). Enforces branch workflow.
                   Only pushes to <agent>-ws, never to gamma.
            repo: Repository name (required for most actions)
            branch: Git branch to use (auto-set to <agent>-ws)
            distribution: Package type to build (wheel/sdist/both)
            message: Commit message (required for commit action)
            force: Force push/overwrite
            
        Returns:
            Result string from the operation
            
        Raises:
            ImportError: If Sasquatch is not available
            ValueError: If required parameters are missing or invalid
            RuntimeError: If the operation fails
            
        Note:
            This tool ENFORCES the workflow rule: agent always works on
            <agent>-ws branch, pushes to GitVein on <agent>-ws, and never
            directly to gamma. The USER merges from <agent>-ws to gamma.
        """
        # Validate agent - this is mandatory and enforces the workflow
        if not agent:
            raise ValueError(
                "agent parameter is REQUIRED. "
                "This enforces the workflow: agent works on <agent>-ws branch, "
                "pushes to GitVein on <agent>-ws, never to gamma."
            )
        
        # Update workspace if agent is provided and differs from stored agent
        if agent and agent != self.agent:
            self.agent = agent
            self.workspace = _get_default_workspace(agent)
        
        # Enforce branch is always <agent>-ws
        working_branch = f"{agent}-ws"
        
        gitlocal = self._import_gitlocal()
        branch = branch or working_branch
        
        # Double-check we're not trying to push to gamma (any form)
        if branch in ("gamma", "gamma-ws"):
            raise ValueError(
                "Cannot use 'gamma' or 'gamma-ws' branch. "
                "AGENT workflow: push to <agent>-ws only (e.g., 'morg-ws'). "
                "USER merges from <agent>-ws to gamma."
            )
        
        repo_path = self.workspace / repo if repo else None

        # Actions that don't require repo
        if action == "clone":
            if not repo:
                raise ValueError("repo parameter required for clone action")
            
            result = await asyncio.to_thread(
                gitlocal.clone, repo, branch=working_branch
            )
            return f"Cloned {repo} to {result} (branch: {working_branch})"

        # Validate repo for other actions
        self._validate_repo(repo, repo_path)

        # Execute action
        if action == "sync":
            result = await asyncio.to_thread(
                gitlocal.sync, repo_path, branch=working_branch
            )
            return f"Synced {repo} ({working_branch})"

        if action == "push":
            # Enforce: only push to <agent>-ws, never gamma
            target_branch = working_branch
            # Get commit hash BEFORE push
            commit_hash = await asyncio.to_thread(
                gitlocal.get_commit_hash, repo_path, short=True
            )
            result = await asyncio.to_thread(
                gitlocal.push, repo_path, branch=target_branch, force=force
            )
            return f"Pushed {repo} -> origin/{target_branch} | Commit: {commit_hash}"

        if action == "pull":
            # Pull from <agent>-ws (not gamma)
            target_branch = working_branch
            result = await asyncio.to_thread(
                gitlocal.pull, repo_path, branch=target_branch, force=force
            )
            return f"Pulled origin/{target_branch} -> {working_branch}"

        if action == "build":
            artifact, version = await asyncio.to_thread(
                gitlocal.build_package,
                repo_path,
                distribution=distribution,
                output_dir=str(repo_path / "dist")
            )
            return f"Built {distribution}: {artifact.name} (v{version})"

        if action == "get_version":
            version = await asyncio.to_thread(
                gitlocal.get_version_from_git, repo_path
            )
            commit = await asyncio.to_thread(
                gitlocal.get_commit_hash, repo_path, short=True
            )
            return f"Version: {version} | Commit: {commit}"

        if action == "status":
            status = await asyncio.to_thread(gitlocal.status, repo_path)
            current_branch = await asyncio.to_thread(
                gitlocal.get_current_branch, repo_path
            )
            files = status.get('modified', [])
            return (
                f"Branch: {current_branch}\n"
                f"Dirty: {status.get('is_dirty', False)}\n"
                f"Files: {files or 'None'}"
            )

        if action == "commit":
            if not message:
                raise ValueError("message parameter required for commit action")
            
            commit_hash = await asyncio.to_thread(
                gitlocal.add_all_and_commit, repo_path, message
            )
            return f"Committed: {commit_hash}"

        if action == "push":
            # Get commit hash BEFORE push
            commit_hash = await asyncio.to_thread(
                gitlocal.get_commit_hash, repo_path, short=True
            )
            result = await asyncio.to_thread(
                gitlocal.push, repo_path, branch=branch, force=force
            )
            return f"Pushed to origin/{branch} | Commit: {commit_hash}"

        return f"Unknown action: {action}"


async def quick_distribute(action: str, repo: Optional[str] = None, **kwargs) -> str:
    """Quick distribution helper.
    
    Convenience function for simple distribution operations.
    
    Args:
        action: Action to perform
        repo: Repository name
        **kwargs: Additional arguments
        
    Returns:
        Result string from operation
    """
    tool = SasquatchTool()
    return await tool.execute(action=action, repo=repo, **kwargs)
