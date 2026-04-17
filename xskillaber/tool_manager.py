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
from condor import condor
from ogma.logma import Logma

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", ".yaml")

"""Tool registration and management."""

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from xskillaber.tools.axn import AxnTool
from xskillaber.tools.dalphin import DalphinTool
from xskillaber.tools.pycurity import PycurityTool
from xskillaber.tools.cron import CronTool
from xskillaber.tools.experience import ExperienceTool
from xskillaber.tools.filesystem import (
    EditFileTool,
    ListDirTool,
    ReadFileTool,
    WriteFileTool,
)
from xskillaber.tools.glain import GlainTool
from xskillaber.tools.message import MessageTool
from xskillaber.tools.registry import ToolRegistry
from xskillaber.tools.sandstone_health import SandstoneHealthTool
from xskillaber.tools.shell import ExecTool
from xskillaber.tools.spawn import SpawnTool
from xskillaber.tools.spawn_zmq import SpawnSubagentTool
from xskillaber.tools.web import WebFetchTool, WebSearchTool
from xskillaber.tools.wiggum import WiggumTool
from xskillaber.tools.wiggum_clock import WiggumClockTool
from xskillaber.tools.titan import TitanTool
from xskillaber.tools.sasquatch import SasquatchTool
from xskillaber.config.schema import (
    AxnConfig,
    GlainConfig,
    MindotConfig,
    Neo4jConfig,
    WiggumConfig,
)
from xskillaber.cron.service import CronService
from xskillaber.providers.base import LLMProvider

