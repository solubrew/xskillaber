"""Shell execution tool."""

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
"""
---
<(META)>:
	docid:
	name:
	description: >
	version: 0.0.0.0.0.0
	authority: filesystem
	security: seclvl2
	<(WT)>: -32
"""
# -*- coding: utf-8 -*
# ======================================Standard Library Modules======================================================||
from os.path import abspath, dirname, join
import datetime as dt
import asyncio
import os
import re
from pathlib import Path
from typing import Any

# ======================================3rd Party Library Modules=====================================================||

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor import kahndor
from kahndor.logma import Logma
from xskillaber.tools.base import Tool
from xskillaber.utils.utilities import sanitize_command
from xskillaber.tools.system.filesystem import WriteFileTool

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", ".yaml")


class ExecTool(Tool):
    """Tool to execute shell commands."""

    def __init__(
        self,
        timeout: int = 60,
        working_dir: str | None = None,
        deny_patterns: list[str] | None = None,
        allow_patterns: list[str] | None = None,
        restrict_to_workspace: bool = False,
    ):
        self.timeout = timeout
        self.working_dir = working_dir
        self.deny_patterns = deny_patterns or [
            r"\brm\s+-[rf]{1,2}\b",  # rm -r, rm -rf, rm -fr
            r"\bdel\s+/[fq]\b",  # del /f, del /q
            r"\brmdir\s+/s\b",  # rmdir /s
            r"(?:^|[;&|]\s*)format\b",  # format (as standalone command only)
            r"\b(mkfs|diskpart)\b",  # disk operations
            r"\bdd\s+if=",  # dd
            r">\s*/dev/sd",  # write to disk
            r"\b(shutdown|reboot|poweroff)\b",  # system power
            r":\(\)\s*\{.*\};\s*:",  # fork bomb
        ]
        self.allow_patterns = allow_patterns or []
        self.restrict_to_workspace = restrict_to_workspace
        # Cache my own PID and command line for self-kill protection
        self._my_pid = os.getpid()
        try:
            with open(f"/proc/{self._my_pid}/cmdline", "r") as f:
                self._my_cmdline = f.read()
        except OSError:
            self._my_cmdline = ""

    @property
    def name(self) -> str:
        return "exec"

    @property
    def description(self) -> str:
        return "Execute a shell command and return its output. Use with caution."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "The shell command to execute",
                },
                "working_dir": {
                    "type": "string",
                    "description": "Optional working directory for the command",
                },
            },
            "required": ["command"],
        }

    async def execute(self, command: str, working_dir: str | None = None, **kwargs: Any) -> str:
        cwd = working_dir or self.working_dir or os.getcwd()

        # Check for self-kill commands before anything else
        kill_guard_error = self._validate_kill_command(command)
        if kill_guard_error:
            return kill_guard_error

        guard_error = self._guard_command(command, cwd)
        if guard_error:
            return guard_error

        try:
            # Clean up the command: sometimes LLMs include triple backticks or other artifacts
            command = command.strip()
            if command.startswith("```") and command.endswith("```"):
                # Remove code blocks if present
                lines = command.splitlines()
                if len(lines) >= 2:
                    command = "\n".join(lines[1:-1])
                else:
                    command = command[3:-3]

            process = await asyncio.create_subprocess_shell(
                sanitize_command(command),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
            )

            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=self.timeout)
            except asyncio.TimeoutError:
                process.kill()
                # Wait for the process to fully terminate so pipes are
                # drained and file descriptors are released.
                try:
                    await asyncio.wait_for(process.wait(), timeout=5.0)
                except asyncio.TimeoutError:
                    pass
                return f"Error: Command timed out after {self.timeout} seconds"

            output_parts = []

            if stdout:
                output_parts.append(stdout.decode("utf-8", errors="replace"))

            if stderr:
                stderr_text = stderr.decode("utf-8", errors="replace")
                if stderr_text.strip():
                    output_parts.append(f"STDERR:\n{stderr_text}")

            if process.returncode != 0:
                output_parts.append(f"\nExit code: {process.returncode}")

            result = "\n".join(output_parts) if output_parts else "(no output)"

            # Truncate very long output
            max_len = 10000
            if len(result) > max_len:
                result = result[:max_len] + f"\n... (truncated, {len(result) - max_len} more chars)"

            return result

        except Exception as e:
            return f"Error executing command: {str(e)}"

    def _validate_kill_command(self, command: str) -> str | None:
        """
        Validate that a kill/pkill command won't terminate senbot itself.

        This is a critical safety check to prevent the agent from accidentally
        terminating its own process via broad kill patterns.
        """
        cmd_lower = command.lower()

        # Only check commands that use kill or pkill
        if "kill" not in cmd_lower:
            return None

        # Check if this is a kill/pkill command
        is_kill_command = False
        if re.search(r"\bpkill\b", cmd_lower) or re.search(r"\bkillall\b", cmd_lower):
            is_kill_command = True
        elif re.search(r"\bkill\b", cmd_lower) and not re.search(r"%kill|kill_", cmd_lower):
            # Check if it's a standalone kill command (not part of another word)
            if re.search(r"(?:^|[\s|&;])kill\b", cmd_lower):
                is_kill_command = True

        if not is_kill_command:
            return None

        # Check if the command targets our own PID
        if str(self._my_pid) in command:
            return f"⛔ BLOCKED: Command would terminate senbot (PID {self._my_pid})"

        # Check if the command uses patterns that would match our process
        # Look for common patterns that could match senbot
        dangerous_patterns = [
            r"\bsenbot\b",  # Direct match on "senbot"
            r"\bgwenbot\b",  # Direct match on "gwenbot"
            r"\bgwen\b",  # Too broad - matches gwen process
            r"\barthr\b",  # Too broad - matches arthr process
            r"\bpython\b.*senbot",  # Python running senbot
        ]

        for pattern in dangerous_patterns:
            if re.search(pattern, cmd_lower, re.IGNORECASE):
                return f"⛔ BLOCKED: Command pattern '{pattern}' would match senbot process (PID {self._my_pid})"

        # For pkill/killall, warn about broad patterns
        if re.search(r"\bpkill\b", cmd_lower) or re.search(r"\bkillall\b", cmd_lower):
            # Extract the pattern/argument
            match = re.search(r"\b(?:pkill|killall)\s+([^\s;&|]+)", cmd_lower)
            if match:
                pattern_arg = match.group(1)
                # If the pattern doesn't contain a PID, it's a process name pattern
                if not pattern_arg.isdigit():
                    # Check if this pattern could match us
                    if "senbot" in self._my_cmdline.lower() and pattern_arg.lower() in self._my_cmdline.lower():
                        return f"⛔ BLOCKED: Pattern '{pattern_arg}' would match senbot process"

        return None

    def _guard_command(self, command: str, cwd: str) -> str | None:
        """Best-effort safety guard for potentially destructive commands."""
        cmd = command.strip()
        lower = cmd.lower()

        for pattern in self.deny_patterns:
            if re.search(pattern, lower):
                return "Error: Command blocked by safety guard (dangerous pattern detected)"

        if self.allow_patterns:
            if not any(re.search(p, lower) for p in self.allow_patterns):
                return "Error: Command blocked by safety guard (not in allowlist)"

        if self.restrict_to_workspace:
            if "..\\" in cmd or "../" in cmd:
                return "Error: Command blocked by safety guard (path traversal detected)"

            cwd_path = Path(cwd).resolve()

            win_paths = re.findall(r"[A-Za-z]:\\[^\\\"']+", cmd)
            # Only match absolute paths — avoid false positives on relative
            # paths like ".venv/bin/python" where "/bin/python" would be
            # incorrectly extracted by the old pattern.
            posix_paths = re.findall(r"(?:^|[\s|>])(/[^\s\"'>]+)", cmd)

            for raw in win_paths + posix_paths:
                try:
                    p = Path(raw.strip()).resolve()
                except OSError:
                    continue
                if p.is_absolute() and cwd_path not in p.parents and p != cwd_path:
                    return "Error: Command blocked by safety guard (path outside working dir)"

        return None


class WriteBashFileTool(WriteFileTool):
    """Tool to write a bash script to a file and execute it."""

    def __init__(self, cfg=None):
        """"""
        self.config.override(kahndor.Instruct(pxcfg).select("PythonTool").override(cfg))

    def execute(self):
        """Execute Python tool logic"""
        pass

    def validate(self):
        """Validate Bash Script tool parameters"""
        pass
        # implement code rules here or import them from a custom configuration


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
