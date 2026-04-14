"""
ProcessStatusTool - Tool to query long-running process status

Allows the agent to check status of background processes like model downloads,
training runs, etc.
"""

from typing import Any, Optional
from loguru import logger

from .base import Tool
from .mixins import ToolValidationMixin, ToolSchemaMixin


class ProcessStatusTool(Tool, ToolValidationMixin, ToolSchemaMixin):
    """
    Tool to query and manage long-running processes.
    
    Features:
    - Check status of background processes
    - List all tracked processes
    - Cancel running processes
    - View process logs
    """
    
    @property
    def name(self) -> str:
        return "process_status"
    
    @property
    def description(self) -> str:
        return "Check status of background processes (model downloads, training, etc.)"
    
    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["status", "list", "cancel", "logs"],
                    "default": "list",
                    "description": "Action to perform: status (get one), list (all), cancel, logs"
                },
                "process_id": {
                    "type": "string",
                    "description": "Process ID (required for status, cancel, logs actions)"
                },
                "status_filter": {
                    "type": "string",
                    "description": "Filter by status: running, completed, failed, cancelled"
                },
                "log_lines": {
                    "type": "integer",
                    "default": 50,
                    "description": "Number of log lines to return (for logs action)"
                }
            }
        }
    
    def __init__(self, process_manager=None):
        """
        Initialize ProcessStatusTool.
        
        Args:
            process_manager: ProcessManager instance (injected by AgentLoop)
        """
        self.process_manager = process_manager
        logger.debug("ProcessStatusTool initialized")
    
    async def execute(
        self,
        action: str = "list",
        process_id: Optional[str] = None,
        status_filter: Optional[str] = None,
        log_lines: int = 50,
        **kwargs: Any
    ) -> str:
        """Execute the process status query"""
        if not self.process_manager:
            return "Error: Process manager not initialized"
        
        # Dispatch table for actions
        _ACTION_HANDLERS = {
            "status": self._get_status,
            "list": self._list_processes,
            "cancel": self._cancel_process,
            "logs": self._get_logs,
        }
        
        try:
            handler = _ACTION_HANDLERS.get(action)
            if handler:
                if action in ("status", "cancel", "logs"):
                    return await handler(process_id)
                else:
                    return await handler(status_filter)
            else:
                return f"Error: Unknown action '{action}'. Valid actions: status, list, cancel, logs"
        except Exception as e:
            logger.error(f"ProcessStatusTool error: {e}")
            return f"Error: {str(e)}"
    
    async def _get_status(self, process_id: Optional[str]) -> str:
        """Get status of a specific process"""
        if not process_id:
            return "Error: process_id is required for status action"
        
        status = self.process_manager.get_status(process_id)
        if not status:
            return f"Error: Process not found: {process_id}"
        
        # Format status message
        lines = [
            f"**Process: {status.get('name', 'unknown')}**",
            f"ID: {status.get('id', process_id)}",
            f"Status: {status.get('status', 'unknown').upper()}",
        ]
        
        if status.get('duration') is not None:
            lines.append(f"Duration: {status['duration']:.1f}s")
        
        if status.get('progress') is not None:
            progress_pct = status['progress'] * 100
            lines.append(f"Progress: {progress_pct:.1f}%")
        
        if status.get('return_code') is not None:
            lines.append(f"Return Code: {status['return_code']}")
        
        if status.get('error'):
            lines.append(f"Error: {status['error']}")
        
        return "\n".join(lines)
    
    async def _list_processes(self, status_filter: Optional[str]) -> str:
        """List all tracked processes"""
        # Get all processes
        processes = self.process_manager.list_all()
        
        # Filter if requested
        if status_filter and processes:
            processes = [p for p in processes if p.get('status') == status_filter.lower()]
        
        if not processes:
            filter_text = f" with status '{status_filter}'" if status_filter else ""
            return f"No processes found{filter_text}"
        
        # Format process list
        lines = [f"**Processes ({len(processes)})**\n"]
        
        for p in processes:
            status_emoji = {
                "running": "🔄",
                "completed": "✅",
                "failed": "❌",
                "cancelled": "🚫",
                "pending": "⏳",
            }.get(p.get('status', ''), "❓")
            
            line = f"{status_emoji} **{p.get('name', 'unknown')}** ({p.get('id', '?')})"
            line += f" - {p.get('status', 'unknown')}"
            
            if p.get('duration') is not None:
                line += f" - {p['duration']:.1f}s"
            
            if p.get('progress') is not None:
                line += f" - {p['progress']*100:.0f}%"
            
            lines.append(line)
        
        return "\n".join(lines)
    
    async def _cancel_process(self, process_id: Optional[str]) -> str:
        """Cancel a running process"""
        if not process_id:
            return "Error: process_id is required for cancel action"
        
        success = await self.process_manager.cancel(process_id)
        
        if success:
            return f"✅ Process cancelled: {process_id}"
        else:
            return f"Error: Failed to cancel process: {process_id} (not found or already complete)"
    
    async def _get_logs(self, process_id: Optional[str], lines: int) -> str:
        """Get logs for a process"""
        if not process_id:
            return "Error: process_id is required for logs action"
        
        logs = self.process_manager.get_logs(process_id, lines=lines)
        if not logs:
            return f"Error: Process not found: {process_id}"
        
        # Format logs
        output_lines = [f"**Logs for {process_id}**\n"]
        
        stdout = logs.get('stdout', [])
        stderr = logs.get('stderr', [])
        
        if stdout:
            output_lines.append("**stdout:**")
            output_lines.extend(stdout)
        
        if stderr:
            output_lines.append("\n**stderr:**")
            output_lines.extend(stderr)
        
        if not stdout and not stderr:
            output_lines.append("_No logs available_")
        
        return "\n".join(output_lines)
