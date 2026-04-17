"""Wiggum tool for running specialized code development loops."""

import asyncio
import uuid
from typing import Any, Dict, Optional
from pathlib import Path
from loguru import logger

from xskillaber.tools.base import Tool

# Limits to prevent 413 Payload Too Large errors
MAX_MESSAGES = 10  # Maximum conversation messages to include
MAX_TOOL_OUTPUT = 1000  # Maximum characters per tool output
MAX_PROMPT_CHARS = 2500  # Hard limit on total prompt size


def _aggressive_truncate(messages: list, max_chars: int = MAX_PROMPT_CHARS) -> list:
    """
    Aggressively truncate messages to fit within token limits.
    This prevents 413 Payload Too Large errors from the LLM provider.
    """
    if not messages:
        return messages

    # First, limit message count
    limited = messages[-MAX_MESSAGES:] if len(messages) > MAX_MESSAGES else messages

    # Calculate current size
    current_size = sum(len(str(m.get("content", ""))) for m in limited)

    if current_size <= max_chars:
        return limited

    # Need to truncate individual messages
    truncated = []
    for msg in limited:
        content = str(msg.get("content", ""))
        if len(content) > MAX_TOOL_OUTPUT:
            content = (
                content[:MAX_TOOL_OUTPUT]
                + f"\n... [truncated {len(content) - MAX_TOOL_OUTPUT} chars]"
            )
        truncated.append({**msg, "content": content})

    return truncated


