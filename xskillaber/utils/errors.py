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
import asyncio
import datetime as dt
from enum import Enum
from dataclasses import dataclass

# ======================================3rd Party Library Modules=====================================================||

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor import kahndor
from kahndor.logma import Logma

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", ".yaml")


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


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
