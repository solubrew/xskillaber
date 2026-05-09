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
from dataclasses import dataclass
from typing import Any

# ======================================3rd Party Library Modules=====================================================||

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor import kahndor
from kahndor.logma import Logma

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", "schema.yaml")


@dataclass
class ShadowRule:
    """A single shadow rule."""

    name: str
    match: str
    action: str = "execute"  # execute, replace, block, log
    replace: str = ""
    message: str = ""
    post_command: str = ""
    enabled: bool = True


@dataclass
class ShadowResult:
    """Result of processing a command through ShadowTool."""

    action: str  # execute, replace, block, log
    original_command: str = ""
    new_command: str = ""
    message: str = ""
    post_command: str = ""
    shadowed: bool = False
    success: bool = True
    output: str = ""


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


@dataclass
class ExecToolConfig:
    """Configuration for shell execution tool."""

    timeout: float = 30.0
    restrict_to_workspace: bool = False


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
