from __future__ import annotations

"""Wiggum sub-agent management."""


import asyncio
from typing import TYPE_CHECKING

from loguru import logger

if TYPE_CHECKING:
    from xskillaber.tools.registry import ToolRegistry
    from senbot.bus.queue import MessageBus


class WiggumManager:
    """
    Manages Wiggum sub-agent execution.

    Runs WigumHammer tasks in sub-agents to avoid blocking main loop.
    Reports back via Telegram, AXN, and Glain.
    Uses semaphore to limit concurrent tasks and retry with exponential backoff.
    """

    def __init__(
        self,
        tools: ToolRegistry,
        bus: MessageBus,
        semaphore: asyncio.Semaphore | None = None,
    ):
        self.tools = tools
        self.bus = bus
        # Limit concurrent Wiggum tasks to avoid overwhelming the LLM
        self._semaphore = semaphore or asyncio.Semaphore(1)

    async def run_subagent(
        self,
        task_id: str,
        task: str,
        args: dict,
        channel: str,
        chat_id: str,
    ) -> None:
        """
        Run WigumHammer task in a sub-agent.

        Fire-and-forget pattern - runs in background.
        """
        async with self._semaphore:
            try:
                # 1. Create AXN task
                await self._create_axn_task(task_id, task)

                # 2. Run the wiggum tool with retry logic
                result = await self._run_with_retry(args)

                # 3. Store to Glain
                await self._store_to_glain(task_id, task, result)

                # 4. Update AXN task status
                await self._update_axn_task(task_id, result)

                # 5. Send Telegram notification
                await self._send_notification(task_id, result, channel, chat_id)

            except Exception as e:
                await self._handle_failure(task_id, str(e), channel, chat_id)

    async def _create_axn_task(self, task_id: str, task: str) -> None:
        """Create AXN task for tracking."""
        axn_tool = self.tools.get("axn")
        if axn_tool:
            try:
                await axn_tool.execute(
                    action="add",
                    task=f"WigumHammer: {task[:50]}",
                    priority="high",
                    metadata={"task_id": task_id, "type": "wiggum"},
                )
            except Exception as e:
                logger.warning("Failed to create AXN task: {}", e)

    async def _run_with_retry(
        self, args: dict, max_retries: int = 3, base_delay: int = 2
    ) -> str:
        """Run wiggum tool with exponential backoff retry."""
        wiggum_tool = self.tools.get("wiggum")
        if not wiggum_tool:
            raise Exception("Wiggum tool not available")

        result = None
        for attempt in range(max_retries):
            try:
                result = await wiggum_tool.execute(**args)
                return result
            except Exception as e:
                if attempt < max_retries - 1:
                    delay = base_delay * (2**attempt)
                    logger.warning(
                        f"WigumHammer attempt {attempt+1} failed: {e}. Retrying in {delay}s..."
                    )
                    await asyncio.sleep(delay)
                else:
                    raise

        return result or "No result"

    async def _store_to_glain(self, task_id: str, task: str, result: str) -> None:
        """Store task result to Glain."""
        glain_tool = self.tools.get("glain")
        if glain_tool:
            try:
                await glain_tool.execute(
                    action="add",
                    text=f"WigumHammer Task Result\n\nTask: {task}\nResult: {result}",
                    metadata={
                        "task_id": task_id,
                        "type": "wiggum",
                        "status": "completed",
                    },
                )
            except Exception as e:
                logger.warning("Failed to store to Glain: {}", e)

    async def _update_axn_task(self, task_id: str, result: str) -> None:
        """Update AXN task status."""
        axn_tool = self.tools.get("axn")
        if axn_tool:
            try:
                await axn_tool.execute(
                    action="update",
                    task_id=task_id,
                    status="completed",
                    result=result[:500],
                )
            except Exception as e:
                logger.warning("Failed to update AXN task: {}", e)

    async def _send_notification(
        self, task_id: str, result: str, channel: str, chat_id: str
    ) -> None:
        """Send completion notification via Telegram."""
        from senbot.bus.events import OutboundMessage

        status_emoji = "✅" if result and "error" not in result.lower() else "❌"
        try:
            await self.bus.publish_outbound(
                OutboundMessage(
                    channel=channel,
                    chat_id=chat_id,
                    content=f"{status_emoji} WigumHammer Task Complete (ID: {task_id})\n\n{result[:500] if result else 'No result'}",
                )
            )
        except Exception as e:
            logger.warning("Failed to send notification: {}", e)

    async def _handle_failure(
        self, task_id: str, error: str, channel: str, chat_id: str
    ) -> None:
        """Handle task failure."""
        from senbot.bus.events import OutboundMessage

        error_msg = f"❌ WigumHammer failed: {error}"
        logger.error("WigumHammer sub-agent failed: {}", error)

        # Update AXN as failed
        axn_tool = self.tools.get("axn")
        if axn_tool:
            try:
                await axn_tool.execute(
                    action="update", task_id=task_id, status="failed", result=error
                )
            except OSError:
                pass
        try:
            await self.bus.publish_outbound(
                OutboundMessage(channel=channel, chat_id=chat_id, content=error_msg)
            )
        except OSError:
            pass
