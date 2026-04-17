"""Tool execution with parallel support."""

import asyncio
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from xskillaber.error_handler import ErrorHandler

from skillator.tool_manager import ToolManager
from xskillaber.providers.base import ToolCallRequest


@dataclass
class ToolResult:
    """Result of a tool execution."""

    tool_call_id: str
    tool_name: str
    success: bool
    content: str | None = None
    error: str | None = None
    retry: bool = False  # Whether this error is retryable


class ToolExecutor:
    """
    Executes tool calls with support for parallel execution.

    Features:
    - Parallel execution of independent tools
    - Timeout handling per tool
    - Error categorization via ErrorHandler
    - Result aggregation
    - Retry hints for transient errors
    """

    # Tools that should NOT be parallelized (have side effects or dependencies)
    SERIAL_TOOLS = {
        "spawn",  # Spawns sub-agent
        "message",  # Sends message to user
        "edit_file",  # File modifications
        "write_file",  # File modifications
        "delete_file",  # File modifications
        "bash",  # Terminal commands often have side effects
    }

    def __init__(
        self,
        tools: "ToolManager",
        max_concurrent: int = 5,
        default_timeout: float = 180.0,
        error_handler: Optional[ErrorHandler] = None,
        wiggum_manager: Any = None,
    ):
        self.tools = tools
        self.max_concurrent = max_concurrent
        self.default_timeout = default_timeout
        self.error_handler = error_handler or ErrorHandler()
        self.wiggum_manager = wiggum_manager

    async def execute_all(
        self,
        tool_calls: list["ToolCallRequest"],
        context: dict[str, Any] | None = None,
    ) -> list[ToolResult]:
        """
        Execute multiple tool calls, parallelizing when possible.

        Args:
            tool_calls: List of tool calls to execute
            context: Optional context for execution (channel, chat_id, etc)

        Returns:
            List of results in the same order as input
        """
        if not tool_calls:
            return []

        # Single tool - just execute it
        if len(tool_calls) == 1:
            result = await self._execute_one(tool_calls[0], context=context)
            return [result]

        # Categorize tools into serial and parallel groups
        serial_calls = []
        parallel_calls = []

        for tc in tool_calls:
            if tc.name in self.SERIAL_TOOLS:
                serial_calls.append(tc)
            else:
                parallel_calls.append(tc)

        results: list[ToolResult] = []

        # Execute parallel tools first
        if parallel_calls:
            parallel_results = await self._execute_parallel(
                parallel_calls, context=context
            )
            results.extend(parallel_results)

        # Execute serial tools sequentially
        for tc in serial_calls:
            result = await self._execute_one(tc, context=context)
            results.append(result)

        return results

    async def _execute_parallel(
        self,
        tool_calls: list["ToolCallRequest"],
        context: dict[str, Any] | None = None,
    ) -> list[ToolResult]:
        """Execute multiple independent tools in parallel."""
        semaphore = asyncio.Semaphore(self.max_concurrent)

        async def _execute_with_semaphore(tc: "ToolCallRequest") -> ToolResult:
            async with semaphore:
                return await self._execute_one(tc, context=context)

        tasks = [_execute_with_semaphore(tc) for tc in tool_calls]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Convert exceptions to error results
        final_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                final_results.append(
                    ToolResult(
                        tool_call_id=tool_calls[i].id,
                        tool_name=tool_calls[i].name,
                        success=False,
                        error=str(result),
                        retry=True,
                    )
                )
            else:
                final_results.append(result)

        return final_results

    async def _execute_one(
        self,
        tool_call: "ToolCallRequest",
        context: dict[str, Any] | None = None,
    ) -> ToolResult:
        """Execute a single tool call with error handling."""
        try:
            # SPECIAL HANDLING: Run wiggum in sub-agent background task
            if tool_call.name == "wiggum" and self.wiggum_manager:
                task_args = tool_call.arguments
                task_description = task_args.get("task", "Wiggum task")
                task_id = (
                    f"wiggum_{tool_call.id}_{int(asyncio.get_event_loop().time())}"
                )

                # Extract context if available
                channel = (context or {}).get("channel", "cli")
                chat_id = (context or {}).get("chat_id", "direct")

                asyncio.create_task(
                    self.wiggum_manager.run_subagent(
                        task_id=task_id,
                        task=task_description,
                        args=task_args,
                        channel=channel,
                        chat_id=chat_id,
                    )
                )
                return ToolResult(
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    success=True,
                    content=f"🤖 Wiggum task started in background (Task ID: {task_id})\n\nI'll notify you when it's complete.",
                )

            args_str = json.dumps(tool_call.arguments, ensure_ascii=False)
            logger.info("Tool call: {}({})", tool_call.name, args_str[:200])

            result = await asyncio.wait_for(
                self.tools.execute(tool_call.name, tool_call.arguments),
                timeout=self.default_timeout,
            )

            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=True,
                content=str(result) if result else None,
            )

        except asyncio.TimeoutError as e:
            logger.warning(
                "Tool {} timed out after {}s", tool_call.name, self.default_timeout
            )
            info = self.error_handler.classify(e)
            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=False,
                error=f"Tool timed out after {self.default_timeout}s",
                retry=info.should_retry,
            )

        except asyncio.CancelledError as e:
            logger.warning("Tool {} was cancelled", tool_call.name)
            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=False,
                error="Tool execution was cancelled",
                retry=True,
            )

        except PermissionError as e:
            logger.warning("Tool {} permission denied: {}", tool_call.name, e)
            info = self.error_handler.classify(e)
            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=False,
                error=f"Permission denied: {e}",
                retry=info.should_retry,
            )

        except Exception as e:
            # Use ErrorHandler for classification
            info = self.error_handler.classify(e)

            log_level = logger.warning if info.should_retry else logger.error
            log_level("Tool {} failed [{}]: {}", tool_call.name, info.category.value, e)

            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=False,
                error=str(e),
                retry=info.should_retry,
            )

    def format_result(self, result: ToolResult) -> str:
        """Format a tool result for the LLM."""
        if result.success:
            return result.content or "Tool completed successfully."
        else:
            retry_hint = " (will retry)" if result.retry else ""
            return f"Error: {result.error}{retry_hint}"
