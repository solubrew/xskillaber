"""Axn task management tool with estimation integration and CLI integration."""

import json
import subprocess
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Callable
from loguru import logger

# CLI path - use the new projects/axn location
AXN_CLI_PATH = "/home/solubrew/.senbot/workspace/projects/axn"

# Constants for magic numbers
MAX_TIME_MINUTES_DEFAULT = 6
MAX_TOOLS_DEFAULT = 10
MAX_SUBTASK_DEFAULT = 9
MAX_DEPTH_DEFAULT = 32
CLI_TIMEOUT_SECONDS = 30
WIGUMCLOCK_TIMEOUT_SECONDS = 60

# Default paths
DEFAULT_WIGUMCLOCK_PATH = os.path.expanduser(
    "~/.senbot/workspace/skills/wigumclock/scripts/wigumclock.py"
)

try:
    from axn.manager import TaskManager
    from axn.process import Processor
    from axn.action import ActionStatus
    from axn.estimation import (
        TaskEstimator,
        MAX_TIME_MINUTES,
        MAX_TOOLS,
        MAX_SUBTASKS,
        MAX_DEPTH,
    )

    AXN_AVAILABLE = True
except ImportError:
    AXN_AVAILABLE = False
    TaskEstimator = None
    MAX_TIME_MINUTES = MAX_TIME_MINUTES_DEFAULT
    MAX_TOOLS = MAX_TOOLS_DEFAULT
    MAX_SUBTASKS = MAX_SUBTASK_DEFAULT
    MAX_DEPTH = MAX_DEPTH_DEFAULT

from senbot.agent.tools.base import Tool
from senbot.agent.tools.mixins import ToolValidationMixin, ToolSchemaMixin
from xskillaber.utilities import sanitize_command

_ACTIONS = """
Actions
-------
discover
    Search for task/action YAML files in the registered task directories.
    Automatically identifies projects, operations, jobs, activities, and tasks.

list
    List all known tasks/actions in the system with their status and metadata.

run  task_id=<id>  params=<object>
    Execute a structured task by its ID. Parameters vary by task type.
    Includes validation of dependencies and prerequisites.

get_status  task_id=<id>
    Retrieve the current status, progress, and logs of a specific task.

set_schedule  task_id=<id>  schedule=<object>
    Set a cron or interval-based schedule for task execution.

estimate  task_id=<id>  estimation=<object>
    Pre-run complexity analysis: estimate time, tools, and subtasks needed.
    Checks against safety limits (time, tools, depth).

review  task_id=<id>  actual_time=<num>  actual_tools=<list>  blockers=<list>  lessons=<list>
    Post-run feedback: record actual metrics and lessons learned from a completed task.

metrics
    Show global task performance metrics (success rate, average time, common blockers).

tasks  [limit=<int>]  [filters=<object>]
    CLI: List tasks with advanced filtering (status, priority, stream).

add  title=<str>  stream=<str>  priority=<str>  description=<str>
    CLI: Add a new task to the system quickly.

update  task_id=<id>  [status=<str>]  [disposition=<str>]  [notes=<str>]
    CLI: Update task metadata, status, or disposition (active, complete, cancel, monitoring).

search  query=<str>
    CLI: Search for tasks by title or description.

decompose  task_id=<id>
    CLI: Trigger deep task decomposition using WiggumClock/MindOT integration.

status  task_id=<id>
    CLI: Quick status check for a task.
"""


