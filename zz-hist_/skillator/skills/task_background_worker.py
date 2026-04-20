"""
Background Task Worker - Continuous AXN Task Processor
Runs continuously to process pending tasks from taskaxn/tasks directory
Includes state persistence, checkpoint/resume, and config loading

import logging
logger = logging.getLogger("task_background_worker")
KEY FEATURE: Uses WorkflowAXN to execute AXN tasks with full tool access
Runs continuously regardless of user activity or messaging
"""

import yaml
import json
import asyncio
from datetime import datetime
from typing import Optional, List, Dict, Any
from pathlib import Path
from threading import Thread

# Import WorkflowAXN components
try:
    from workflowaxn.core.executor import WorkflowExecutor, ExecutionMode
    from workflowaxn.models.workflow import WorkflowDefinition, Step, StepAction, ConditionType

    WORKFLOWAXN_AVAILABLE = True
except ImportError:
    WORKFLOWAXN_AVAILABLE = False
    logger.warning("⚠️  Background Worker: WorkflowAXN not available - falling back to basic execution")

# === CONFIGURATION (Defaults, will be overridden by config) ===
CHECK_INTERVAL_SECONDS = 30
MAX_CONCURRENT_WORKERS = 3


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
    CONFIG_FILE = SKILLS_DIR / "task_worker_config.yaml"


# Initialize with default workspace (will be overridden by HeartbeatService)
_initialize_paths(Path.home() / ".senbot" / "workspace")


