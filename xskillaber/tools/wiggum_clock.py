"""WiggumClock tool for continuous task decomposition."""

from typing import Any, Dict, Optional
from loguru import logger

from xskillaber.tools.base import Tool

_ACTIONS = """
Actions
-------
decompose  task=<str>  [depth=<int>]  [context=<str>]
    Decompose a complex task into a structured hierarchy of sub-tasks.
    Automatically evaluates feasibility and priority of each chunk via MindOT.
    Persists the resulting plan to Glain for future reference.
"""


class WiggumClockTool(Tool):
    """
    Tool to continuously decompose complex tasks into smaller, actionable chunks.

    Uses MindOT decision loops to evaluate and prioritize sub-tasks.
    Ideally used in the planning phase of a project.
    """

    def __init__(
        self, mindot_tool: Optional[Any] = None, glain_tool: Optional[Any] = None
    ):
        self._mindot = mindot_tool
        self._glain = glain_tool
        super().__init__()

    @property
    def name(self) -> str:
        return "wigumclock"

    @property
    def description(self) -> str:
        return (
            "Decompose a complex task into a structured hierarchy of sub-tasks. "
            "Uses MindOT to evaluate feasibility and priority of each chunk. "
            "Returns a structured plan (Project -> Operation -> Job -> Task).\n\n"
            + _ACTIONS
        )

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "description": "The complex task to decompose.",
                },
                "depth": {
                    "type": "integer",
                    "description": "How many levels deep to decompose (default: 2).",
                    "default": 2,
                },
                "context": {
                    "type": "string",
                    "description": "Optional additional context or constraints for decomposition.",
                },
            },
            "required": ["task"],
        }

    async def execute(
        self, task: str, depth: int = 2, context: Optional[str] = None, **kwargs: Any
    ) -> str:
        """Executes the task decomposition loop."""
        logger.info(f"WiggumClock: Decomposing task: {task[:50]}...")

        try:
            # Phase 1: Initial decomposition via MindOT if available
            # If MindOT isn't available, we'll return a basic structure or an error
            if not self._mindot:
                return "Error: MindOT tool is required for WiggumClock decomposition but not available."

            # Construct MindOT context for decomposition
            mindot_ctx = {
                "target": "task_decomposition",
                "task": task,
                "additional_context": context,
                "max_depth": depth,
                "criteria": [
                    {"name": "actionability", "weight": 0.4},
                    {"name": "dependency_clarity", "weight": 0.3},
                    {"name": "risk_reduction", "weight": 0.3},
                ],
            }

            logger.debug("WiggumClock calling MindOT for decomposition")
            mindot_res = await self._mindot.execute(context=mindot_ctx)

            # Phase 2: Persist the plan to Glain
            if self._glain:
                try:
                    meta = {
                        "type": "task_decomposition",
                        "original_task": task[:100],
                        "source": "wiggum_clock",
                    }
                    await self._glain.execute(
                        action="add",
                        text=f"Decomposition Plan for: {task}\n\n{mindot_res}",
                        metadata=meta,
                    )
                except Exception as e:
                    logger.warning(f"WiggumClock failed to persist plan to Glain: {e}")

            return f"Task Decomposition Plan:\n\n{mindot_res}"

        except Exception as e:
            logger.error(f"Error in WiggumClockTool: {e}")
            return f"Error during task decomposition: {str(e)}"