class AxnTool(Tool, ToolValidationMixin, ToolSchemaMixin):
    """
    Tool to interact with the axn task management module.

    Provides capabilities to discover, list, and run tasks/actions
    defined in YAML files. Integrates with MindOT for decision making
    on task importance and Glain for context.

    CLI INTEGRATION (Quick Commands):
    - tasks: List all tasks
    - quick: Quick status check
    - complete: Complete task (adds to Recently Completed)
    - cancel: Cancel task (moves to archive)
    - monitor: Add to Monitoring section
    - activate: Activate from monitoring
    - status: System status
    - search: Search Glain
    - report: Generate .md report

    ESTIMATION INTEGRATION:
    - Pre-run: Complexity scoring, limit validation
    - Decomposition: WigumClock trigger for complex tasks (score >= 6)
    - Post-run: Review recording for accuracy metrics
    - CLI: Commands exposed for estimation, review, metrics
    """

    def __init__(
        self,
        task_dirs: Optional[List[str]] = None,
        glain_tool: Optional[Any] = None,
        mindot_tool: Optional[Any] = None,
        workspace: Optional[Any] = None,
    ):
        self._task_dirs = task_dirs
        self._glain = glain_tool
        self._mindot = mindot_tool
        # Derive WigumClock script path from workspace so it follows --name
        if workspace is not None:
            self._wigumclock_script = str(
                workspace / "skills" / "wigumclock" / "scripts" / "wigumclock.py"
            )
        else:
            self._wigumclock_script = DEFAULT_WIGUMCLOCK_PATH
        self._processor = None
        self._estimator = None

        if AXN_AVAILABLE and TaskEstimator:
            try:
                self._estimator = TaskEstimator()
            except Exception as e:
                logger.warning(f"Failed to initialize TaskEstimator: {e}")

        if AXN_AVAILABLE:
            try:
                self._processor = Processor(task_dirs=self._task_dirs)
            except Exception as e:
                logger.warning(f"Failed to initialize axn Processor: {e}")

        # Build dispatch table for action handlers
        self._action_handlers: Dict[str, Callable] = {
            "discover": self._handle_discover,
            "list": self._handle_list,
            "run": self._handle_run,
            "get_status": self._handle_get_status,
            "set_schedule": self._handle_set_schedule,
            "estimate": self._handle_estimate,
            "review": self._handle_review,
            "metrics": self._handle_metrics,
            "tasks": self._handle_tasks,
            "quick": self._handle_quick,
            "complete": self._handle_complete,
            "cancel": self._handle_cancel,
            "monitor": self._handle_monitor,
            "activate": self._handle_activate,
            "add": self._handle_add,
            "merge": self._handle_merge,
            "update": self._handle_update,
            "status": self._handle_status,
            "search": self._handle_search,
            "decompose": self._handle_decompose,
            "report": self._handle_report,
            "priority": self._handle_priority,
        }

    def _run_cli(self, command: List[str]) -> str:
        """Run AXN CLI command and return output."""
        try:
            result = subprocess.run(
                ["python3", "-m", "axn.cli"] + sanitize_command(command),
                cwd=AXN_CLI_PATH,
                capture_output=True,
                text=True,
                timeout=CLI_TIMEOUT_SECONDS,
            )
            return result.stdout if result.stdout else result.stderr
        except subprocess.TimeoutExpired:
            return "⚠️ CLI command timed out"
        except Exception as e:
            return f"⚠️ CLI error: {str(e)}"

    def _call_wigumclock(self, task_description: str) -> str:
        """Call WigumClock to decompose a complex task."""
        if not os.path.exists(self._wigumclock_script):
            logger.warning(f"WigumClock script not found: {self._wigumclock_script}")
            return "⚠️ WigumClock not available - decomposition skipped"

        try:
            # Call WigumClock with task description
            result = subprocess.run(
                [
                    "python3",
                    self._wigumclock_script,
                    task_description,
                    "--output",
                    "markdown",
                ],
                capture_output=True,
                text=True,
                timeout=WIGUMCLOCK_TIMEOUT_SECONDS,
            )
            if result.returncode == 0:
                return f"✅ DECOMPOSED BY WIGUMCLOCK:\n\n{result.stdout}"
            else:
                logger.warning(f"WigumClock error: {result.stderr}")
                return f"⚠️ WigumClock decomposition failed: {result.stderr[:200]}"
        except subprocess.TimeoutExpired:
            return "⚠️ WigumClock timed out after 60s"
        except Exception as e:
            logger.warning(f"WigumClock exception: {e}")
            return f"⚠️ WigumClock error: {str(e)[:200]}"

    def _prompt_post_task_review(self, task_id: str, result: str) -> str:
        """Generate a prompt for post-task review."""
        return f"""
══════════════════════════════════════════════════════════
📝 POST-TASK REVIEW - {task_id}
══════════════════════════════════════════════════════════

Task completed! Please provide feedback:

1. Actual time spent (hours): _
2. Tools actually used: _
3. Blockers encountered: _
4. Lessons learned: _

Run: axn action="review" task_id="{task_id}" actual_time=X tools='["tool1","tool2"]' blockers='["blocker"]' lessons='["lesson"]'
"""

    # ==================== Action Handlers (Dispatch Table) ====================

    def _handle_estimate(
        self, task_id: Optional[str], estimation: Optional[Dict], **kwargs
    ) -> str:
        """Pre-run: Estimate task complexity and check limits."""
        if not task_id:
            return "Error: 'task_id' is required for 'estimate' action."

        if not self._estimator:
            return "Error: TaskEstimator not available."

        # Get task data from YAML
        act = self._processor.manager.get_action(task_id)
        if not act:
            return f"Task {task_id} not found."

        # Merge provided estimation with task data
        task_data = {"estimation": estimation or {}}

        # Run complexity analysis
        complexity = self._estimator.analyze_task_complexity(task_data)
        needs_decomp = self._estimator.needs_decomposition(task_data)

        # Build response
        response = [
            f"📊 ESTIMATION FOR {task_id}",
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            f"Complexity Score: {complexity['complexity_score']}/10",
            f"  - Unknowns: {complexity['factors']['unknowns']}",
            f"  - Dependencies: {complexity['factors']['dependencies']}",
            f"  - Scope: {complexity['factors']['scope']}",
            f"  - Risk: {complexity['factors']['risk']}",
            f"",
            f"Estimated Time: {complexity['estimated_time_hours']} hours",
            f"Estimated Tools: {complexity['estimated_tools']}",
            f"",
            f"WIGUMCLOCK LIMITS:",
            f"  Max time/task: {MAX_TIME_MINUTES} minutes",
            f"  Max tools/task: {MAX_TOOLS}",
            f"  Max subtasks: {MAX_SUBTASKS}",
            f"  Max depth: {MAX_DEPTH}",
            f"",
        ]

        if needs_decomp:
            response.append(f"⚠️  DECOMPOSITION RECOMMENDED")
            response.append(f"Reason: Score ≥6 OR time >4h OR tools >10")
        else:
            response.append(f"✅ Task within limits - proceed normally")

        return "\n".join(response)

    def _handle_review(
        self,
        task_id: Optional[str],
        actual_time: Optional[float],
        actual_tools: Optional[List[str]],
        blockers: Optional[List[str]],
        lessons: Optional[List[str]],
        estimation: Optional[Dict] = None,
        **kwargs,
    ) -> str:
        """Post-run: Record task review and calculate variance."""
        if not task_id:
            return "Error: 'task_id' is required for 'review' action."
        if actual_time is None:
            return "Error: 'actual_time' is required for 'review' action."

        if not self._estimator:
            return "Error: TaskEstimator not available."

        review = self._estimator.post_task_review(
            task_id, actual_time, actual_tools or [], blockers or [], lessons or []
        )

        # Calculate variance if we have estimates
        variance_info = ""
        if estimation and estimation.get("time_estimate"):
            variance = self._estimator.calculate_variance(
                task_id, estimation["time_estimate"], actual_time, "time"
            )
            variance_info = f"\n⏱️  Time Variance: {variance['variance_percent']}% ({variance['status']})"

        return f"✅ Review recorded for {task_id}\nTime: {actual_time}h, Tools: {actual_tools or 'N/A'}{variance_info}\nLessons: {', '.join(lessons) if lessons else 'None'}"

    def _handle_metrics(self, **kwargs) -> str:
        """Get aggregate estimation accuracy metrics."""
        if not self._estimator:
            return "Error: TaskEstimator not available."

        metrics = self._estimator.get_estimation_metrics()

        if "message" in metrics:
            return f"📊 {metrics['message']}"

        return f"""📊 ESTIMATION METRICS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Tasks Reviewed: {metrics['total_tasks_reviewed']}
Total Time Spent: {metrics['total_time_spent']}h
Average Time/Task: {metrics['average_time_per_task']:.2f}h"""

    def _handle_discover(self, task_dirs: Optional[List[str]] = None, **kwargs) -> str:
        if task_dirs:
            self._processor.manager.task_dirs = task_dirs
        self._processor.manager.discover_tasks()
        count = len(self._processor.manager.actions)
        return f"Discovered {count} tasks from {self._processor.manager.task_dirs}"

    def _handle_list(self, **kwargs) -> str:
        actions = self._processor.manager.actions
        if not actions:
            return "No tasks found. Try running 'discover' first."

        output = ["Available tasks:"]
        for aid, act in actions.items():
            output.append(f"- {aid}: {act.name} (Status: {act.status.name})")
        return "\n".join(output)

    async def _handle_run(
        self,
        task_id: Optional[str],
        params: Optional[Dict[str, Any]],
        estimation: Optional[Dict[str, Any]],
        **kwargs,
    ) -> str:
        """Run task with pre/post estimation integration."""
        if not task_id:
            return "Error: 'task_id' is required for 'run' action."

        # ===================== PRE-RUN ESTIMATION =====================
        estimation_hint = ""
        decomposition_done = False

        if self._estimator:
            # Get task data
            act = self._processor.manager.get_action(task_id)
            task_data = {"estimation": estimation or {}}

            # Run complexity analysis
            complexity = self._estimator.analyze_task_complexity(task_data)
            needs_decomp = self._estimator.needs_decomposition(task_data)

            if needs_decomp:
                logger.info(
                    f"AxnTool: Task {task_id} complexity={complexity['complexity_score']} - triggering WigumClock"
                )

                # Call WigumClock for decomposition
                decomposition_result = self._call_wigumclock(act.description or task_id)
                decomposition_done = True

                estimation_hint = f"""
⚠️  TASK COMPLEXITY WARNING (Score: {complexity['complexity_score']}/10)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
This task exceeds WigumClock limits:
  • Time: {complexity['estimated_time_hours']}h (limit: {MAX_TIME_MINUTES}min/task)
  • Tools: {complexity['estimated_tools']} (limit: {MAX_TOOLS})

{decomposition_result}

RECOMMENDATION: Breaking into subtasks will improve tracking and enable parallel execution.

"""
            else:
                estimation_hint = f"""
📊 ESTIMATED (Score: {complexity['complexity_score']}/10)
  Time: {complexity['estimated_time_hours']}h | Tools: {complexity['estimated_tools']}
✅ Within WigumClock limits
"""

        # Integration with Glain: Pull context if available
        context_hint = ""
        if self._glain:
            # PROACTIVE context retrieval for the specific task
            logger.info(
                "AxnTool: Proactively querying Glain for context related to task {}",
                task_id,
            )
            glain_result = await self._glain.execute(
                action="query",
                text=f"context, requirements and recent progress for task {task_id}",
            )
            if "Found" in glain_result:
                context_hint = f"\nContext from Glain:\n{glain_result}"

        # Integration with MindOT: Consult on importance if it's a priority task
        importance_hint = ""
        if self._mindot:
            # We might want to check if this task is considered "high importance"
            mindot_ctx = {
                "target": "task_importance",
                "task_id": task_id,
                "params": params,
            }
            try:
                mindot_res = await self._mindot.execute(context=mindot_ctx)
                importance_hint = f"\nMindOT Evaluation: {mindot_res}"
            except OSError:
                pass

        logger.info(f"AxnTool: Running task {task_id}{importance_hint}")
        result = self._processor.run_task(task_id, params=params)

        # Store result in Glain for future reference
        if self._glain:
            # PROACTIVE persistence of task completion context
            await self._glain.execute(
                action="add",
                text=f"AXN TASK COMPLETED: {task_id}\nResult: {result}",
                metadata={
                    "source": "axn_tool",
                    "task_id": task_id,
                    "type": "task_completion",
                    "status": "completed",
                },
            )
            # Also try to auto-tag entities in the result if possible
            try:
                entities_res = await self._glain.execute(
                    action="extract_entities", text=f"{result}"
                )
                if "Extracted entities" in entities_res:
                    pass  # Already handled by add
            except OSError:
                pass

        return f"Task {task_id} completed.{estimation_hint}{context_hint}\n\nResult: {result}\n\n{self._prompt_post_task_review(task_id, result)}"

    def _handle_get_status(self, task_id: Optional[str], **kwargs) -> str:
        if not task_id:
            return "Error: 'task_id' is required for 'get_status' action."
        act = self._processor.manager.get_action(task_id)
        if not act:
            return f"Task {task_id} not found."
        return f"Task {task_id} status: {act.status.name}"

    def _handle_set_schedule(
        self, task_id: Optional[str], schedule: Optional[Dict] = None, **kwargs
    ) -> str:
        if not task_id or not schedule:
            return "Error: 'task_id' and 'schedule' are required for 'set_schedule'."
        self._processor.set_schedule(schedule)
        return f"Schedule set for task {task_id}"

    def _handle_tasks(
        self, filters: Optional[Dict] = None, limit: Optional[int] = None, **kwargs
    ) -> str:
        cmd = ["tasks"]
        if filters:
            if status := filters.get("status"):
                cmd.extend(["--status", status])
            if priority := filters.get("priority"):
                cmd.extend(["--priority", priority])
            if stream := filters.get("stream"):
                cmd.extend(["--stream", stream])
        if limit:
            cmd.extend(["--limit", str(limit)])
        return self._run_cli(cmd)

    def _handle_quick(self, task_id: Optional[str], **kwargs) -> str:
        if not task_id:
            return "Error: 'task_id' is required for 'quick' action."
        return self._run_cli(["quick", task_id])

    def _handle_complete(self, task_id: Optional[str], **kwargs) -> str:
        if not task_id:
            return "Error: 'task_id' is required for 'complete' action."
        return self._run_cli(["complete", task_id])

    def _handle_cancel(self, task_id: Optional[str], **kwargs) -> str:
        if not task_id:
            return "Error: 'task_id' is required for 'cancel' action."
        return self._run_cli(["cancel", task_id])

    def _handle_monitor(
        self, task_id: Optional[str], notes: str = "Awaiting verification", **kwargs
    ) -> str:
        if not task_id:
            return "Error: 'task_id' is required for 'monitor' action."
        return self._run_cli(["monitor", task_id, notes])

    def _handle_activate(self, task_id: Optional[str], **kwargs) -> str:
        if not task_id:
            return "Error: 'task_id' is required for 'activate' action."
        return self._run_cli(["activate", task_id])

    def _handle_add(
        self,
        title: Optional[str],
        stream: Optional[str] = None,
        priority: Optional[str] = None,
        description: Optional[str] = None,
        **kwargs,
    ) -> str:
        if not title:
            return "Error: 'title' is required for 'add' action."
        cmd = ["add", title]
        if stream:
            cmd.extend(["--stream", stream])
        if priority:
            cmd.extend(["--priority", priority])
        if description:
            cmd.extend(["--description", description])
        return self._run_cli(cmd)

    def _handle_merge(
        self, task1: Optional[str] = None, task2: Optional[str] = None, **kwargs
    ) -> str:
        if not task1 or not task2:
            return "Error: 'task1' and 'task2' are required for 'merge' action."
        return self._run_cli(["merge", task1, task2])

    def _handle_update(
        self,
        task_id: Optional[str],
        title: Optional[str] = None,
        status: Optional[str] = None,
        priority: Optional[str] = None,
        stream: Optional[str] = None,
        notes: Optional[str] = None,
        disposition: Optional[str] = None,
        **kwargs,
    ) -> str:
        if not task_id:
            return "Error: 'task_id' is required for 'update' action."
        cmd = ["update", task_id]
        if title:
            cmd.extend(["--title", title])
        if status:
            cmd.extend(["--status", status])
        if priority:
            cmd.extend(["--priority", priority])
        if stream:
            cmd.extend(["--stream", stream])
        if notes:
            cmd.extend(["--notes", notes])
        if disposition:
            cmd.extend(["--disposition", disposition])
        return self._run_cli(cmd)

    def _handle_status(self, **kwargs) -> str:
        return self._run_cli(["status"])

    def _handle_search(self, query: Optional[str] = None, **kwargs) -> str:
        if not query:
            return "Error: 'query' is required for 'search' action."
        return self._run_cli(["search", query])

    def _handle_decompose(self, task_id: Optional[str], **kwargs) -> str:
        if not task_id:
            return "Error: 'task_id' is required for 'decompose' action."
        return self._run_cli(["decompose", task_id])

    def _handle_report(self, **kwargs) -> str:
        return self._run_cli(["report"])

    def _handle_priority(self, **kwargs) -> str:
        return self._run_cli(["priority"])

    @property
    def name(self) -> str:
        return "axn"

    @property
    def description(self) -> str:
        return (
            "Manage and execute structured tasks/actions. "
            "Use it to discover, list, run, and track complex task hierarchies "
            "(Project -> Operation -> Job -> Activity -> Task -> Step).\n\n" + _ACTIONS
        )

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": list(self._action_handlers.keys()),
                    "description": "Action to perform. CLI commands use the new axn cli for quick operations.",
                },
                "task_id": {
                    "type": "string",
                    "description": "ID of the task/action (e.g., OP01, TSK05).",
                },
                "params": {
                    "type": "object",
                    "description": "Parameters for running a task.",
                },
                "task_dirs": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of directories to discover tasks from.",
                },
                "schedule": {
                    "type": "object",
                    "description": "Schedule definition for 'set_schedule'.",
                },
                "estimation": {
                    "type": "object",
                    "description": "Estimation data for task (time_estimate, complexity_factors, tool_estimates).",
                },
                "actual_time": {
                    "type": "number",
                    "description": "Actual time spent (for review action).",
                },
                "actual_tools": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Tools actually used (for review).",
                },
                "blockers": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Blockers encountered (for review).",
                },
                "lessons": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Lessons learned (for review).",
                },
                # CLI parameters
                "title": {
                    "type": "string",
                    "description": "Task title (for 'add' action).",
                },
                "stream": {
                    "type": "string",
                    "description": "Stream/project (for 'add', 'update').",
                },
                "priority": {
                    "type": "string",
                    "description": "Priority (for 'add', 'update').",
                },
                "description": {
                    "type": "string",
                    "description": "Description (for 'add').",
                },
                "status": {"type": "string", "description": "Status (for 'update')."},
                "notes": {
                    "type": "string",
                    "description": "Notes (for 'monitor', 'update').",
                },
                "disposition": {
                    "type": "string",
                    "description": "Disposition (for 'update'): monitoring, complete, cancel, active",
                },
                "task1": {
                    "type": "string",
                    "description": "Primary task ID (for 'merge').",
                },
                "task2": {
                    "type": "string",
                    "description": "Secondary task ID (for 'merge').",
                },
                "query": {
                    "type": "string",
                    "description": "Search query (for 'search').",
                },
                "limit": {
                    "type": "integer",
                    "description": "Limit results (for 'tasks').",
                },
                "filters": {
                    "type": "object",
                    "description": "Filters (for 'tasks'): status, priority, stream.",
                },
            },
            "required": ["action"],
        }

    async def execute(self, action: str, **kwargs: Any) -> str:
        """Execute action using dispatch table."""
        if not AXN_AVAILABLE or not self._processor:
            return "Error: axn module is not available or failed to initialize."

        try:
            handler = self._action_handlers.get(action)
            if handler:
                # Check if handler is async
                import inspect

                if inspect.iscoroutinefunction(handler):
                    return await handler(**kwargs)
                else:
                    return handler(**kwargs)
            return f"Unknown action: {action}"

        except Exception as e:
            logger.exception(f"AxnTool error during {action}")
            return f"Error interacting with axn ({action}): {str(e)}"


