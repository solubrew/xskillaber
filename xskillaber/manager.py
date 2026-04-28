# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
"""
---
<(META)>:
        docid:
        name:
        description: >
            Tool execution with parallel support.
            Tool registration and management.
            Text parsing for implicit tool calls.
        version: 0.0.0.0.0.0
        authority: filesystem
        security: seclvl2
        <(WT)>: -32
"""

# -*- coding: utf-8 -*
# ======================================Standard Library Modules======================================================||
import asyncio
import json
import os
import re
from dataclasses import dataclass
from enum import Enum
from os.path import dirname, join
from pathlib import Path
from typing import Any, Optional

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor.logma import Logma
from xskillaber.tools.taskaxn import AxnTool
from xskillaber.cron import CronTool
from xskillaber.tools.dalphin.dalphin import DalphinTool
from xskillaber.tools.experience import ExperienceTool
from xskillaber.tools.system.filesystem import EditFileTool, ListDirTool, ReadFileTool, WriteFileTool
from xskillaber.tools.glain.glain import GlainTool
from xskillaber.tools.eaglis.message import MessageTool
from xskillaber.tools.pycurity.pycurity import PycurityTool
from xskillaber.tools.registry import ToolRegistry
from xskillaber.tools.sandstone_health import SandstoneHealthTool
from xskillaber.extensions.sasquatch.sasquatch import SasquatchTool
from xskillaber.tools.system.shell import ExecTool
from xskillaber.tools.subagent.spawn import SpawnTool
from xskillaber.tools.subagent.spawn_zmq import SpawnSubagentTool
from xskillaber.extensions.titan.titan import TitanTool
from xskillaber.mcp.web import WebFetchTool, WebSearchTool
from xskillaber.tools.wiggum import WiggumTool
from xskillaber.tools.wiggum.wiggum_clock import WiggumClockTool

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", "manager.yaml")


# ===== Configuration Dataclasses =====
@dataclass
class ExecToolConfig:
    """Configuration for shell execution tool."""

    timeout: float = 30.0
    restrict_to_workspace: bool = False


@dataclass
class GlainConfig:
    """Configuration for Glain knowledge base."""

    enabled: bool = False
    db_path: str = "glain.db"
    device: str = "cpu"
    model_name: str = "default"
    use_hybrid: bool = False
    use_overlay: bool = False


@dataclass
class AxnConfig:
    """Configuration for AXN task management."""

    enabled: bool = False
    task_dirs: Optional[list[str]] = None


@dataclass
class WiggumConfig:
    """Configuration for Wiggum code development loop."""

    enabled: bool = False
    max_iterations: int = 10
    model: str = "default"


@dataclass
class MindotConfig:
    """Configuration for MindOT decision engine."""

    enabled: bool = False


@dataclass
class Neo4jConfig:
    """Configuration for Neo4j graph database."""

    enabled: bool = False
    uri: str = "bolt://localhost:7687"
    username: str = "neo4j"
    password: str = ""


# ===== Error Handling =====
class ErrorCategory(Enum):
    """Categories of errors for classification."""

    NETWORK = "network"
    PERMISSION = "permission"
    NOT_FOUND = "not_found"
    TIMEOUT = "timeout"
    INVALID_INPUT = "invalid_input"
    UNKNOWN = "unknown"


@dataclass
class ErrorInfo:
    """Information about a classified error."""

    category: ErrorCategory
    should_retry: bool
    message: str


class ErrorHandler:
    """Handles and classifies errors for retry logic."""

    def classify(self, error: Exception) -> ErrorInfo:
        """Classify an error and determine if it should be retried."""
        error_str = str(error).lower()

        # Network errors - retry
        if any(kw in error_str for kw in ["connection", "timeout", "network", "unreachable"]):
            return ErrorInfo(ErrorCategory.NETWORK, True, str(error))

        # Permission errors - don't retry
        if "permission" in error_str or isinstance(error, PermissionError):
            return ErrorInfo(ErrorCategory.PERMISSION, False, str(error))

        # Not found errors - don't retry
        if "not found" in error_str or isinstance(error, FileNotFoundError):
            return ErrorInfo(ErrorCategory.NOT_FOUND, False, str(error))

        # Timeout errors - retry
        if isinstance(error, asyncio.TimeoutError):
            return ErrorInfo(ErrorCategory.TIMEOUT, True, str(error))

        # Unknown - don't retry by default
        return ErrorInfo(ErrorCategory.UNKNOWN, False, str(error))


