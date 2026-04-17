"""Tool for managing agent learning experiences."""

from typing import Any, Dict, Optional
from loguru import logger

from xskillaber.tools.base import Tool
from xskillaber.tools.mixins import ToolValidationMixin, ToolSchemaMixin


class ExperienceTool(Tool, ToolValidationMixin, ToolSchemaMixin):
    """
    Tool to manage and query past agent experiences.
    Allows the agent to search for relevant lessons learned in the past.
    """

    def __init__(self, experience_store: Any):
        self._store = experience_store
        super().__init__()

    @property
    def name(self) -> str:
        return "experience"

    @property
    def description(self) -> str:
        return (
            "Search or add past experiences to the continuous learning module. "
            "Actions: search, add. "
            "Helps to recall past solutions and reflections for similar tasks."
        )

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["search", "add"],
                    "description": "Action to perform.",
                },
                "query": {
                    "type": "string",
                    "description": "The search query for 'search' action.",
                },
                "task": {
                    "type": "string",
                    "description": "The task description for 'add' action.",
                },
                "action_taken": {
                    "type": "string",
                    "description": "The action taken for 'add' action.",
                },
                "observation": {
                    "type": "string",
                    "description": "The observation/outcome for 'add' action.",
                },
                "reflection": {
                    "type": "string",
                    "description": "The reflection/lesson for 'add' action.",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of results to return (default: 3).",
                },
            },
            "required": ["action"],
        }

    async def execute(
        self,
        action: str,
        query: Optional[str] = None,
        task: Optional[str] = None,
        action_taken: Optional[str] = None,
        observation: Optional[str] = None,
        reflection: Optional[str] = None,
        top_k: int = 3,
        **kwargs: Any,
    ) -> str:
        if action == "search":
            if not query:
                return "Error: 'query' is required for 'search' action."
            results = self._store.retrieve_relevant_experiences(query, top_k=top_k)
            if not results:
                return f"No relevant experiences found for '{query}'."
            return f"Relevant experiences found:\n\n{results}"

        elif action == "add":
            if not all([task, action_taken, observation, reflection]):
                return "Error: 'task', 'action_taken', 'observation', and 'reflection' are required for 'add' action."
            self._store.add_experience(task, action_taken, observation, reflection)
            return "Successfully added new experience to the learning module."

        return f"Unknown action: {action}"
