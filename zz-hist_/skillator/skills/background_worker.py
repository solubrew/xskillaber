"""
Background Task Worker System - AXN Task Processor
Processes tasks continuously from the agent's AXN task queue

KEY FEATURES:
- Continuous operation (checks for tasks every 30 seconds)
- Uses WorkflowAXN to execute AXN tasks with full tool access
- State persistence with checkpoint/resume
- Config loading for runtime parameters
- Prioritizes tasks by priority field (P0 > P1 > P2 > P3)
"""

import yaml
import json
import logging
import traceback
import asyncio

logger = logging.getLogger(__name__)
from datetime import datetime
from typing import Optional, List, Dict, Any, TYPE_CHECKING
from pathlib import Path
from threading import Thread

# Import WorkflowAXN components
WORKFLOWAXN_AVAILABLE = False
try:
    from workflowaxn.core.executor import WorkflowExecutor, ExecutionMode
    from workflowaxn.models.workflow import WorkflowDefinition, Step, StepAction
    from workflowaxn.models.progress import ProgressEvent

    WORKFLOWAXN_AVAILABLE = True
except ImportError as e:
    logger.warning(f"⚠️  Background Worker: WorkflowAXN not available - tasks will not execute")
    logger.warning(f"   Import error: {e}")

# Type hint for ProgressCallback (use TYPE_CHECKING to avoid runtime error)
if TYPE_CHECKING:
    if WORKFLOWAXN_AVAILABLE:
        from workflowaxn.models.progress import ProgressCallback
    else:
        ProgressCallback = Any
else:
    # Runtime: define as Any to avoid NameError
    ProgressCallback = Any

# === CONFIGURATION (Defaults, will be overridden by config) ===
CHECK_INTERVAL_SECONDS = 30  # Check for tasks every 30 seconds
MAX_CONCURRENT_TASKS = 3


def _discover_paths(workspace: Path) -> Dict[str, Path]:
    """
    Dynamically discover workspace paths.

    Args:
        workspace: The workspace path from HeartbeatService.

    Returns:
        Dictionary with workspace, axn_dir, and skills_dir paths.
    """
    return {
        "workspace": workspace,
        "axn_dir": workspace / "taskaxn" / "tasks",
        "skills_dir": workspace / "skills",
    }


# Global paths - will be set when TaskBackgroundWorker is initialized
_PATHS: Dict[str, Path] = {}
AXN_DIR: Path
SKILLS_DIR: Path
STATE_FILE: Path
CONFIG_FILE: Path


def _initialize_paths(workspace: Path) -> None:
    """Initialize global path variables based on workspace."""
    global _PATHS, AXN_DIR, SKILLS_DIR, STATE_FILE, CONFIG_FILE

    _PATHS = _discover_paths(workspace)
    AXN_DIR = _PATHS.get("axn_dir", workspace / "taskaxn" / "tasks")
    SKILLS_DIR = _PATHS.get("skills_dir", workspace / "skills")
    STATE_FILE = SKILLS_DIR / "task_worker_state.json"
    CONFIG_FILE = SKILLS_DIR / "background_worker_config.yaml"


# Initialize with default workspace (will be overridden)
_initialize_paths(Path.home() / ".senbot" / "workspace")


# === CONFIG LOADING ===
def load_worker_config() -> dict:
    """Load background worker configuration."""
    default_config = {
        "max_runtime_hours": 8,
        "checkpoint_interval_minutes": 15,
        "retry_attempts": 3,
        "check_interval_seconds": 30,
        "max_blocked_retries": 3,
        "max_concurrent_tasks": 3,
    }
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE) as f:
            user_config = yaml.safe_load(f) or {}
            return {**default_config, **user_config}
    return default_config


# === STATE PERSISTENCE ===
def load_worker_state() -> dict:
    """Load persisted state for checkpoint/resume."""
    if STATE_FILE.exists():
        with open(STATE_FILE) as f:
            return json.load(f)
    return {
        "active_tasks": [],
        "completed_tasks": [],
        "failed_tasks": [],
        "blockers": [],
        "blocked_retries": {},
        "last_checkpoint": None,
        "start_time": None,
        "total_completed": 0,
    }


def save_worker_state(state: dict):
    """Persist state to disk for checkpoint/resume."""
    state["last_checkpoint"] = datetime.now().isoformat()
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