# ===== Tool Call Request =====
@dataclass
class ToolCallRequest:
    """Request to execute a tool."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolResult:
    """Result of a tool execution."""

    tool_call_id: str
    tool_name: str
    success: bool
    content: str | None = None
    error: str | None = None
    retry: bool = False  # Whether this error is retryable


class RedundancyChecker:
    """
    Checks for redundant tool calls.

    Detects when the same tool with the same arguments
    is called multiple times in succession.
    """

    def __init__(self, max_repeats: int = 2):
        """
        Initialize redundancy checker.

        Args:
            max_repeats: Maximum allowed repeats before marking as redundant
        """
        self.max_repeats = max_repeats

    def is_redundant(self, messages: list[dict], tool_name: str, tool_args: dict[str, Any]) -> bool:
        """
        Check if the same tool call with same args was just made.

        Args:
            messages: Conversation history
            tool_name: Name of the tool being called
            tool_args: Arguments to the tool

        Returns:
            True if the call is redundant
        """
        count = 0
        for msg in reversed(messages):
            if msg["role"] == "user":
                break
            if msg["role"] == "assistant" and msg.get("tool_calls"):
                for tc in msg["tool_calls"]:
                    func = tc.get("function", {})
                    if func.get("name") == tool_name:
                        try:
                            # Handle both dict and string arguments
                            raw_args = func.get("arguments", "{}")
                            if isinstance(raw_args, str):
                                prev_args = json.loads(raw_args)
                            else:
                                prev_args = raw_args

                            if prev_args == tool_args:
                                count += 1
                        except (json.JSONDecodeError, TypeError):
                            pass
            if count >= self.max_repeats:
                logma.debug(f"Detected redundant tool call: {tool_name} with args {tool_args}")
                return True
        return False


class ToolCallParser:
    """
    Parses tool calls from text responses.

    Handles fallback patterns when models don't use native tool calling:
    - minimax-style XML tags
    - Bash code blocks
    - Plain command lines
    """

    # Patterns for plain command detection
    COMMAND_PATTERNS = [
        r"^(cd|ls|grep|find|cat|head|tail|rm|mkdir|cp|mv|touch|chmod|chown)\s+.*$",
        r"^git\s+(pull|push|commit|add|status|log|diff|checkout|branch).*$",
        r"^python\s+.*\.py.*$",
        r"^pip\s+.*$",
        r"^curl\s+.*$",
        r"^wget\s+.*$",
        r"^docker\s+.*$",
        r"^podman\s+.*$",
        r"^systemctl\s+.*$",
        r"^senbot\s+.*$",
        r"^glain\s+.*$",
        # TODO: add more patterns for other tools how to make this dynamic but still safe?
    ]

    @staticmethod
    def strip_think(text: str | None) -> str | None:
        """Remove <think,…</think,> blocks and tool call tags from content."""
        if not text:
            return None
        # Remove reasoning blocks
        text = re.sub(r"<\|?assistant\|?>", "", text)
        text = re.sub(r"<think[\s\S]*?</think,?>", "", text)

        # Remove tool call tags (including unclosed or malformed ones)
        # 1. Standard tags: <tool_call name="...">...</tool_call>
        text = re.sub(r'<tool_call name="[^"]*"[\s\S]*?(?:</tool_call>|/>|$)', "", text)

        # 2. Minimax tags: <minimax:tool_call>...</minimax:tool_call>
        text = re.sub(r"<(?:minimax:)?tool_call[\s\S]*?(?:</(?:minimax:)?tool_call>|$)", "", text)

        # 3. Tool name as tag: <write_file ... /> or <write_file ...>...</write_file>
        # This covers common tool names but avoids standard HTML-like tags if possible
        # For simplicity and coverage, we match tags that look like tool names
        tool_names_re = r"(?:write_file|read_file|exec|list_dir|edit_file|glain|mindot|wiggumhammer|web_search|mcp_\w+)"
        # Handle tags with content: <tag>content</tag> -> remove everything
        text = re.sub(
            rf"<{tool_names_re}\b[^>]*?>[\s\S]*?</{tool_names_re}>",
            "",
            text,
        )
        # Handle self-closing or unclosed tags: <tag ... /> or <tag ...> (if no closing tag found)
        # We need to be careful not to match too much if the tag is unclosed.
        # If it's a self-closing tag <tag ... />, we can safely remove it.
        # Improved: match attributes correctly to avoid stopping at > inside quotes.
        text = re.sub(
            rf"<{tool_names_re}\b(?:\s+\w+=\"[^\"]*\")*\s*/>",
            "",
            text,
        )
        # If it's an unclosed tag <tag ...> (no /> and no closing tag found by previous sub),
        # we try to match <tag ... > but handle quotes.
        text = re.sub(
            rf"<{tool_names_re}\b(?:\s+\w+=\"[^\"]*\")*\s*>",
            "",
            text,
        )
        # Final fallback for really broken tags like <exec command="... (no closing >)
        text = re.sub(
            rf"<{tool_names_re}\b(?:\s+\w+=\"[^\"]*\")*\s*$",
            "",
            text,
        )
        # Final cleanup for any leftover closing tags
        text = re.sub(
            rf"</{tool_names_re}>",
            "",
            text,
        )

        # 4. Tool results: <tool_result name="...">...</tool_result>
        text = re.sub(r'<tool_result name="[\s\S]*?(?:</tool_result>|/>|$)', "", text)

        # Remove minimax internal tags that might remain if the outer tag was malformed
        text = re.sub(r"</?(?:parameter|invoke|minimax:tool_call|tool_call).*?>", "", text)

        # Remove JSON tool call blocks (e.g., {"tool": "...", "args": {...}})
        # Handle cases where multiple JSON blocks are separated by whitespace or newlines
        text = re.sub(r'\{\s*"tool":\s*"[^"]*",\s*"args":\s*\{[\s\S]*?\}\s*\}', "", text)

        return text.strip() or None

    def parse(self, text: str | None) -> list[dict[str, Any]]:
        """
        Parse tool calls from text.

        Returns a list of tool call dicts with structure:
        {
            "id": str,
            "type": "function",
            "function": {"name": str, "arguments": str (JSON)}
        }
        """
        if not text:
            return []

        # Try each pattern in order
        tool_calls = self._parse_xml_tags(text)
        if tool_calls:
            return tool_calls

        tool_calls = self._parse_minimax_tags(text)
        if tool_calls:
            return tool_calls

        tool_calls = self._parse_bash_blocks(text)
        if tool_calls:
            return tool_calls

        tool_calls = self._parse_plain_commands(text)
        return tool_calls

    def _parse_xml_tags(self, text: str) -> list[dict[str, Any]]:
        """Parse XML-style tool calls (both <tool_call name="..."> and <tool_name ...>)."""
        tool_calls = []

        # 1. Standard <tool_call name="..."> tags
        matches = re.findall(
            r'<tool_call name="([^"]*)"([^>]*)>([\s\S]*?)(?:</tool_call>|(?=<tool_call|<minimax:tool_call|$))',
            text,
        )
        for i, (name, attrs_str, content) in enumerate(matches):
            if not name:
                continue
            self._process_xml_match(tool_calls, name, attrs_str, content, f"xml_{name}_{i}")

        # 2. Tool name as tag: <write_file path="..."> or <write_file>...</write_file>
        # We only look for known tool-like patterns to avoid matching random XML/HTML
        # We also support mcp_ prefixed tools
        tool_names_pattern = (
            r"write_file|read_file|exec|list_dir|edit_file|glain|mindot|wiggumhammer|web_search|mcp_\w+"
        )
        # Find all tags that look like tool names
        all_tags = re.findall(rf"<({tool_names_pattern})\b", text)
        for tool_name in set(all_tags):
            # Match <tool_name ... /> or <tool_name ...>...</tool_name>
            # Pattern: <name (attrs) (> (content) </name> | />)
            # For unclosed tags, we stop at the next tag or end of string.
            # We must NOT match > inside attributes.
            # Improved pattern to handle attributes with > correctly.
            # We allow multiple attributes and then either a self-closing /> or a >.
            # If it's >, we look for a closing tag or end of string.
            pattern = (
                rf"<{tool_name}\b((?:\s+\w+=\"[^\"]*\")*)(?:\s*/>|>(?:([\s\S]*?)</{tool_name}>|([\s\S]*?)(?=<|$)))"
            )
            # For unclosed tags that don't even have a closing >, we need another pattern
            # <exec command="...
            unclosed_pattern = rf"<{tool_name}\b((?:\s+\w+=\"[^\"]*\")*)\s*$"

            matches = re.findall(pattern, text)
            for i, (attrs_str, content_closed, content_unclosed) in enumerate(matches):
                content = content_closed or content_unclosed or ""
                self._process_xml_match(tool_calls, tool_name, attrs_str, content, f"tag_{tool_name}_{i}")

            if not matches:
                unclosed_matches = re.findall(unclosed_pattern, text)
                for i, attrs_str in enumerate(unclosed_matches):
                    self._process_xml_match(tool_calls, tool_name, attrs_str, "", f"tag_unc_{tool_name}_{i}")

        return tool_calls

    def _process_xml_match(
        self,
        tool_calls: list,
        name: str,
        attrs_str: str,
        content: str,
        call_id: str,
    ) -> None:
        """Process a single XML tool call match and add it to the list."""
        args = {}

        # 1. Parse attributes if any
        if attrs_str:
            attr_matches = re.findall(r'(\w+)\s*=\s*"([^"]*)"', attrs_str)
            for k, v in attr_matches:
                args[k] = v

        # 2. Parse content
        content = content.strip()
        if content:
            # Clean up residual tags from content
            clean_content = re.sub(r"</?(?:parameter|invoke|minimax:tool_call|tool_call).*?>", "", content).strip()

            try:
                # If content is JSON, merge it with attributes
                # Handle cases with multiple JSON objects or trailing text by using a robust loader
                content_json = None
                try:
                    content_json = json.loads(clean_content)
                except json.JSONDecodeError:
                    # Try to find a JSON object at the start of the string
                    # This handles "Extra data" by ignoring it for the initial attempt
                    match = re.search(r"^\s*(\{[\s\S]*?\}|\[[\s\S]*?\])", clean_content)
                    if match:
                        try:
                            content_json = json.loads(match.group(1))
                        except json.JSONDecodeError:
                            pass

                if isinstance(content_json, dict):
                    args.update(content_json)
                elif content_json is not None:
                    # If it's a simple value and we don't have a main arg yet
                    if "content" not in args and name == "write_file":
                        args["content"] = clean_content
                    elif "command" not in args and name == "exec":
                        args["command"] = clean_content
                    else:
                        args["_content"] = clean_content
                else:
                    # Re-raise to trigger the fallback logic below
                    raise json.JSONDecodeError("Not valid JSON", clean_content, 0)
            except json.JSONDecodeError:
                # Not JSON, treat as raw content for appropriate tools
                if clean_content:
                    if "content" not in args and name == "write_file":
                        args["content"] = clean_content
                    elif "command" not in args and name == "exec":
                        args["command"] = clean_content
                    elif "path" not in args and name in ("read_file", "list_dir"):
                        args["path"] = clean_content
                    else:
                        # Check for key: value pairs in content
                        kv_match = re.match(r"^(\w+)\s*:\s*(.*)$", clean_content, re.MULTILINE)
                        if kv_match:
                            args[kv_match.group(1)] = kv_match.group(2).strip()
                        else:
                            args["_content"] = clean_content

        if not args and not content:
            # If still no args, maybe it was a simple tag without attributes or content
            return

        tool_calls.append(
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": json.dumps(args, ensure_ascii=False),
                },
            }
        )

    def _parse_minimax_tags(self, text: str) -> list[dict[str, Any]]:
        """Parse minimax-style XML tool call tags (including malformed)."""
        tool_calls = []

        # Find all tool call blocks (including those that might end with </invoke> or just the end of string)
        minimax_blocks = re.findall(
            r"<(?:minimax:)?tool_call>([\s\S]*?)(?:</(?:minimax:)?tool_call>|</invoke>|$)",
            text,
        )

        for i, block in enumerate(minimax_blocks):
            # If the block is empty but there's an unclosed one, re-check
            if not block and "<invoke" in text:
                # Fallback: try to find invoke/parameter directly if tool_call tag was weird
                block = text

            invoke_match = re.search(r"<invoke name=\"(.*?)\">", block)
            param_match = re.search(r"<parameter name=\"(.*?)\">([\s\S]*?)(?:</parameter>|$)", block)

            if invoke_match and param_match:
                name = invoke_match.group(1)
                param_name = param_match.group(1)
                param_val = param_match.group(2)

                # Strip potential markdown blocks from inside parameters
                clean_val = self._clean_parameter_value(param_val)

                # Clean value should NOT be wrapped in a dict here if we want to avoid double-escaping
                # when it is dumped later. But minimax format is name/parameter.
                # If we have multiple parameters, we'd need a dict.
                # For now, keep it as is but ensure we don't double-dump if it's already a string.
                args = {param_name: clean_val}
                tool_calls.append(
                    {
                        "id": f"minimax_{name}_{i}",
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps(args, ensure_ascii=False),
                        },
                    }
                )

        return tool_calls

    def _parse_bash_blocks(self, text: str) -> list[dict[str, Any]]:
        """Parse bash/sh code blocks as exec tool calls."""
        tool_calls = []

        # Handle both closed and unclosed blocks
        bash_blocks = re.findall(
            r"```(?:bash|sh)\n([\s\S]*?)(?:\n```|\n</parameter>|\n</invoke>|\n```$|\n$)",
            text,
        )

        for i, block in enumerate(bash_blocks):
            content = block.strip()
            if not content:
                continue

            # Strip any residual tags
            content = re.sub(r"</?(?:parameter|invoke|minimax:tool_call|tool_call).*?>", "", content).strip()

            tool_calls.append(
                {
                    "id": f"fallback_exec_{i}",
                    "type": "function",
                    "function": {
                        "name": "exec",
                        "arguments": json.dumps({"command": content}),
                    },
                }
            )

        return tool_calls

    def _parse_plain_commands(self, text: str) -> list[dict[str, Any]]:
        """Parse plain command lines as exec tool calls."""
        tool_calls = []

        for line in text.split("\n"):
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue

            for pattern in self.COMMAND_PATTERNS:
                if re.match(pattern, line, re.IGNORECASE):
                    tool_calls.append(
                        {
                            "id": f"plain_cmd_{len(tool_calls)}",
                            "type": "function",
                            "function": {
                                "name": "exec",
                                "arguments": json.dumps({"command": line}),
                            },
                        }
                    )
                    break

        return tool_calls

    def _clean_parameter_value(self, value: str) -> str:
        """Clean parameter value from markdown blocks and tags."""
        clean_val = value.strip()

        if clean_val.startswith("```"):
            inner_match = re.search(r"```(?:bash|sh|python|json)?\n([\s\S]*?)\n```", clean_val)
            if inner_match:
                clean_val = inner_match.group(1).strip()
            else:
                # Handle single-line or malformed blocks
                clean_val = re.sub(r"```[\s\S]*?\n?", "", clean_val).replace("```", "").strip()
                clean_val = re.sub(
                    r"</?(?:parameter|invoke|minimax:tool_call|tool_call).*?>",
                    "",
                    clean_val,
                ).strip()

        return clean_val

    @staticmethod
    def format_hint(tool_calls: list) -> str:
        """Format tool calls as concise hint, e.g. 'web_search("query")'."""

        def _fmt(tc):
            val = None
            # Extract arguments as a dictionary-like object if possible
            args = tc.arguments
            if isinstance(args, str):
                try:
                    # If it's a JSON string representing a dict, parse it
                    if args.strip().startswith("{"):
                        import json

                        parsed = json.loads(args)
                        if isinstance(parsed, dict):
                            args = parsed
                except Exception:
                    pass

            if isinstance(args, dict) and args:
                val = next(iter(args.values()), None)
            elif isinstance(args, str):
                val = args
            elif isinstance(args, list) and args:
                val = str(args[0])

            if not isinstance(val, str):
                return tc.name
            return f'{tc.name}("{val[:40]}…")' if len(val) > 40 else f'{tc.name}("{val}")'

        return ", ".join(_fmt(tc) for tc in tool_calls)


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
        tool_calls: list[ToolCallRequest],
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
            parallel_results = await self._execute_parallel(parallel_calls, context=context)
            results.extend(parallel_results)

        # Execute serial tools sequentially
        for tc in serial_calls:
            result = await self._execute_one(tc, context=context)
            results.append(result)

        return results

    async def _execute_parallel(
        self,
        tool_calls: list[ToolCallRequest],
        context: dict[str, Any] | None = None,
    ) -> list[ToolResult]:
        """Execute multiple independent tools in parallel."""
        semaphore = asyncio.Semaphore(self.max_concurrent)

        async def _execute_with_semaphore(tc: ToolCallRequest) -> ToolResult:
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
        tool_call: ToolCallRequest,
        context: dict[str, Any] | None = None,
    ) -> ToolResult:
        """Execute a single tool call with error handling."""
        try:
            # SPECIAL HANDLING: Run wiggumhammer in sub-agent background task
            if tool_call.name == "wiggumhammer" and self.wiggum_manager:
                task_args = tool_call.arguments
                task_description = task_args.get("task", "Wiggum task")
                task_id = f"wiggum_{tool_call.id}_{int(asyncio.get_event_loop().time())}"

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
            logma.info("Tool call: {}({})", tool_call.name, args_str[:200])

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
            logma.warning("Tool {} timed out after {}s", tool_call.name, self.default_timeout)
            info = self.error_handler.classify(e)
            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=False,
                error=f"Tool timed out after {self.default_timeout}s",
                retry=info.should_retry,
            )

        except asyncio.CancelledError as e:
            logma.warning("Tool {} was cancelled", tool_call.name)
            return ToolResult(
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                success=False,
                error="Tool execution was cancelled",
                retry=True,
            )

        except PermissionError as e:
            logma.warning("Tool {} permission denied: {}", tool_call.name, e)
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

            log_level = logma.warning if info.should_retry else logma.error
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


# ===== Stub for LLM Provider =====
class LLMProvider:
    """Base class for LLM providers (stub for now)."""

    pass


# ===== Stub for CronService =====
class CronService:
    """Cron scheduling service (stub for now)."""

    pass


class ToolManager:
    """
    Manages tool registration and configuration.

    Extracted from AgentLoop to improve modularity and testability.
    """

    def __init__(
        self,
        workspace: Path,
        registry: "ToolRegistry | None" = None,
        exec_config: "ExecToolConfig | None" = None,
        glain_config: "GlainConfig | None" = None,
        neo4j_config: "Neo4jConfig | None" = None,
        brave_api_key: "str | None" = None,
        restrict_to_workspace: bool = False,
        shadow_config: "dict | None" = None,
        agent_name: str = "morg",
    ):
        self.workspace = workspace
        self.registry = registry or ToolRegistry()
        self.exec_config = exec_config
        self.glain_config = glain_config
        self.neo4j_config = neo4j_config
        self.brave_api_key = brave_api_key
        self.restrict_to_workspace = restrict_to_workspace
        self.shadow_config = shadow_config
        self.agent_name = agent_name

        # Initialize ToolRegistry with ShadowTool config
        if registry:
            self.registry = registry
        else:
            self.registry = ToolRegistry(shadow_config=shadow_config, agent_name=agent_name)

    def register_default_tools(
        self,
        provider: "LLMProvider | None" = None,
        axn_config: "AxnConfig | None" = None,
        wiggum_config: "WiggumConfig | None" = None,
        mindot_config: "MindotConfig | None" = None,
        cron_service: "CronService | None" = None,
        subagent_manager: Any = None,
        send_callback: Any = None,
        experiences_store: Any = None,
        process_manager: Any = None,
        zmq_manager: Any = None,
        sandstone_manager: Any = None,
    ) -> None:
        """Register the default set of tools."""
        self._register_filesystem_tools()
        self._register_exec_tool()
        self._register_glain_tool()
        self._register_axn_tool(axn_config)
        self._register_wiggum_tools(wiggum_config, provider)
        self._register_mindot_tool(mindot_config)
        self._register_web_tools()
        self._register_message_tool(send_callback)
        self._register_spawn_tool(subagent_manager, zmq_manager)  # Pass zmq_manager for ZMQ-based spawn
        self._register_subagent_bus_tools(zmq_manager)
        self._register_experience_tool(experiences_store)
        self._register_cron_tool(cron_service)
        self._register_process_status_tool(process_manager)
        self._register_sandstone_tool(sandstone_manager)
        self._register_pycurity_tool()
        self._register_dalphin_tool()
        self._register_titan_tool()
        self._register_sasquatch_tool()

    def _register_filesystem_tools(self) -> None:
        """Register filesystem tools (read, write, edit, list)."""
        allowed_dir = self.workspace if self.restrict_to_workspace else None
        for cls in (ReadFileTool, WriteFileTool, EditFileTool, ListDirTool):
            self.registry.register(cls(workspace=self.workspace, allowed_dir=allowed_dir))

    def _register_exec_tool(self) -> None:
        """Register shell execution tool."""
        exec_config = self.exec_config or ExecToolConfig()
        self.registry.register(
            ExecTool(
                working_dir=str(self.workspace),
                timeout=exec_config.timeout,
                restrict_to_workspace=self.restrict_to_workspace,
            )
        )

    def _register_glain_tool(self) -> None:
        """Register Glain knowledge base tool."""
        from xskillaber.config.schema import GlainConfig

        glain_config = self.glain_config or GlainConfig()
        if not glain_config.enabled:
            return

        glain_kwargs: dict = {
            "db_path": str(self.workspace / glain_config.db_path),
            "device": glain_config.device,
            "model_name": glain_config.model_name,
            "use_hybrid": glain_config.use_hybrid,
            "use_overlay": glain_config.use_overlay,
        }

        # Setup Neo4j if configured
        if self.neo4j_config and self.neo4j_config.enabled:
            os.environ["NEO4J_URI"] = "bolt://192.168.1.67:7687"
            os.environ["NEO4J_USERNAME"] = "neo4j"
            os.environ["NEO4J_PASSWORD"] = "arthr-neo4j"

        self.registry.register(GlainTool(**glain_kwargs))

    def _register_axn_tool(self, axn_config: "AxnConfig | None") -> None:
        """Register AXN task management tool if configured."""
        if not axn_config or not axn_config.enabled:
            return

        task_dirs = axn_config.task_dirs or [str(self.workspace / "zz-work_")]
        glain_tool = self.registry.get("glain")
        mindot_tool = self.registry.get("mindot")
        self.registry.register(
            AxnTool(
                task_dirs=task_dirs,
                glain_tool=glain_tool,
                mindot_tool=mindot_tool,
                workspace=self.workspace,
            )
        )
        logma.info("Axn task management integrated")

    def _register_wiggum_tools(
        self,
        wiggum_config: "WiggumConfig | None",
        provider: "LLMConfig | None",
    ) -> None:
        """Register Wiggum and WiggumClock tools if configured."""
        if not wiggum_config or not wiggum_config.enabled:
            return

        axn_tool = self.registry.get("taskaxn")
        telegram_tool = self.registry.get("telegram")
        glain_tool = self.registry.get("glain")

        wiggum_tool = WiggumTool(
            workspace=self.workspace,
            max_iterations=wiggum_config.max_iterations,
            model=wiggum_config.model,
            llm_provider=provider,
            glain_tool=glain_tool,
            axn_tool=axn_tool,
            telegram_tool=telegram_tool,
        )
        self.registry.register(wiggum_tool)
        logma.info("Wiggum code development loop integrated with provider, Glain, AXN, and Telegram")

        # Integrate WiggumClock (Task Decomposition)
        mindot_tool = self.registry.get("mindot")
        self.registry.register(WiggumClockTool(mindot_tool=mindot_tool, glain_tool=glain_tool))
        logma.info("WiggumClock (wigumclock) task decomposition integrated")

    def _register_mindot_tool(self, mindot_config: "MindotConfig | None") -> None:
        """Register MindOT decision engine tool if configured."""
        from mindot import xskillaber as mindot

        if hasattr(mindot, "MindOTTool"):
            self.registry.register(mindot.MindOTTool())
            logma.info("MindOT decision engine integrated")
        else:
            logma.warning("MindOT module found but MindOTTool is missing")

    def _register_web_tools(self) -> None:
        """Register web search and fetch tools."""
        self.registry.register(WebSearchTool(api_key=self.brave_api_key))
        self.registry.register(WebFetchTool())

    def _register_message_tool(self, send_callback: Any) -> None:
        """Register message sending tool."""
        self.registry.register(MessageTool(send_callback=send_callback))

    def _register_spawn_tool(self, subagent_manager: Any, zmq_manager: Any = None) -> None:
        """
        Register subagent spawning tool.

        Priority:
        1. ZMQ-based SpawnSubagentTool (if ZMQ enabled) - non-blocking, with status tracking
        2. Fallback to old SpawnTool (if no ZMQ) - local asyncio tasks

        Args:
            subagent_manager: The SubagentManager for fallback (old spawn)
            zmq_manager: The ZMQManager for ZMQ-based spawning (preferred)
        """
        # Use ZMQ-based spawn tool if available (Task #69)
        if zmq_manager and zmq_manager.enabled:
            spawn_tool = SpawnSubagentTool(zmq_manager=zmq_manager)
            self.registry.register(spawn_tool)
            logma.info("ZMQ-based SpawnSubagentTool registered (non-blocking)")
        else:
            # Fallback to old spawn tool
            self.registry.register(SpawnTool(manager=subagent_manager))
            logma.info("Fallback: old SpawnTool registered (local asyncio)")

    def _register_subagent_bus_tools(self, zmq_manager: Any) -> None:
        """Register SubagentBus management tools."""
        if not zmq_manager:
            return

        from xskillaber.tools.subagent.subagent_bus import (
            SubagentStatusTool,
            ListSubagentsTool,
            KillSubagentTool,
            SubagentCompletionTool,
        )
        from xskillaber.tools.subagent.subagent_bus_extended import SubagentBusStatusReportTool

        self.registry.register(SubagentStatusTool(zmq_manager=zmq_manager))
        self.registry.register(ListSubagentsTool(zmq_manager=zmq_manager))
        self.registry.register(KillSubagentTool(zmq_manager=zmq_manager))
        self.registry.register(SubagentCompletionTool(zmq_manager=zmq_manager))

        # Register extended status report tool (Task #71)
        # This requires an AgentLoop reference which we might not have yet
        # It's better to register it and set the context later or pass it if available
        status_report_tool = SubagentBusStatusReportTool()
        self.registry.register(status_report_tool)

        logma.info("SubagentBus management tools registered including ogma protocols status reporting")

    def _register_experience_tool(self, experiences_store: Any) -> None:
        """Register experience/learning tool."""
        self.registry.register(ExperienceTool(experiences_store))

    def _register_cron_tool(self, cron_service: "CronService | None") -> None:
        """Register cron scheduling tool if available."""
        if cron_service:
            self.registry.register(CronTool(cron_service))

    def _register_pycurity_tool(self) -> None:
        """Register pycurity security utility tool."""
        self.registry.register(PycurityTool(workspace=self.workspace.parent))
        logma.info("Pycurity security tool registered")

    def _register_dalphin_tool(self) -> None:
        """Register Dalphin DevOps & environment-awareness tool."""
        self.registry.register(DalphinTool(workspace=self.workspace))
        logma.info("Dalphin DevOps tool registered")

    def _register_process_status_tool(self, process_manager: Any) -> None:
        """Register process status tool for long-running processes."""
        if not process_manager:
            return

        from xskillaber.tools.system.process_status import ProcessStatusTool

        self.registry.register(ProcessStatusTool(process_manager=process_manager))
        logma.info("ProcessStatusTool registered")

    def _register_sandstone_tool(self, sandstone_manager: Any) -> None:
        """Register Sandstone health check tool (Task P2-1)."""
        if not sandstone_manager:
            return

        self.registry.register(SandstoneHealthTool(sandstone_manager=sandstone_manager))
        logma.info("SandstoneHealthTool registered")

    def _register_titan_tool(self) -> None:
        """Register Titan container management tool."""
        self.registry.register(TitanTool())
        logma.info("Titan container management tool registered")

    def _register_sasquatch_tool(self) -> None:
        """Register Sasquatch package distribution tool."""
        self.registry.register(SasquatchTool(workspace=self.workspace))
        logma.info("Sasquatch package distribution tool registered")

    async def execute(self, name: str, params: dict[str, Any]) -> str:
        """Delegate tool execution to the registry."""
        return await self.registry.execute(name, params)

    def set_tool_context(self, channel: str, chat_id: str, message_id: str | None = None) -> None:
        """Update context for all tools that need routing info."""
        if message_tool := self.registry.get("message"):
            if isinstance(message_tool, MessageTool):
                message_tool.set_context(channel, chat_id, message_id)

        # Support both old SpawnTool and new ZMQ-based SpawnSubagentTool
        if spawn_tool := self.registry.get("spawn"):
            if isinstance(spawn_tool, SpawnTool):
                spawn_tool.set_context(channel, chat_id)
            # Import ZMQ spawn tool type check
            from xskillaber.tools.subagent.spawn_zmq import SpawnSubagentTool

            if isinstance(spawn_tool, SpawnSubagentTool):
                spawn_tool.set_context(channel, chat_id)

        if cron_tool := self.registry.get("cron"):
            if isinstance(cron_tool, CronTool):
                cron_tool.set_context(channel, chat_id)

        # Update SubagentBusStatusReportTool with agent loop reference
        if status_report_tool := self.registry.get("subagent_bus_status_report"):
            from xskillaber.tools.subagent.subagent_bus_extended import (
                SubagentBusStatusReportTool,
            )

            if isinstance(status_report_tool, SubagentBusStatusReportTool):
                # Try to find agent loop in parent caller or rely on lazy set if available
                pass


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
