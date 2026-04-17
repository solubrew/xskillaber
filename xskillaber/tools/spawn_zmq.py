"""ZMQ-based subagent spawning tool for non-blocking background tasks."""

import subprocess
from typing import Any, TYPE_CHECKING
from loguru import logger

from xskillaber.tools.base import Tool

if TYPE_CHECKING:
    from xskillaber.zmq_integration import ZMQManager


class SpawnSubagentTool(Tool):
    """
    ZMQ-based subagent spawning tool for non-blocking background task execution.

    Unlike the old SpawnTool which used local asyncio tasks, this tool delegates
    work to ZMQ subagents that can complete independently and report results
    via the SubagentBus message system.

    Key benefits over old SpawnTool:
    - Non-blocking: main agent returns immediately after spawning
    - Result notification: SubagentBus delivers completion events
    - Status tracking: Can check subagent status via management tools
    - Lifecycle control: Can kill/stop subagents if needed

    AXN INTEGRATION:
    - All spawned subagent tasks are tracked in AXN for proper task management
    - Task lifecycle: create -> running -> completed/failed
    - Enables estimation, review, and metrics
    """

    def __init__(
        self, zmq_manager: "ZMQManager | None" = None, send_callback: Any = None
    ):
        self._zmq_manager = zmq_manager
        self._origin_channel = "cli"
        self._origin_chat_id = "direct"
        self._send_callback = send_callback

    def set_zmq_manager(self, zmq_manager: "ZMQManager") -> None:
        """Set the ZMQ manager (for lazy initialization)."""
        self._zmq_manager = zmq_manager

    def set_context(self, channel: str, chat_id: str) -> None:
        """Set the origin context for result notifications."""
        logger.info(
            "[SPAWN_TOOL] set_context called: channel={}, chat_id={}", channel, chat_id
        )
        self._origin_channel = channel
        self._origin_chat_id = chat_id

    def set_send_callback(self, send_callback: Any) -> None:
        """Set the callback for sending result notifications."""
        self._send_callback = send_callback

    @property
    def name(self) -> str:
        return "spawn"

    @property
    def description(self) -> str:
        return (
            "Spawn a ZMQ subagent to handle a task in the background. "
            "Use this for complex or time-consuming tasks that can run independently. "
            "The subagent will complete the task and report back when done via the SubagentBus. "
            "Use 'subagent_status' to check SubagentBus health, 'list_subagents' to see running subagents, "
            "and 'kill_subagent' to stop a subagent if needed."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "description": "The task for the subagent to complete",
                },
                "label": {
                    "type": "string",
                    "description": "Optional short label for the task (for display)",
                },
            },
            "required": ["task"],
        }

    async def execute(self, task: str, label: str | None = None, **kwargs: Any) -> str:
        """
        Spawn a ZMQ subagent to execute the given task.

        This method:
        1. Validates ZMQ SubagentBus availability
        2. Creates an AXN task for tracking
        3. Spawns a new subagent via SubagentBus
        4. Delegates the task to the subagent
        5. Returns immediately (non-blocking)

        Returns:
            Status message indicating the subagent was started.
        """
        if not self._zmq_manager or not self._zmq_manager.enabled:
            return "❌ SubagentBus is not enabled. Cannot spawn subagents via ZMQ."

        display_label = label or task[:30] + ("..." if len(task) > 30 else "")

        # Create AXN task FIRST for proper tracking
        axn_task_id = await self._create_axn_task(task=task, label=display_label)

        try:
            # Step 1: Spawn a new subagent via SubagentBus
            subagent_id = self._zmq_manager.spawn_subagent(
                name=display_label,
                capabilities=["web_search", "filesystem", "shell", "execute"],
                metadata={
                    "task": task,
                    "label": display_label,
                    "axn_task_id": axn_task_id,
                },
            )

            if not subagent_id:
                await self._update_axn_task(
                    axn_task_id, status="failed", error="Failed to spawn subagent"
                )
                return "❌ Failed to spawn subagent via SubagentBus."

            # Step 2: Delegate the task to the subagent
            delegate_result = await self._zmq_manager.delegate_to_subagent(
                subagent_id=subagent_id,
                action="execute",
                payload={"task": task, "axn_task_id": axn_task_id},
            )

            if not delegate_result:
                # Clean up: kill the subagent since delegation failed
                self._zmq_manager.kill_subagent(subagent_id)
                await self._update_axn_task(
                    axn_task_id, status="failed", error="Failed to delegate task"
                )
                return "❌ Failed to delegate task to subagent."

            # Step 3: Track the subagent with AXN task ID
            if isinstance(delegate_result, dict) and "task_id" in delegate_result:
                self._track_subagent(
                    subagent_id=subagent_id,
                    task_id=delegate_result["task_id"],
                    axn_task_id=axn_task_id,
                    task=task,
                    label=display_label,
                )

            # Step 4: Handle delegate result - properly extract result summary
            # Handle both string and dict responses from delegate
            if isinstance(delegate_result, str):
                result_summary = delegate_result
            elif isinstance(delegate_result, dict):
                result_val = delegate_result.get("result")
                if isinstance(result_val, dict):
                    result_summary = result_val.get("result", "Task completed")
                elif isinstance(result_val, str):
                    result_summary = result_val
                else:
                    result_summary = str(result_val) if result_val else "Task completed"
            else:
                result_summary = "Task completed"

            # Step 5: Update AXN task to complete
            await self._update_axn_task(
                axn_task_id, status="complete", result=result_summary
            )

            # Step 6: Send completion notification to user
            logger.info(
                "[NOTIFY] About to call _notify_completion for subagent {}", subagent_id
            )
            await self._notify_completion(
                subagent_id=subagent_id,
                label=display_label,
                result=result_summary,
            )
            logger.info(
                "[NOTIFY] _notify_completion completed for subagent {}", subagent_id
            )

            # Step 7: Return result to user
            task_id_for_log = (
                delegate_result.get("task_id")
                if isinstance(delegate_result, dict)
                else "unknown"
            )
            logger.info(
                "ZMQ subagent completed [{}] for task: {} (AXN: {})",
                task_id_for_log,
                display_label,
                axn_task_id,
            )

            # Return the actual result, not just "started" message
            return (
                f"✅ Subagent [{display_label}] completed!\n\n"
                f"**Result:** {result_summary[:500]}"
            )

        except Exception as e:
            logger.error("Failed to spawn ZMQ subagent: {}", e)
            await self._update_axn_task(axn_task_id, status="failed", error=str(e))
            return f"❌ Failed to spawn subagent: {str(e)}"

    async def _create_axn_task(self, task: str, label: str) -> str:
        """Create an AXN task for tracking this subagent execution."""
        try:
            # Use AXN CLI to create a task
            result = subprocess.run(
                [
                    "python3",
                    "-m",
                    "axn.cli",
                    "add",
                    label,
                    "--stream",
                    "subagent",
                    "--priority",
                    "normal",
                    "--description",
                    f"ZMQ Subagent: {task[:100]}",
                ],
                cwd="/home/solubrew/.senbot/workspace/projects/axn",
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                # Extract task ID from output (format: "Created task: TSKXX")
                for line in result.stdout.split("\n"):
                    if "TSK" in line:
                        return line.strip().split()[-1]
            logger.warning(f"Failed to create AXN task: {result.stderr}")
        except Exception as e:
            logger.warning(f"AXN task creation failed: {e}")
        return f"subagent_{label[:8]}"

    async def _update_axn_task(
        self,
        axn_task_id: str,
        status: str = "active",
        error: str = None,
        result: str = None,
    ) -> None:
        """Update AXN task status."""
        try:
            if axn_task_id.startswith("subagent_"):
                return  # Skip if not a real AXN task

            cmd = ["update", axn_task_id, "--status", status]
            if error:
                cmd.extend(["--notes", error])
            if result:
                cmd.extend(["--notes", f"Result: {result}"])

            subprocess.run(
                ["python3", "-m", "axn.cli"] + cmd,
                cwd="/home/solubrew/.senbot/workspace/projects/axn",
                capture_output=True,
                timeout=5,
            )
        except Exception as e:
            logger.warning(f"AXN task update failed: {e}")

    def _track_subagent(
        self,
        subagent_id: str,
        task_id: str,
        axn_task_id: str,
        task: str,
        label: str,
    ) -> None:
        """
        Track subagent for lifecycle management and result notification.

        This method stores subagent metadata for:
        - Result notification when the subagent completes
        - Lifecycle tracking (Task #70)
        - Status monitoring (Task #71)

        Also updates the AXN task with subagent info.
        """
        # Store tracking info in ZMQManager for lifecycle management
        if not hasattr(self._zmq_manager, "_tracked_subagents"):
            self._zmq_manager._tracked_subagents = {}

        self._zmq_manager._tracked_subagents[subagent_id] = {
            "task_id": task_id,
            "axn_task_id": axn_task_id,
            "task": task,
            "label": label,
            "origin_channel": self._origin_channel,
            "origin_chat_id": self._origin_chat_id,
            "status": "running",
            "created_at": __import__("datetime").datetime.now().isoformat(),
        }

        logger.debug(
            "Tracking subagent {} for task {} (AXN: {}, label: {})",
            subagent_id,
            task_id,
            axn_task_id,
            label,
        )

    async def _notify_completion(
        self,
        subagent_id: str,
        label: str,
        result: str,
    ) -> None:
        """Send completion notification to the user via Telegram."""
        logger.info(
            "[NOTIFY] _notify_completion called: subagent_id={}, send_callback={}",
            subagent_id,
            "SET" if self._send_callback else "NOT SET",
        )

        if not self._send_callback:
            logger.warning(
                "[NOTIFY] No send_callback configured, skipping notification"
            )
            return

        # Get origin info from tracked subagent
        tracked = {}
        if hasattr(self._zmq_manager, "_tracked_subagents"):
            tracked = self._zmq_manager._tracked_subagents.get(subagent_id, {})

        channel = tracked.get("origin_channel", self._origin_channel)
        chat_id = tracked.get("origin_chat_id", self._origin_chat_id)

        logger.info("[NOTIFY] channel={}, chat_id={}", channel, chat_id)

        if not channel or not chat_id:
            logger.warning("[NOTIFY] No channel/chat_id for notification")
            return

        # Build notification message
        notification = f"✅ **Subagent Completed**\n\n"
        notification += f"**Task:** {label}\n"
        notification += f"**Result:** {result[:500]}"
        if len(result) > 500:
            notification += "..."

        try:
            from senbot.bus.events import OutboundMessage

            msg = OutboundMessage(
                channel=channel,
                chat_id=chat_id,
                content=notification,
                metadata={"subagent_id": subagent_id, "type": "subagent_completion"},
            )
            logger.info(
                "[NOTIFY] About to call send_callback with OutboundMessage: channel={}, chat_id={}",
                channel,
                chat_id,
            )
            await self._send_callback(msg)
            logger.info(
                "[NOTIFY] Sent completion notification for subagent {}", subagent_id
            )
        except Exception as e:
            logger.error("[NOTIFY] Failed to send completion notification: {}", e)