_ACTIONS = """
Actions
-------
discover
    Search for task/action YAML files in the registered task directories.
    Automatically identifies projects, operations, jobs, activities, and tasks.

list
    List all known tasks/actions in the system with their status and metadata.

run  task_id=<id>  params=<object>
    Execute a structured task by its ID. Parameters vary by task type.
    Includes validation of dependencies and prerequisites.

get_status  task_id=<id>
    Retrieve the current status, progress, and logs of a specific task.

set_schedule  task_id=<id>  schedule=<object>
    Set a cron or interval-based schedule for task execution.

estimate  task_id=<id>  estimation=<object>
    Pre-run complexity analysis: estimate time, tools, and subtasks needed.
    Checks against safety limits (time, tools, depth).

review  task_id=<id>  actual_time=<num>  actual_tools=<list>  blockers=<list>  lessons=<list>
    Post-run feedback: record actual metrics and lessons learned from a completed task.

metrics
    Show global task performance metrics (success rate, average time, common blockers).

tasks  [limit=<int>]  [filters=<object>]
    CLI: List tasks with advanced filtering (status, priority, stream).

add  title=<str>  stream=<str>  priority=<str>  description=<str>
    CLI: Add a new task to the system quickly.

update  task_id=<id>  [status=<str>]  [disposition=<str>]  [notes=<str>]
    CLI: Update task metadata, status, or disposition (active, complete, cancel, monitoring).

search  query=<str>
    CLI: Search for tasks by title or description.

decompose  task_id=<id>
    CLI: Trigger deep task decomposition using WiggumClock/MindOT integration.
"""