from xskillaber.config.schema import ExecToolConfig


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
            self.registry = ToolRegistry(
                shadow_config=shadow_config, agent_name=agent_name
            )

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
        self._register_spawn_tool(
            subagent_manager, zmq_manager
        )  # Pass zmq_manager for ZMQ-based spawn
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
            self.registry.register(
                cls(workspace=self.workspace, allowed_dir=allowed_dir)
            )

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
        logger.info("Axn task management integrated")

    def _register_wiggum_tools(
        self,
        wiggum_config: "WiggumConfig | None",
        provider: "LLMConfig | None",
    ) -> None:
        """Register Wiggum and WiggumClock tools if configured."""
        if not wiggum_config or not wiggum_config.enabled:
            return

        axn_tool = self.registry.get("axn")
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
        logger.info(
            "Wiggum code development loop integrated with provider, Glain, AXN, and Telegram"
        )

        # Integrate WiggumClock (Task Decomposition)
        mindot_tool = self.registry.get("mindot")
        self.registry.register(
            WiggumClockTool(mindot_tool=mindot_tool, glain_tool=glain_tool)
        )
        logger.info("WiggumClock (wigumclock) task decomposition integrated")

    def _register_mindot_tool(self, mindot_config: "MindotConfig | None") -> None:
        """Register MindOT decision engine tool if configured."""
        from mindot import xskillaber as mindot

        if hasattr(mindot, "MindOTTool"):
            self.registry.register(mindot.MindOTTool())
            logger.info("MindOT decision engine integrated")
        else:
            logger.warning("MindOT module found but MindOTTool is missing")

    def _register_web_tools(self) -> None:
        """Register web search and fetch tools."""
        self.registry.register(WebSearchTool(api_key=self.brave_api_key))
        self.registry.register(WebFetchTool())

    def _register_message_tool(self, send_callback: Any) -> None:
        """Register message sending tool."""
        self.registry.register(MessageTool(send_callback=send_callback))

    def _register_spawn_tool(
        self, subagent_manager: Any, zmq_manager: Any = None
    ) -> None:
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
            logger.info("ZMQ-based SpawnSubagentTool registered (non-blocking)")
        else:
            # Fallback to old spawn tool
            self.registry.register(SpawnTool(manager=subagent_manager))
            logger.info("Fallback: old SpawnTool registered (local asyncio)")

    def _register_subagent_bus_tools(self, zmq_manager: Any) -> None:
        """Register SubagentBus management tools."""
        if not zmq_manager:
            return

        from xskillaber.tools.subagent_bus import (
            SubagentStatusTool,
            ListSubagentsTool,
            KillSubagentTool,
            SubagentCompletionTool,
        )
        from xskillaber.tools.subagent_bus_extended import SubagentBusStatusReportTool

        self.registry.register(SubagentStatusTool(zmq_manager=zmq_manager))
        self.registry.register(ListSubagentsTool(zmq_manager=zmq_manager))
        self.registry.register(KillSubagentTool(zmq_manager=zmq_manager))
        self.registry.register(SubagentCompletionTool(zmq_manager=zmq_manager))

        # Register extended status report tool (Task #71)
        # This requires an AgentLoop reference which we might not have yet
        # It's better to register it and set the context later or pass it if available
        status_report_tool = SubagentBusStatusReportTool()
        self.registry.register(status_report_tool)

        logger.info(
            "SubagentBus management tools registered including ogma protocols status reporting"
        )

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
        logger.info("Pycurity security tool registered")

    def _register_dalphin_tool(self) -> None:
        """Register Dalphin DevOps & environment-awareness tool."""
        self.registry.register(DalphinTool(workspace=self.workspace))
        logger.info("Dalphin DevOps tool registered")

    def _register_process_status_tool(self, process_manager: Any) -> None:
        """Register process status tool for long-running processes."""
        if not process_manager:
            return

        from xskillaber.tools.process_status import ProcessStatusTool

        self.registry.register(ProcessStatusTool(process_manager=process_manager))
        logger.info("ProcessStatusTool registered")

    def _register_sandstone_tool(self, sandstone_manager: Any) -> None:
        """Register Sandstone health check tool (Task P2-1)."""
        if not sandstone_manager:
            return

        self.registry.register(SandstoneHealthTool(sandstone_manager=sandstone_manager))
        logger.info("SandstoneHealthTool registered")

    def _register_titan_tool(self) -> None:
        """Register Titan container management tool."""
        self.registry.register(TitanTool())
        logger.info("Titan container management tool registered")

    def _register_sasquatch_tool(self) -> None:
        """Register Sasquatch package distribution tool."""
        self.registry.register(SasquatchTool(workspace=self.workspace))
        logger.info("Sasquatch package distribution tool registered")

    async def execute(self, name: str, params: dict[str, Any]) -> str:
        """Delegate tool execution to the registry."""
        return await self.registry.execute(name, params)

    def set_tool_context(
        self, channel: str, chat_id: str, message_id: str | None = None
    ) -> None:
        """Update context for all tools that need routing info."""
        if message_tool := self.registry.get("message"):
            if isinstance(message_tool, MessageTool):
                message_tool.set_context(channel, chat_id, message_id)

        # Support both old SpawnTool and new ZMQ-based SpawnSubagentTool
        if spawn_tool := self.registry.get("spawn"):
            if isinstance(spawn_tool, SpawnTool):
                spawn_tool.set_context(channel, chat_id)
            # Import ZMQ spawn tool type check
            from xskillaber.tools.spawn_zmq import SpawnSubagentTool

            if isinstance(spawn_tool, SpawnSubagentTool):
                spawn_tool.set_context(channel, chat_id)

        if cron_tool := self.registry.get("cron"):
            if isinstance(cron_tool, CronTool):
                cron_tool.set_context(channel, chat_id)

        # Update SubagentBusStatusReportTool with agent loop reference
        if status_report_tool := self.registry.get("subagent_bus_status_report"):
            from xskillaber.tools.subagent_bus_extended import (
                SubagentBusStatusReportTool,
            )

            if isinstance(status_report_tool, SubagentBusStatusReportTool):
                # Try to find agent loop in parent caller or rely on lazy set if available
                pass


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