class WiggumTool(Tool):
    """
    Tool to run the Ralph Wiggum specialized code development loop.

    Ralph Wiggum is a subagent loop that focuses on code development
    and testing using a Red-Green-Refactor cycle.
    """

    def __init__(
        self,
        workspace: Path,
        max_iterations: int = 10,
        model: Optional[str] = None,
        llm_provider: Optional[Any] = None,
        glain_tool: Optional[Any] = None,
        axn_tool: Optional[Any] = None,
        telegram_tool: Optional[Any] = None,
    ):
        self._workspace = workspace
        self._max_iterations = max_iterations
        self._model = model
        self._llm_provider = llm_provider
        self._glain_tool = glain_tool
        self._axn_tool = axn_tool
        self._telegram_tool = telegram_tool
        super().__init__()

    @property
    def name(self) -> str:
        return "wiggum"

    @property
    def description(self) -> str:
        return (
            "Run a specialized Ralph Wiggum code development loop for a specific task. "
            "Ralph will write code, create tests, and iterate until the tests pass. "
            "Best used for well-defined coding tasks or bug fixes."
        )

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "description": "The coding task or bug fix for Ralph to handle.",
                },
                "max_iterations": {
                    "type": "integer",
                    "description": "Optional: maximum iterations for the loop (default from config).",
                },
                "model": {
                    "type": "string",
                    "description": "Optional: specific model for Ralph to use.",
                },
            },
            "required": ["task"],
        }

    async def execute(
        self,
        task: str,
        max_iterations: Optional[int] = None,
        model: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        """
        Executes the Ralph Wiggum loop in a BACKGROUND SUB-AGENT to avoid blocking main loop.
        Returns immediately with a status message, then continues processing in background.
        """
        # Run the actual loop in background to avoid blocking main agent
        asyncio.create_task(self._run_wiggum_background(task, max_iterations, model))

        # Return immediately - don't block the main agent loop
        return (
            f"🎯 Ralph Wiggum sub-agent started in background for task: {task[:60]}...\n"
            f"Will continue working on this task while you can do other things.\n"
            f"Results will be stored in Glain when complete."
        )

    async def _run_wiggum_background(
        self,
        task: str,
        max_iterations: Optional[int] = None,
        model: Optional[str] = None,
    ) -> None:
        """Background task that runs the actual Wiggum loop."""
        task_id = None

        # 1. Create AXN task at start
        if self._axn_tool:
            try:
                task_id = str(uuid.uuid4())[:8]
                await self._axn_tool.execute(
                    action="add",
                    task=f"WigumHammer: {task[:50]}...",
                    description=task,
                    priority="medium",
                    metadata={"type": "wiggum", "task_id": task_id},
                )
                logger.info(f"Created AXN task {task_id} for WigumHammer")
            except Exception as e:
                logger.warning(f"Failed to create AXN task: {e}")

        # 2. Run the actual WigumHammer loop
        try:
            from wigumhammer.ralph import RalphWiggumLoop, RalphResult

            # Truncate task to prevent 413 errors
            truncated_task = task[:500] if len(task) > 500 else task

            loop = RalphWiggumLoop(
                task=truncated_task,
                workspace=self._workspace,
                model=model or self._model,
                max_iterations=max_iterations or self._max_iterations,
                llm_provider=self._llm_provider,  # Use senbot's LLM provider
            )

            result = await loop.run()

            # Normalize result into a structured dict for downstream usage
            record: dict[str, Any]
            if isinstance(result, RalphResult):
                record = {
                    "status": result.status,
                    "content": result.content,
                    "iterations_count": result.iterations_count,
                    "tools_used": list(result.tools_used or []),
                    "fixes": list(result.fixes or []),
                    "risk_assessment": (
                        getattr(
                            result.risk_assessment, "model_dump", None
                        )()  # pydantic/dataclass friendly
                        if hasattr(result.risk_assessment, "model_dump")
                        else getattr(result.risk_assessment, "__dict__", None)
                    ),
                    "reflection": result.reflection,
                }
            elif isinstance(result, dict):
                record = result
            else:
                record = {
                    "status": "unknown",
                    "content": str(result),
                    "iterations_count": 0,
                    "tools_used": [],
                }

            # 3. Persist to Glain
            if self._glain_tool:
                try:
                    meta = {
                        "type": "rl_wiggum",
                        "status": record.get("status"),
                        "iterations": record.get("iterations_count"),
                        "tools_used": record.get("tools_used", []),
                        "fixes": record.get("fixes", []),
                    }
                    if record.get("reflection"):
                        meta["reflection"] = record["reflection"]
                    if record.get("risk_assessment"):
                        meta["risk_assessment"] = record["risk_assessment"]

                    text = (
                        f"[WIGGUM RL] Task: {task}\n"
                        f"Status: {meta.get('status')} | Iterations: {meta.get('iterations')}\n"
                        f"Summary:\n{record.get('content','')}\n"
                        + (
                            "\nFixes:\n- " + "\n- ".join(meta.get("fixes", []))
                            if meta.get("fixes")
                            else ""
                        )
                    )
                    await self._glain_tool.execute(
                        action="add", text=text, metadata=meta
                    )
                except Exception as e:
                    logger.warning("Failed to add Wiggum result to Glain: {}", e)

            # 4. Update AXN task status
            if self._axn_tool and task_id:
                try:
                    status = (
                        "completed" if record.get("status") == "success" else "failed"
                    )
                    await self._axn_tool.execute(
                        action="update",
                        task_id=task_id,
                        status=status,
                        result=f"Status: {record.get('status')}, Iterations: {record.get('iterations_count')}",
                    )
                except Exception as e:
                    logger.warning(f"Failed to update AXN task: {e}")

            # 5. Send Telegram notification
            if self._telegram_tool:
                try:
                    status_emoji = "✅" if record.get("status") == "success" else "❌"
                    msg = (
                        f"{status_emoji} WigumHammer Complete\n"
                        f"Task: {task[:40]}...\n"
                        f"Status: {record.get('status')}\n"
                        f"Iterations: {record.get('iterations_count')}"
                    )
                    if record.get("fixes"):
                        msg += f"\nFixes: {len(record.get('fixes', []))}"
                    await self._telegram_tool.execute(message=msg)
                except Exception as e:
                    logger.warning(f"Failed to send Telegram notification: {e}")

            # Log final result
            logger.info("Wiggum background task completed: {}", record.get("status"))

        except ImportError:
            logger.error("wigumhammer module not found")
            # Update AXN as failed
            if self._axn_tool and task_id:
                try:
                    await self._axn_tool.execute(
                        action="update",
                        task_id=task_id,
                        status="failed",
                        result="Module not found",
                    )
                except OSError:
                    pass
        except Exception as e:
            logger.error("Error in WiggumTool background task: {}", e)
            # Update AXN as failed
            if self._axn_tool and task_id:
                try:
                    await self._axn_tool.execute(
                        action="update",
                        task_id=task_id,
                        status="failed",
                        result=str(e)[:100],
                    )
                except OSError:
                    pass
