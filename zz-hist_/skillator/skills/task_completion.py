"""
MASTER_INDEX and Disposition Manager

Wide Fix: This module provides task completion tracking that works
with ANY task execution system (Away Mode, AXN, manual, etc.)

Usage:
    from senbot.skills.task_completion import TaskCompletionManager
    
    manager = TaskCompletionManager()
    manager.on_task_completed(task_id="task_001", status="COMPLETED")
"""

import logging
import yaml
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any, List

logger = logging.getLogger(__name__)

# Configuration
MASTER_INDEX_PATH = Path("/home/solubrew/.senbot/workspace/axn/tasks/MASTER_INDEX.md")
DISPOSITION_DIR = Path("/home/solubrew/.senbot/workspace/axn/tasks/zz-ark_dispositioned")
AXN_DIR = Path("/home/solubrew/.senbot/workspace/axn/tasks")


class TaskCompletionManager:
    """
    Manages task completion tracking across all task execution systems.
    
    Responsibilities:
    - Update MASTER_INDEX.md with completed tasks
    - Archive task dispositions to zz-ark_dispositioned/
    - Track completion statistics
    """
    
    def __init__(self):
        self.completions_today: List[Dict] = []
    
    def on_task_completed(
        self, 
        task_id: str, 
        status: str = "COMPLETED",
        title: Optional[str] = None,
        notes: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Called when ANY task is completed.
        
        Args:
            task_id: The task identifier (e.g., "task_001")
            status: One of COMPLETED, BLOCKED, FAILED
            title: Optional title (will load from YAML if not provided)
            notes: Optional completion notes
            
        Returns:
            Dict with completion details
        """
        result = {
            "task_id": task_id,
            "title": title or task_id,
            "status": status,
            "completed_at": datetime.now().isoformat(),
            "notes": notes
        }
        
        # Update MASTER_INDEX
        self._update_master_index(result)
        
        # Archive disposition
        self._archive_disposition(result)
        
        # Track for daily summary
        self.completions_today.append(result)
        
        return result
    
    def _update_master_index(self, result: Dict):
        """Update MASTER_INDEX.md with completed task."""
        if not MASTER_INDEX_PATH.exists():
            logger.warning(f"MASTER_INDEX not found at {MASTER_INDEX_PATH}")
            return
        
        try:
            content = MASTER_INDEX_PATH.read_text()
            lines = content.split("\n")
            new_lines = []
            in_completed_section = False
            inserted = False
            
            for i, line in enumerate(lines):
                # Detect Recently Completed section
                if "### ✅ Recently Completed" in line:
                    in_completed_section = True
                    new_lines.append(line)
                    continue
                
                # Insert completed task at top of section
                if in_completed_section and not inserted and line.startswith("| "):
                    task_id = result.get("task_id", "unknown")
                    completed_at = result.get("completed_at", "")[:10]
                    status = result.get("status", "UNKNOWN")
                    
                    status_badge = {
                        "COMPLETED": "✅ Done",
                        "BLOCKED": "⏸️ Blocked", 
                        "FAILED": "❌ Failed"
                    }.get(status, "❓ Unknown")
                    
                    new_lines.append(f"| 1 | {task_id} | {completed_at} | {status_badge} |")
                    inserted = True
                    continue
                
                # Skip old entries (keep max 3)
                if in_completed_section and inserted and line.startswith("| "):
                    continue
                    
                # End of completed section
                if line.strip() == "" and inserted:
                    in_completed_section = False
                
                new_lines.append(line)
            
            MASTER_INDEX_PATH.write_text("\n".join(new_lines))
            logger.info(f"MASTER_INDEX updated: {result.get('task_id')} -> {status}")
            
        except Exception as e:
            logger.error(f"Error updating MASTER_INDEX: {e}")
    
    def _archive_disposition(self, result: Dict):
        """Archive task disposition to zz-ark_dispositioned/."""
        task_id = result.get("task_id")
        if not task_id:
            return
        
        DISPOSITION_DIR.mkdir(parents=True, exist_ok=True)
        
        # Load original task for context
        task_data = {}
        task_file = AXN_DIR / f"{task_id}.yaml"
        if task_file.exists():
            try:
                with open(task_file) as f:
                    task_data = yaml.safe_load(f) or {}
            except OSError:
                pass
        
        # Create disposition record
        disposition = {
            "task_id": task_id,
            "title": result.get("title") or task_data.get("title"),
            "status": result.get("status"),
            "completed_at": result.get("completed_at"),
            "notes": result.get("notes"),
            "original_file": str(task_file),
            "archived_at": datetime.now().isoformat()
        }
        
        try:
            archive_file = DISPOSITION_DIR / f"{task_id}_disposition.yaml"
            with open(archive_file, "w") as f:
                yaml.dump(disposition, f, default_flow_style=False)
            logger.info(f"Disposition archived: {task_id}")
        except Exception as e:
            logger.error(f"Error archiving disposition: {e}")
    
    def get_daily_summary(self) -> str:
        """Get summary of today's completions."""
        completed = len([t for t in self.completions_today if t.get("status") == "COMPLETED"])
        blocked = len([t for t in self.completions_today if t.get("status") == "BLOCKED"])
        failed = len([t for t in self.completions_today if t.get("status") == "FAILED"])
        
        summary = f"Daily Summary: Completed={completed}, Blocked={blocked}, Failed={failed}"
        self.completions_today = []  # Reset for next day
        return summary


# Global instance for easy import
_manager: Optional[TaskCompletionManager] = None


def get_task_manager() -> TaskCompletionManager:
    """Get or create global task completion manager."""
    global _manager
    if _manager is None:
        _manager = TaskCompletionManager()
    return _manager


def on_task_completed(task_id: str, **kwargs) -> Dict[str, Any]:
    """
    Convenience function for any code to report task completion.
    
    Usage:
        from senbot.skills.task_completion import on_task_completed
        on_task_completed("task_001", status="COMPLETED")
    """
    return get_task_manager().on_task_completed(task_id, **kwargs)