# === CONFIG LOADING ===
def load_worker_config() -> dict:
    """Load background worker configuration."""
    default_config = {
        "max_runtime_hours": 8,
        "checkpoint_interval_minutes": 15,
        "retry_attempts": 3,
        "notify_on_complete": True,
        "check_interval_seconds": 30,
        "max_blocked_retries": 3,
        "max_concurrent_workers": 3,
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
        "current_task": None,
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
        self._axn = None  # Will be set via set_axn() - kept for compatibility

    def set_axn(self, axn_instance):
        """Set the AXN instance (kept for compatibility, not used with WorkflowAXN)."""
        self._axn = axn_instance

    def check_task_status(self, task_id: str) -> Dict:
        """Check if a task is still running or completed."""
        if task_id in self._results:
            return {"status": "COMPLETED", "result": self._results[task_id]}
        elif task_id in self._active_tasks:
            return {"status": "RUNNING", "started": self._active_tasks[task_id].get("started_at")}
        return {"status": "UNKNOWN"}

    def get_active_count(self) -> int:
        """Get count of active tasks based on state file."""
        # Return 0 since we track active tasks in TaskBackgroundWorker state now
        return 0


# === MAIN BACKGROUND WORKER ===
class TaskBackgroundWorker:
    """
    Continuous background task worker.
    Handles task queue, execution, and worker coordination.
    Runs continuously regardless of user activity or messaging.
    """

    def __init__(self, axn=None, subagent_bus=None, workspace_path: Optional[Path] = None, logger=None):
        # Initialize paths with provided workspace (from HeartbeatService)
        if workspace_path:
            _initialize_paths(workspace_path)

        self._logger = logger
        self.tasks_completed_today: List[Dict] = []

        # Task execution (uses WorkflowAXN for full tool access)
        self.task_executor = TaskExecutor()
        if axn:
            self.task_executor.set_axn(axn)

        # Subagent spawning (for future use - e.g., spawning dedicated subagents for specific tasks)
        self._subagent_bus = subagent_bus

        # WorkflowAXN executor for task execution
        self._workflow_executor = None
        if WORKFLOWAXN_AVAILABLE:
            try:
                self._workflow_executor = WorkflowExecutor(
                    execution_mode=ExecutionMode.HYBRID,  # Use subagents for parallel steps
                    max_parallel_steps=self.config.get("max_concurrent_workers", 3),
                    logger=self._logger,
                    mindot_enabled=False,  # MindOT handled by main agent
                )
                logger.warning("Background Worker: WorkflowAXN initialized successfully")
            except Exception as e:
                logger.warning(f"Background Worker: Warning - Could not initialize WorkflowAXN: {e}")
                self._workflow_executor = None

        # Load config and state
        self.config = load_worker_config()
        self.state = load_worker_state()

        # Override interval from config
        global CHECK_INTERVAL_SECONDS
        CHECK_INTERVAL_SECONDS = self.config.get("check_interval_seconds", 30)

        self._print_startup_status()

    def set_axn(self, axn_instance):
        """Set the AXN instance after initialization."""
        self.task_executor.set_axn(axn_instance)

    def set_subagent_bus(self, bus):
        """Set the SubagentBus after initialization (for future use)."""
        self._subagent_bus = bus

    def _cleanup_completed_tasks(self) -> None:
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

                    # Update completed tasks list if not already tracked
                    if status == "COMPLETED":
                        if "completed_tasks" not in self.state:
                            self.state["completed_tasks"] = []
                        if task_id not in self.state["completed_tasks"]:
                            self.state["completed_tasks"].append(task_id)
                            self.state["total_completed"] = len(self.state["completed_tasks"])
                    elif status == "FAILED":
                        if "failed_tasks" not in self.state:
                            self.state["failed_tasks"] = []
                        if task_id not in self.state["failed_tasks"]:
                            self.state["failed_tasks"].append(task_id)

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
                logger.warning(f"   - Max Parallel Steps: {self.config.get('max_concurrent_workers', 3)}")
        else:
            logger.warning(f"   - Status: ⚠️  Not available - tasks will not execute")

        # Config summary
        logger.warning(f"\n⚙️  Configuration:")
        logger.warning(f"   - Check interval: {self.config.get('check_interval_seconds', 30)} seconds")
        logger.warning(f"   - Max concurrent workers: {self.config.get('max_concurrent_workers', 3)}")
        logger.warning(f"   - Max runtime: {self.config.get('max_runtime_hours', 8)} hours")
        logger.warning(f"   - Checkpoint interval: {self.config.get('checkpoint_interval_minutes', 15)} minutes")

        # State summary
        logger.warning(f"\n💾 State:")
        logger.warning(f"   - Completed today: {len(self.tasks_completed_today)}")
        logger.warning(f"   - Total completed: {self.state.get('total_completed', 0)}")
        logger.warning(f"   - Failed tasks: {len(self.state.get('failed_tasks', []))}")
        logger.warning(f"   - Active tasks: {len(self.state.get('active_tasks', []))}")

        logger.warning("=" * 70 + "\n")

    def process_tasks(self) -> Dict:
        """Main entry point for processing tasks (called continuously)."""
        # Clean up completed task entries first
        self._cleanup_completed_tasks()

        result = {"tasks_processed": 0, "tasks_started": 0, "errors": []}

        # Get pending tasks directly from AXN directory
        pending_tasks = self._load_tasks_from_directory()

        if not pending_tasks:
            # No pending tasks - this is normal
            return result

        max_concurrent = self.config.get("max_concurrent_workers", 3)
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

    def _load_tasks_from_directory(self) -> List[Dict]:
        """
        Load tasks directly from AXN directory YAML files.

        No MASTER_INDEX dependency - reads task files directly.
        Returns list of pending tasks sorted by priority.
        """
        tasks = []

        if not AXN_DIR.exists():
            logger.warning("⚠️  Background Worker: AXN task directory does not exist")
            logger.warning(f"   Expected location: {AXN_DIR}")
            logger.warning("   Background worker cannot load any tasks without this directory")
            return tasks

        yaml_tasks = {}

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

        # Sort tasks by priority
        priority_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}

        def sort_key(item):
            task_id, task = item
            priority = task.get("priority", "P2")
            return (priority_order.get(priority, 3), task_id)

        sorted_tasks = sorted(yaml_tasks.items(), key=sort_key)

        for task_id, task in sorted_tasks:
            status = task.get("status", "").upper()
            # Only include tasks that are not already done/completed/blocked/failed
            if status not in ["DONE", "COMPLETED", "BLOCKED", "REMOVED", "FAILED"]:
                tasks.append(task)

        logger.warning(f"Background Worker: Loaded {len(tasks)} pending tasks from AXN directory")

        return tasks

    def get_top_task(self) -> Optional[Dict]:
        """Get the highest priority pending task."""
        queue = self._load_tasks_from_directory()
        return queue[0] if queue else None

    def get_pending_tasks(self, limit: int = 5) -> List[Dict]:
        """Get multiple pending tasks for concurrent processing."""
        queue = self._load_tasks_from_directory()
        max_concurrent = self.config.get("max_concurrent_workers", 3)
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
            max_concurrent = self.config.get("max_concurrent_workers", 3)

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
                            logger.warning(f"Background Worker: Background thread: {error_msg}")
                            self.task_executor._results[task_id] = {"error": error_msg, "status": "FAILED"}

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
                        {
                            "task_id": task_id,
                            "workflow_id": f"workflow-{task_id}",
                            "started_at": datetime.now().isoformat(),
                            "status": "RUNNING",
                        }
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

    def _create_workflow_from_task(self, task: Dict, task_path: Path) -> Optional[WorkflowDefinition]:
        """
        Create a WorkflowDefinition from an AXN task.

        Converts the task YAML into a workflow structure that WorkflowAXN can execute.
        """
        if not WORKFLOWAXN_AVAILABLE or not self._workflow_executor:
            logger.warning(f"Background Worker: WorkflowAXN not available for task {task.get('id')}")
            return None

        task_id = task.get("id", "unknown")
        title = task.get("title", "Untitled")
        description = task.get("description", "")
        plan = task.get("plan", [])
        dependencies = task.get("dependencies", [])

        # Create steps from the plan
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
        and proper task execution that SubagentBus cannot provide.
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

            logger.warning(f"Background Worker: Executing task {task_id} via WorkflowAXN")
            logger.warning(f"   Workflow ID: {workflow_def.workflow_id}")
            logger.warning(f"   Steps: {len(workflow_def.steps)}")

            # Execute workflow (non-blocking, runs in background)
            # This will use SubagentBus internally for parallelism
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

        return result

    def get_status(self) -> Dict:
        """Get current background worker status."""
        return {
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
        """Document task result in YAML file."""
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
                with open(task_file, "w") as f:
                    yaml.dump(task, f, default_flow_style=False)

            self.tasks_completed_today.append(result)
