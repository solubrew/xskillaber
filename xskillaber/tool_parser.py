"""Text parsing for implicit tool calls."""

import json
import re
from typing import Any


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
        text = re.sub(
            r"<(?:minimax:)?tool_call[\s\S]*?(?:</(?:minimax:)?tool_call>|$)", "", text
        )

        # 3. Tool name as tag: <write_file ... /> or <write_file ...>...</write_file>
        # This covers common tool names but avoids standard HTML-like tags if possible
        # For simplicity and coverage, we match tags that look like tool names
        tool_names_re = r"(?:write_file|read_file|exec|list_dir|edit_file|glain|mindot|wiggum|web_search|mcp_\w+)"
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
        text = re.sub(
            r"</?(?:parameter|invoke|minimax:tool_call|tool_call).*?>", "", text
        )

        # Remove JSON tool call blocks (e.g., {"tool": "...", "args": {...}})
        # Handle cases where multiple JSON blocks are separated by whitespace or newlines
        text = re.sub(
            r'\{\s*"tool":\s*"[^"]*",\s*"args":\s*\{[\s\S]*?\}\s*\}', "", text
        )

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
            self._process_xml_match(
                tool_calls, name, attrs_str, content, f"xml_{name}_{i}"
            )

        # 2. Tool name as tag: <write_file path="..."> or <write_file>...</write_file>
        # We only look for known tool-like patterns to avoid matching random XML/HTML
        # We also support mcp_ prefixed tools
        tool_names_pattern = r"write_file|read_file|exec|list_dir|edit_file|glain|mindot|wiggum|web_search|mcp_\w+"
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
            pattern = rf"<{tool_name}\b((?:\s+\w+=\"[^\"]*\")*)(?:\s*/>|>(?:([\s\S]*?)</{tool_name}>|([\s\S]*?)(?=<|$)))"
            # For unclosed tags that don't even have a closing >, we need another pattern
            # <exec command="...
            unclosed_pattern = rf"<{tool_name}\b((?:\s+\w+=\"[^\"]*\")*)\s*$"

            matches = re.findall(pattern, text)
            for i, (attrs_str, content_closed, content_unclosed) in enumerate(matches):
                content = content_closed or content_unclosed or ""
                self._process_xml_match(
                    tool_calls, tool_name, attrs_str, content, f"tag_{tool_name}_{i}"
                )

            if not matches:
                unclosed_matches = re.findall(unclosed_pattern, text)
                for i, attrs_str in enumerate(unclosed_matches):
                    self._process_xml_match(
                        tool_calls, tool_name, attrs_str, "", f"tag_unc_{tool_name}_{i}"
                    )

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
            clean_content = re.sub(
                r"</?(?:parameter|invoke|minimax:tool_call|tool_call).*?>", "", content
            ).strip()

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
                        kv_match = re.match(
                            r"^(\w+)\s*:\s*(.*)$", clean_content, re.MULTILINE
                        )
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
            param_match = re.search(
                r"<parameter name=\"(.*?)\">([\s\S]*?)(?:</parameter>|$)", block
            )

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
            content = re.sub(
                r"</?(?:parameter|invoke|minimax:tool_call|tool_call).*?>", "", content
            ).strip()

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
            inner_match = re.search(
                r"```(?:bash|sh|python|json)?\n([\s\S]*?)\n```", clean_val
            )
            if inner_match:
                clean_val = inner_match.group(1).strip()
            else:
                # Handle single-line or malformed blocks
                clean_val = (
                    re.sub(r"```[\s\S]*?\n?", "", clean_val).replace("```", "").strip()
                )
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
            return (
                f'{tc.name}("{val[:40]}…")' if len(val) > 40 else f'{tc.name}("{val}")'
            )

        return ", ".join(_fmt(tc) for tc in tool_calls)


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

    def is_redundant(
        self, messages: list[dict], tool_name: str, tool_args: dict[str, Any]
    ) -> bool:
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
                return True
        return False
