"""Task progress update tool for subagents."""

import yaml
from pathlib import Path
from typing import Any

from senbot.agent.tools.base import Tool


class TaskProgressTool(Tool):
    """
    Tool for subagents to document their progress in task YAML files.
    
    This ensures task status survives restarts and provides an audit trail.
    """

    def __init__(self, workspace: Path, axn_tasks_dir: str = "axn_tasks"):
        self.workspace = workspace
        self.axn_tasks_dir = workspace / axn_tasks_dir

    @property
    def name(self) -> str:
        return "task_progress"

    @property
    def description(self) -> str:
        return (
            "Document progress on a task by updating its YAML file. "
            "Use this to save your progress before completing the task. "
            "This ensures continuity if the subagent is killed or restarted."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "task_keyword": {
                    "type": "string",
                    "description": "Keyword to find the task YAML file (e.g., 'stop_commands', 'monitoring')",
                },
                "progress": {
                    "type": "string",
                    "description": "What progress has been made so far",
                },
                "status": {
                    "type": "string",
                    "description": "Current status: in_progress, complete, blocked, cancelled",
                    "enum": ["in_progress", "complete", "blocked", "cancelled"],
                },
                "notes": {
                    "type": "string",
                    "description": "Additional notes or findings",
                },
            },
            "required": ["task_keyword", "progress", "status"],
        }

    async def execute(
        self,
        task_keyword: str,
        progress: str,
        status: str = "in_progress",
        notes: str = "",
    ) -> str:
        """Update task file with progress."""
        import datetime
        
        # Find the task file
        task_file = None
        for f in self.axn_tasks_dir.glob("*.yaml"):
            if task_keyword.lower() in f.name.lower() and "-complete" not in f.name:
                task_file = f
                break
        
        if not task_file:
            return f"Task file not found for keyword: {task_keyword}"
        
        # Read current content
        with open(task_file, "r") as f:
            task_data = yaml.safe_load(f) or {}
        
        # Update progress
        if "progress_log" not in task_data:
            task_data["progress_log"] = []
        
        entry = {
            "timestamp": datetime.datetime.now().isoformat(),
            "progress": progress,
            "status": status,
        }
        if notes:
            entry["notes"] = notes
        
        task_data["progress_log"].append(entry)
        
        # Update main status if complete
        if status == "complete":
            task_data["status"] = "complete"
        
        # Write back
        with open(task_file, "w") as f:
            yaml.dump(task_data, f, default_flow_style=False)
        
        return f"Progress saved to {task_file.name}: {progress[:100]}..."