# === TASK EXECUTOR (Stores results from WorkflowAXN background threads) ===
class TaskExecutor:
    """
    Stores task results from WorkflowAXN background execution threads.

    WorkflowAXN handles the actual task execution with full tool access.
    This class just stores results for later retrieval and status checking.
    """

    def __init__(self):
        self._active_tasks: Dict[str, Dict] = {}
        self._results: Dict[str, Dict] = {}

    def check_task_status(self, task_id: str) -> Dict:
        """Check if a task is still running or completed."""
        if task_id in self._results:
            return {"status": "COMPLETED", "result": self._results[task_id]}
        elif task_id in self._active_tasks:
            return {"status": "RUNNING", "started": self._active_tasks[task_id].get("started_at")}
        return {"status": "UNKNOWN"}


# === MAIN BACKGROUND WORKER ===
class TaskBackgroundWorker:
    """
    Background task worker that processes AXN tasks continuously.

    Runs independently of user interaction - checks for tasks every 30 seconds
    and executes them using WorkflowAXN with full tool access.
    """

    def __init__(self, workspace_path: Optional[Path] = None, logger=None):
        # Initialize paths with provided workspace
        if workspace_path:
            _initialize_paths(workspace_path)

        self.current_mode: str = "WORKING"
        self.tasks_completed_today: List[Dict] = []
        self._logger = logger
        # Explicitly use module-level logger here to avoid any shadowing confusion
        _logger = logging.getLogger(__name__)

        # Task execution (uses WorkflowAXN for full tool access)
        self.task_executor = TaskExecutor()

        # Current workflow definition (for progress callback mapping)
        self._current_workflow_def = None

        # WorkflowAXN executor for task execution
        self._workflow_executor = None
        if WORKFLOWAXN_AVAILABLE:
            try:
                # Create progress callback for updating task YAML files
                progress_callback = self._create_progress_callback()

                self._workflow_executor = WorkflowExecutor(
                    execution_mode=ExecutionMode.HYBRID,
                    max_parallel_steps=MAX_CONCURRENT_TASKS,
                    logger=self._logger,
                    mindot_enabled=False,
                    progress_callback=progress_callback,
                )
                _logger.warning("Background Worker: WorkflowAXN initialized successfully with progress tracking")
            except Exception as e:
                _logger.warning(f"Background Worker: Warning - Could not initialize WorkflowAXN: {e}")
                self._workflow_executor = None

        # Load config and state
        self.config = load_worker_config()
        self.state = load_worker_state()

        # Override defaults from config
        global CHECK_INTERVAL_SECONDS
        CHECK_INTERVAL_SECONDS = self.config.get("check_interval_seconds", 30)

        self._print_startup_status()

    def _cleanup_finished_tasks(self) -> None:
        """
        Remove completed workflow task entries and handle finished tasks.

        With WorkflowAXN, tasks run in background threads and we check for completed
        results in self.task_executor._results.
        """
        if not self.state.get("active_tasks"):
            return

        # Check which tasks are still running or have completed
        running_tasks = []
        for entry in self.state["active_tasks"]:
            task_id = entry.get("task_id", "unknown")

            try:
                # Check if task has a result (completed)
                if task_id in self.task_executor._results:
                    result = self.task_executor._results[task_id]
                    status = result.get("status", "UNKNOWN")

                    # Task already documented via document_task_result in background thread
                    # Just log and remove from active list
                    logger.warning(f"Background Worker: ✅ Task {task_id} finished with status: {status}")

                    # Update task lists based on status using dispatch table
                    if status == "COMPLETED":
                        self._add_to_task_list("completed_tasks", task_id)
                    elif status == "FAILED":
                        self._add_to_task_list("failed_tasks", task_id)

                    # Remove from active_tasks list
                    logger.warning(f"Background Worker: Cleaning up task entry: {task_id}")

                else:
                    # No result yet - task still running
                    running_tasks.append(entry)

            except Exception as e:
                logger.warning(f"Background Worker: Error checking task {task_id}: {e}")
                # Treat error as not running - clean it up
                continue

        # Update state if entries were cleaned up
        if len(running_tasks) != len(self.state.get("active_tasks", [])):
            self.state["active_tasks"] = running_tasks
            save_worker_state(self.state)
            cleaned = len(self.state.get("active_tasks", [])) - len(running_tasks)
            logger.warning(f"Background Worker: Cleaned up {cleaned} completed task entries")

    def _print_startup_status(self):
        """Print comprehensive background worker startup status."""
        logger.warning("\n" + "=" * 70)
        logger.warning("🚀 BACKGROUND TASK WORKER - STARTUP STATUS")
        logger.warning("=" * 70)
        logger.warning(f"📁 AXN Directory: {AXN_DIR}")
        logger.warning(f"   - Exists: {AXN_DIR.exists()}")

        # Count YAML files
        yaml_count = 0
        if AXN_DIR.exists():
            yaml_files = list(AXN_DIR.glob("*.yaml"))
            yaml_count = len([f for f in yaml_files if not f.name.startswith(".") and "sync-conflict" not in f.name])
        logger.warning(f"\n📄 Task YAML files found: {yaml_count}")

        # WorkflowAXN status
        logger.warning(f"\n🔧 WorkflowAXN:")
        logger.warning(f"   - Available: {WORKFLOWAXN_AVAILABLE}")
        if WORKFLOWAXN_AVAILABLE:
            logger.warning(f"   - Executor: {'✅ Initialized' if self._workflow_executor else '❌ Not initialized'}")
            if self._workflow_executor:
                logger.warning(f"   - Execution Mode: HYBRID (subagents for parallelism)")
                logger.warning(f"   - Max Parallel Steps: {self.config.get('max_concurrent_tasks', 3)}")
                logger.warning(f"   - Progress Tracking: ✅ Enabled (updates task YAML files)")
        else:
            logger.warning(f"   - Status: ⚠️  Not available - tasks will not execute")

        # Config summary
        logger.warning(f"\n⚙️  Configuration:")
        logger.warning(f"   - Check interval: {self.config.get('check_interval_seconds', 30)} seconds")
        logger.warning(f"   - Max concurrent tasks: {self.config.get('max_concurrent_tasks', 3)}")
        logger.warning(f"   - Max runtime: {self.config.get('max_runtime_hours', 8)} hours")
        logger.warning(f"   - Checkpoint interval: {self.config.get('checkpoint_interval_minutes', 15)} minutes")

        # State summary
        logger.warning(f"\n💾 State:")
        logger.warning(f"   - Completed today: {len(self.tasks_completed_today)}")
        logger.warning(f"   - Total completed: {self.state.get('total_completed', 0)}")
        logger.warning(f"   - Failed tasks: {len(self.state.get('failed_tasks', []))}")
        logger.warning(f"   - Active tasks: {len(self.state.get('active_tasks', []))}")

        logger.warning("=" * 70 + "\n")

    def _create_progress_callback(self) -> "ProgressCallback":
        """
        Create a progress callback that updates task YAML files with progress.

        Returns:
            ProgressCallback function that will be called by WorkflowAXN
        """

        def progress_callback(event: ProgressEvent) -> None:
            """Progress callback function."""
            try:
                # Extract task_id from workflow_id (they should match)
                task_id = event.workflow_info.workflow_id
                self._update_task_progress(task_id, event)
            except Exception as e:
                logger.warning(f"Background Worker: Error in progress callback: {e}")

        return progress_callback

    def _update_task_progress(self, task_id: str, event: "ProgressEvent") -> None:
        """
        Update task YAML file with progress information from WorkflowAXN.

        This provides step-by-step progress tracking so other agents can
        continue work if a task doesn't complete.

        Args:
            task_id: The task ID (matches workflow_id)
            event: ProgressEvent from WorkflowAXN
        """
        task_file = AXN_DIR / f"{task_id}.yaml"

        if not task_file.exists():
            logger.warning(f"Background Worker: Task file not found for progress update: {task_id}")
            return

        try:
            # Read current task
            with open(task_file, "r") as f:
                task = yaml.safe_load(f)

            # Initialize progress section if not exists
            if "progress" not in task:
                task["progress"] = {}

            # Update overall progress info
            workflow_info = event.workflow_info
            task["progress"].update(
                {
                    "current_step": len(workflow_info.completed_step_ids),
                    "total_steps": workflow_info.total_steps,
                    "last_updated": datetime.now().isoformat(),
                    "status": workflow_info.status,
                    "progress_percent": workflow_info.progress_percent,
                }
            )

            # Update step statuses
            if "step_statuses" not in task["progress"]:
                task["progress"]["step_statuses"] = []

            # Map WorkflowAXN step IDs to step indices
            step_id_to_index = {}
            if hasattr(self, "_current_workflow_def"):
                for idx, step in enumerate(self._current_workflow_def.steps):
                    step_id_to_index[step.id] = idx

            # Handle workflow started
            if event.event_type.value == "workflow_started":
                task["status"] = "in_progress"
                task["progress"]["current_step_name"] = "Workflow started"

            # Handle step started
            elif event.event_type.value == "step_started" and event.step_info:
                step_info = event.step_info
                step_index = step_info.step_index

                # Create or update step status
                step_status = {
                    "step": step_index,
                    "step_id": step_info.step_id,
                    "name": step_info.step_name,
                    "status": "running",
                    "started_at": step_info.started_at.isoformat() if step_info.started_at else None,
                    "completed_at": None,
                }

                # Update or append step status
                updated = False
                for i, ss in enumerate(task["progress"]["step_statuses"]):
                    if ss.get("step") == step_index or ss.get("step_id") == step_info.step_id:
                        task["progress"]["step_statuses"][i] = step_status
                        updated = True
                        break

                if not updated:
                    task["progress"]["step_statuses"].append(step_status)

                # Update current step info
                task["progress"]["current_step"] = step_index
                task["progress"]["current_step_name"] = step_info.step_name
                task["progress"]["current_step_id"] = step_info.step_id
                task["progress"]["last_action"] = None
                task["progress"]["last_result"] = None
                task["progress"]["error_context"] = None

            # Handle step progress
            elif event.event_type.value == "step_progress" and event.step_info:
                step_info = event.step_info
                task["progress"]["progress_percent"] = step_info.progress_percent

            # Handle step completed
            elif event.event_type.value == "step_completed" and event.step_info:
                step_info = event.step_info
                step_index = step_info.step_index

                # Update step status to completed
                for ss in task["progress"]["step_statuses"]:
                    if ss.get("step") == step_index or ss.get("step_id") == step_info.step_id:
                        ss["status"] = "completed"
                        ss["completed_at"] = step_info.completed_at.isoformat() if step_info.completed_at else None
                        if step_info.duration:
                            ss["duration"] = step_info.duration
                        break

                # Update last action and result
                if step_info.outputs:
                    task["progress"]["last_action"] = step_info.outputs.get("action_type") or step_info.outputs.get(
                        "action"
                    )
                    task["progress"]["last_result"] = step_info.outputs.get("result") or step_info.outputs.get("output")

            # Handle step failed
            elif event.event_type.value == "step_failed" and event.step_info:
                step_info = event.step_info
                step_index = step_info.step_index

                # Update step status to failed
                for ss in task["progress"]["step_statuses"]:
                    if ss.get("step") == step_index or ss.get("step_id") == step_info.step_id:
                        ss["status"] = "failed"
                        ss["error"] = step_info.error
                        ss["completed_at"] = step_info.completed_at.isoformat() if step_info.completed_at else None
                        if step_info.duration:
                            ss["duration"] = step_info.duration
                        break

                # Update error context
                task["progress"]["error_context"] = {
                    "step_id": step_info.step_id,
                    "step_name": step_info.step_name,
                    "step_index": step_index,
                    "error": step_info.error,
                    "failed_at": step_info.completed_at.isoformat() if step_info.completed_at else None,
                }

            # Handle workflow completed
            elif event.event_type.value == "workflow_completed":
                task["progress"]["status"] = "completed"
                task["progress"]["current_step_name"] = "Workflow completed"

            # Handle workflow failed
            elif event.event_type.value == "workflow_failed":
                task["progress"]["status"] = "failed"
                task["progress"]["current_step_name"] = "Workflow failed"
                task["progress"]["error_context"] = {
                    "error": "; ".join(workflow_info.errors),
                    "failed_at": workflow_info.completed_at.isoformat() if workflow_info.completed_at else None,
                }

            # Handle error recovery decision
            elif event.event_type.value == "error_recovery_decision" and event.error_recovery_info:
                recovery_info = event.error_recovery_info
                task["progress"]["error_recovery"] = {
                    "error_type": recovery_info.error_type,
                    "error_message": recovery_info.error_message,
                    "recovery_action": recovery_info.recovery_action,
                    "recovery_confidence": recovery_info.recovery_confidence,
                    "recovery_reasoning": recovery_info.recovery_reasoning,
                    "max_retries": recovery_info.max_retries,
                    "retry_attempt": recovery_info.retry_attempt,
                }

            # Write updated task back to YAML
            with open(task_file, "w") as f:
                yaml.dump(task, f, default_flow_style=False)

            # Log progress update
            if event.step_info:
                logger.warning(
                    f"Background Worker: Progress update for {task_id}: "
                    f"{event.event_type.value} - {event.step_info.step_name} "
                    f"({workflow_info.completed_steps}/{workflow_info.total_steps} steps, "
                    f"{workflow_info.progress_percent:.1f}%)"
                )
            else:
                logger.warning(
                    f"Background Worker: Progress update for {task_id}: "
                    f"{event.event_type.value} "
                    f"({workflow_info.completed_steps}/{workflow_info.total_steps} steps, "
                    f"{workflow_info.progress_percent:.1f}%)"
                )

        except Exception as e:
            logger.warning(f"Background Worker: Error updating progress for task {task_id}: {e}")
            traceback.print_exc()

    def load_axn_queue(self) -> List[Dict]:
        """
        Load tasks from YAML, sorted by priority field only.

        NO MASTER_INDEX - tasks are sorted by their priority field:
        P0 > P1 > P2 > P3
        """
        tasks = []

        # Empty folder warning
        if not AXN_DIR.exists():
            logger.warning("⚠️  Background Worker: AXN task directory does not exist")
            logger.warning(f"   Expected location: {AXN_DIR}")
            logger.warning("   Background worker cannot load any tasks without this directory")
            return tasks

        yaml_tasks = {}
        yaml_files = []

        for yaml_file in AXN_DIR.glob("*.yaml"):
            if yaml_file.name.startswith("."):
                continue
            if "sync-conflict" in yaml_file.name:
                continue
            if yaml_file.name.endswith(("-removed.yaml", "-merged.yaml", "-complete.yaml", "-cancelled.yaml")):
                continue
            if "-complete" in yaml_file.name or "-blocked" in yaml_file.name or "-failed" in yaml_file.name:
                continue

            try:
                with open(yaml_file) as f:
                    task = yaml.safe_load(f)
                    if task:
                        task_id = task.get("id", yaml_file.stem)
                        yaml_tasks[task_id] = task
            except Exception as e:
                logger.warning(f"Error loading {yaml_file}: {e}")

        # Sort tasks by priority field only (NO MASTER_INDEX)
        priority_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}

        def sort_key(item):
            task_id, task = item
            return priority_order.get(task.get("priority", "P2"), 3)

        sorted_tasks = sorted(yaml_tasks.items(), key=sort_key)

        for task_id, task in sorted_tasks:
            status = task.get("status", "").upper()
            if status not in ["DONE", "COMPLETED", "BLOCKED", "REMOVED", "FAILED"]:
                tasks.append(task)

        logger.warning(f"Background Worker: Loaded {len(tasks)} pending tasks from YAML (sorted by priority)")

        # Count by priority
        priority_counts = {"P0": 0, "P1": 0, "P2": 0, "P3": 0}
        for task in tasks:
            priority_counts[task.get("priority", "P2")] = priority_counts.get(task.get("priority", "P2"), 0) + 1

        if any(priority_counts.values()):
            logger.warning(f"   Priority breakdown:")
            for priority in ["P0", "P1", "P2", "P3"]:
                if priority_counts[priority] > 0:
                    logger.warning(f"   - {priority}: {priority_counts[priority]}")

        elif len(tasks) == 0:
            logger.warning("   ℹ️  No pending tasks (all are completed, blocked, or removed)")

        return tasks

    def get_pending_tasks(self, limit: int = 5) -> List[Dict]:
        """Get multiple pending tasks for concurrent processing."""
        queue = self.load_axn_queue()
        max_concurrent = self.config.get("max_concurrent_tasks", 3)
        return queue[: min(limit, max_concurrent)]

    def _is_blocked(self, task: Dict) -> bool:
        """Check if task is blocked by dependencies."""
        deps = task.get("dependencies", [])
        if not deps:
            return False

        task_id = task.get("id", "unknown")
        retry_count = self.state.get("blocked_retries", {}).get(task_id, 0)
        max_retries = self.config.get("max_blocked_retries", 3)

        for dep_id in deps:
            dep_file = AXN_DIR / f"{dep_id}.yaml"
            if dep_file.exists():
                with open(dep_file) as f:
                    dep_task = yaml.safe_load(f)
                    dep_status = dep_task.get("status", "").upper()
                    if dep_status not in ["DONE", "COMPLETED"]:
                        if "blocked_retries" not in self.state:
                            self.state["blocked_retries"] = {}
                        self.state["blocked_retries"][task_id] = retry_count + 1
                        save_worker_state(self.state)

                        if retry_count >= max_retries:
                            return False
                        logger.warning(f"⏸️ {task_id}: Blocked by {dep_id} (retry {retry_count + 1}/{max_retries})")
                        return True

        if task_id in self.state.get("blocked_retries", {}):
            del self.state["blocked_retries"][task_id]
            save_worker_state(self.state)

        return False

    def execute_task(self, task: Dict) -> Dict[str, Any]:
        """
        Execute a task using WorkflowAXN.

        This provides full tool access (read_file, write_file, exec, glain, mindot, etc.)
        and proper task execution.

        Returns immediately after starting execution (non-blocking).
        """
        task_id = task.get("id", "unknown")
        title = task.get("title", "Untitled")
        task_path = AXN_DIR / f"{task_id}.yaml"

        result = {
            "task_id": task_id,
            "title": title,
            "started_at": datetime.now().isoformat(),
            "status": "IN_PROGRESS",
            "blocked": False,
            "error": None,
        }

        try:
            if self._is_blocked(task):
                result["blocked"] = True
                result["status"] = "BLOCKED"
                logger.warning(f"BLOCKED {task_id}: Blocked by dependencies")
                return result

            # Check if task file exists
            if not task_path.exists():
                result["error"] = f"Task file not found: {task_path}"
                result["status"] = "FAILED"
                logger.warning(f"Background Worker: ❌ Task file not found for {task_id}: {task_path}")
                return result

            logger.warning(f"Background Worker: Executing task {task_id} - {title}")

            # Check concurrent task limit
            active_count = len(self.state.get("active_tasks", []))
            max_concurrent = self.config.get("max_concurrent_tasks", 3)

            if active_count >= max_concurrent:
                logger.warning(f"SKIPPED {task_id}: Max concurrent tasks ({max_concurrent}) reached")
                result["status"] = "WAITING"
                result["note"] = f"Waiting for task slot (active: {active_count}/{max_concurrent})"
                return result

            # Use WorkflowAXN if available
            if WORKFLOWAXN_AVAILABLE and self._workflow_executor:
                try:
                    # Run the async execution in a background thread
                    # This is non-blocking - the thread runs independently
                    def _execute_in_thread():
                        try:
                            loop = asyncio.new_event_loop()
                            asyncio.set_event_loop(loop)
                            workflow_result = loop.run_until_complete(
                                self._execute_task_via_workflowaxn(task, task_path)
                            )

                            # Store result for later retrieval
                            self.task_executor._results[task_id] = workflow_result
                            logger.warning(f"Background Worker: Background thread: Task {task_id} workflow completed")

                            # Document the result
                            if workflow_result.get("status") in ["COMPLETED", "BLOCKED", "FAILED"]:
                                self.document_task_result(workflow_result)

                        except Exception as e:
                            error_msg = f"Exception in background execution: {e}"
                            error_detail = traceback.format_exc()
                            logger.warning(f"Background Worker: Background thread: {error_msg}")
                            logger.warning(f"Background Worker: Background thread: TRACEBACK:\n{error_detail}")
                            # Log to file using the worker's logger
                            if self._logger:
                                self._logger.error(f"Background thread error for task {task_id}: {error_msg}")
                                self._logger.error(f"Traceback:\n{error_detail}")
                            self.task_executor._results[task_id] = {
                                "error": error_msg,
                                "traceback": error_detail,
                                "status": "FAILED",
                            }

                    # Start background thread - this is NON-BLOCKING
                    thread = Thread(target=_execute_in_thread, daemon=True, name=f"task-{task_id}-workflow")
                    thread.start()
                    logger.warning(
                        f"Background Worker: Started background workflow execution for task {task_id} (non-blocking)"
                    )

                    # Track this task
                    if "active_tasks" not in self.state:
                        self.state["active_tasks"] = []
                    self.state["active_tasks"].append(
                        {"task_id": task_id, "started_at": datetime.now().isoformat(), "status": "RUNNING"}
                    )
                    save_worker_state(self.state)

                    # Return immediately - main thread is NOT blocked!
                    result["task_executed"] = True
                    result["status"] = "SPAWNED"
                    result["note"] = f"Task {task_id} executing via WorkflowAXN (running in background)"

                except Exception as e:
                    result["error"] = f"WorkflowAXN error: {str(e)}"
                    result["status"] = "FAILED"
                    logger.warning(f"Background Worker: ❌ WorkflowAXN error for {task_id}: {e}")
            else:
                result["error"] = "WorkflowAXN not available - cannot execute task"
                result["status"] = "FAILED"
                logger.warning(f"Background Worker: ❌ WorkflowAXN not available for {task_id}")

        except Exception as e:
            result["error"] = str(e)
            result["status"] = "FAILED"
            logger.warning(f"Background Worker: ❌ FAILED {task_id}: {e}")

        return result

    def process_tasks(self) -> Dict:
        """
        Main entry point for processing tasks.

        Runs continuously, checking for tasks every CHECK_INTERVAL_SECONDS.
        """
        # Clean up finished tasks first
        self._cleanup_finished_tasks()

        result = {"tasks_processed": 0, "tasks_started": 0, "errors": []}

        pending_tasks = self.get_pending_tasks()

        if not pending_tasks:
            return result

        max_concurrent = self.config.get("max_concurrent_tasks", 3)
        active_count = len(self.state.get("active_tasks", []))

        for task in pending_tasks:
            if active_count >= max_concurrent:
                logger.warning(f"Background Worker: Max concurrent tasks reached ({active_count}/{max_concurrent})")
                break

            try:
                task_result = self.execute_task(task)
                result["tasks_processed"] += 1

                if task_result.get("task_executed"):
                    result["tasks_started"] += 1
                    logger.warning(f"Background Worker: Started execution for {task.get('id')}")
                    active_count += 1

            except Exception as e:
                result["errors"].append(str(e))
                logger.warning(f"Background Worker: Error: {e}")

        return result

    def _create_workflow_from_task(self, task: Dict, task_path: Path) -> Optional[WorkflowDefinition]:
        """
        Create a WorkflowDefinition from an AXN task.

        Converts task YAML into a workflow structure that WorkflowAXN can execute.
        """
        if not WORKFLOWAXN_AVAILABLE or not self._workflow_executor:
            logger.warning(f"Background Worker: WorkflowAXN not available for task {task.get('id')}")
            return None

        task_id = task.get("id", "unknown")
        title = task.get("title", "Untitled")
        description = task.get("description", "")
        plan = task.get("plan", [])
        dependencies = task.get("dependencies", [])

        # Create steps from plan
        steps = []
        for idx, step_desc in enumerate(plan):
            step = Step(
                step_id=f"{task_id}_step_{idx + 1}",
                action=StepAction.EXECUTE,
                description=step_desc,
                inputs={
                    "task_id": task_id,
                    "step_number": idx + 1,
                    "task_path": str(task_path),
                },
            )
            steps.append(step)

        # If no plan steps, create a default execution step
        if not steps:
            steps.append(
                Step(
                    step_id=f"{task_id}_step_1",
                    action=StepAction.EXECUTE,
                    description=f"Execute task: {title}",
                    inputs={
                        "task_id": task_id,
                        "task_path": str(task_path),
                    },
                )
            )

        # Create workflow definition
        workflow_def = WorkflowDefinition(
            workflow_id=task_id,
            title=title,
            description=description,
            steps=steps,
            metadata={
                "task_id": task_id,
                "task_path": str(task_path),
                "priority": task.get("priority", "P2"),
                "stream": task.get("stream", "unknown"),
                "dependencies": dependencies,
                "created_at": task.get("created_at", datetime.now().isoformat()),
            },
        )

        return workflow_def

    async def _execute_task_via_workflowaxn(self, task: Dict, task_path: Path) -> Dict[str, Any]:
        """
        Execute an AXN task using WorkflowAXN.

        This provides full tool access (read_file, write_file, exec, glain, mindot, etc.)
        and proper task execution.
        """
        task_id = task.get("id", "unknown")
        result = {
            "task_id": task_id,
            "title": task.get("title", "Untitled"),
            "started_at": datetime.now().isoformat(),
            "status": "IN_PROGRESS",
            "blocked": False,
            "error": None,
            "completed_at": None,
        }

        if not WORKFLOWAXN_AVAILABLE or not self._workflow_executor:
            result["error"] = "WorkflowAXN not available"
            result["status"] = "FAILED"
            return result

        try:
            # Create workflow definition from task
            workflow_def = self._create_workflow_from_task(task, task_path)
            if not workflow_def:
                result["error"] = "Could not create workflow definition"
                result["status"] = "FAILED"
                return result

            # Store workflow definition for progress callback mapping
            self._current_workflow_def = workflow_def

            logger.warning(f"Background Worker: Executing task {task_id} via WorkflowAXN")
            logger.warning(f"   Workflow ID: {workflow_def.workflow_id}")
            logger.warning(f"   Steps: {len(workflow_def.steps)}")

            # Execute workflow (non-blocking, runs in background)
            workflow_result = await self._workflow_executor.execute(
                workflow_def=workflow_def,
                dry_run=False,
            )

            # Process result
            result["completed_at"] = datetime.now().isoformat()

            if workflow_result.success:
                result["status"] = "COMPLETED"
                result["steps_completed"] = len([s for s in workflow_result.step_results if s.success])
                result["steps_failed"] = len([s for s in workflow_result.step_results if not s.success])
                logger.warning(f"Background Worker: ✅ Task {task_id} completed successfully")
                logger.warning(f"   Steps completed: {result['steps_completed']}")
                logger.warning(f"   Steps failed: {result['steps_failed']}")
            else:
                result["status"] = "FAILED"
                result["error"] = "; ".join(workflow_result.errors)
                logger.warning(f"Background Worker: ❌ Task {task_id} failed: {result['error']}")

                # Check if blocked
                for error in workflow_result.errors:
                    if "blocked" in error.lower() or "blocker" in error.lower():
                        result["status"] = "BLOCKED"
                        result["blocked"] = True
                        result["blocker"] = error
                        break

        except Exception as e:
            result["error"] = str(e)
            result["status"] = "FAILED"
            logger.warning(f"Background Worker: ❌ Exception executing task {task_id}: {e}")
        finally:
            # Clear current workflow definition
            self._current_workflow_def = None

        return result

    def _add_to_task_list(self, list_name: str, task_id: str) -> None:
        """Helper to add task to a list in state, avoiding duplication."""
        if list_name not in self.state:
            self.state[list_name] = []
        if task_id not in self.state[list_name]:
            self.state[list_name].append(task_id)
            if list_name == "completed_tasks":
                self.state["total_completed"] = len(self.state[list_name])
            save_worker_state(self.state)

    def get_status(self) -> Dict:
        """Get current background worker status."""
        return {
            "mode": self.current_mode,
            "completed_today": len(self.tasks_completed_today),
            "total_completed": self.state.get("total_completed", 0),
            "failed": len(self.state.get("failed_tasks", [])),
            "blockers": len(self.state.get("blockers", [])),
            "active_tasks": len(self.state.get("active_tasks", [])),
            "last_checkpoint": self.state.get("last_checkpoint"),
            "config": self.config,
        }

    # === CHECKPOINT / RESUME ===
    def checkpoint(self, task_id: str = None):
        """Save current state checkpoint."""
        if task_id:
            self.state["current_task"] = task_id
        self.state["total_completed"] = len(self.state.get("completed_tasks", []))
        save_worker_state(self.state)
        logger.warning(f"💾 Checkpoint saved: {task_id or 'general'}")

    def resume(self) -> Optional[Dict]:
        """Resume from checkpoint."""
        state = load_worker_state()
        current = state.get("current_task")
        if current:
            task_file = AXN_DIR / f"{current}.yaml"
            if task_file.exists():
                with open(task_file) as f:
                    return yaml.safe_load(f)
        return None

    def document_task_result(self, result: Dict):
        """Document task result in YAML file only (NO MASTER_INDEX updates)."""
        task_id = result.get("task_id")
        if not task_id:
            return

        status = result.get("status", "")
        if status not in ["SPAWNED", "WAITING"]:
            task_file = AXN_DIR / f"{task_id}.yaml"
            task_status = (
                "DONE" if status in ["COMPLETED", "SPAWNED"] else ("BLOCKED" if status == "BLOCKED" else "FAILED")
            )

            if task_file.exists():
                with open(task_file) as f:
                    task = yaml.safe_load(f)

                task["status"] = task_status
                task["last_run"] = result.get("started_at")
                task["completion_note"] = result.get("note", "")

                if status == "BLOCKED":
                    task["blocker"] = result.get("blocker", "Unknown blocker")

                # Preserve progress section if it exists
                if "progress" in task:
                    task["progress"]["status"] = "completed" if status == "COMPLETED" else "failed"
                    if status == "COMPLETED":
                        task["progress"]["current_step_name"] = "Task completed successfully"
                    elif status == "BLOCKED":
                        task["progress"]["current_step_name"] = "Task blocked"
                    elif status == "FAILED":
                        task["progress"]["current_step_name"] = "Task failed"
                    task["progress"]["last_updated"] = datetime.now().isoformat()

                with open(task_file, "w") as f:
                    yaml.dump(task, f, default_flow_style=False)

            self.tasks_completed_today.append(result)

            # NO MASTER_INDEX UPDATE - task status is only updated in YAML file
