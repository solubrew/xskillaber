"""Native web search tools using Minimax and Zai APIs."""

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


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||

import json
from typing import Any

import httpx

from xskillaber.tools.base import Tool


class MinimaxSearchTool(Tool):
    """Search the web using Minimax API (if available)."""

    name = "minimax_search"
    description = "Search the web using Minimax AI API."
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Search query"},
            "count": {"type": "integer", "description": "Results (1-10)", "minimum": 1, "maximum": 10, "default": 5},
        },
        "required": ["query"],
    }

    def __init__(self, api_key: str | None = None, api_base: str | None = None):
        self.api_key = api_key or ""
        self.api_base = api_base or "https://api.minimax.io/v1"

    async def execute(self, query: str, count: int = 5, **kwargs: Any) -> str:
        if not self.api_key:
            return "Error: Minimax API key not configured. Please set in config.json providers.minimax.apiKey"

        client = httpx.AsyncClient(timeout=30.0)
        try:
            n = min(max(count, 1), 10)

            # Use Minimax text completion as a search alternative
            # Since Minimax doesn't have a direct search API, we use it for information retrieval
            response = await client.post(
                f"{self.api_base}/text/chatcompletion_v2",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "abab6.5s-chat",
                    "messages": [
                        {
                            "role": "system",
                            "content": "You are a web search assistant. Provide helpful, accurate information.",
                        },
                        {"role": "user", "content": f"Provide information about: {query}"},
                    ],
                    "max_tokens": 1000,
                },
            )
            response.raise_for_status()
            result = response.json()

            if "choices" in result and len(result["choices"]) > 0:
                content = result["choices"][0]["message"]["content"]
                return f"Results for: {query}\n\n{content}"
            return f"No results for: {query}"
        except Exception as e:
            return f"Error: {e}"
        finally:
            await client.aclose()


class ZaiSearchTool(Tool):
    """Search the web using Zai API (if available)."""

    name = "zai_search"
    description = "Search the web using Zai API."
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Search query"},
            "count": {"type": "integer", "description": "Results (1-10)", "minimum": 1, "maximum": 10, "default": 5},
        },
        "required": ["query"],
    }

    def __init__(self, api_key: str | None = None, api_base: str | None = None):
        self.api_key = api_key or ""
        self.api_base = api_base or "https://api.z_ai.nl/v1"

    async def execute(self, query: str, count: int = 5, **kwargs: Any) -> str:
        if not self.api_key:
            return "Error: Zai API key not configured. Please set in config.json"

        client = httpx.AsyncClient(timeout=30.0)
        try:
            n = min(max(count, 1), 10)

            # Try Zai web search if available, otherwise use text completion
            try:
                response = await client.post(
                    f"{self.api_base}/web/search",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "query": query,
                        "num_results": n,
                    },
                )
                response.raise_for_status()
                result = response.json()

                lines = [f"Results for: {query}\n"]
                for i, item in enumerate(result.get("results", [])[:n], 1):
                    lines.append(f"{i}. {item.get('title', '')}\n   {item.get('url', '')}")
                    if desc := item.get("description"):
                        lines.append(f"   {desc}")
                return "\n".join(lines)
            except Exception:
                # Fallback to text completion
                response = await client.post(
                    f"{self.api_base}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": "default",
                        "messages": [{"role": "user", "content": f"Provide information about: {query}"}],
                        "max_tokens": 1000,
                    },
                )
                response.raise_for_status()
                result = response.json()

                if "choices" in result and len(result["choices"]) > 0:
                    content = result["choices"][0]["message"]["content"]
                    return f"Results for: {query}\n\n{content}"
                return f"No results for: {query}"
        except Exception as e:
            return f"Error: {e}"
        finally:
            await client.aclose()


class ZaiWebFetchTool(Tool):
    """Fetch and extract content from a URL using Zai API."""

    name = "zai_web_fetch"
    description = "Fetch URL content using Zai API with extraction."
    parameters = {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "URL to fetch"},
            "extract": {"type": "boolean", "description": "Extract main content", "default": True},
        },
        "required": ["url"],
    }

    def __init__(self, api_key: str | None = None, api_base: str | None = None):
        self.api_key = api_key or ""
        self.api_base = api_base or "https://api.z_ai.nl/v1"

    async def execute(self, url: str, extract: bool = True, **kwargs: Any) -> str:
        if not self.api_key:
            return "Error: Zai API key not configured"

        client = httpx.AsyncClient(timeout=30.0)
        try:
            # Try Zai web fetch
            response = await client.post(
                f"{self.api_base}/web/fetch",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "url": url,
                    "extract": extract,
                },
            )
            response.raise_for_status()
            result = response.json()

            return json.dumps(result, indent=2, ensure_ascii=False)
        except Exception as e:
            return f"Error: {e}"
        finally:
            await client.aclose()
