from __future__ import annotations

"""MindOT decision engine integration with Owl + Metrologic support."""


import json
from typing import TYPE_CHECKING, Any, Optional, List, Dict

from loguru import logger

if TYPE_CHECKING:
    from xskillaber.tools.registry import ToolRegistry
    from senbot.config.schema import MindotConfig

from mindot.models import OwlModel
from mindot.methods import MetrologicModel
from mindot.bayesian import StatisticalAnalyzer
from mindot.advanced import AdvancedDecisionMethod, EnsembleDecisionMethod

MINDOT_OWL_METROLOGIC_AVAILABLE = True


class MindOTIntegration:
    """
    Integration with MindOT decision engine.

    Provides:
    - Importance evaluation for autonomous decisions
    - Tool suitability assessment (e.g., Wiggum RL loop)
    - Owl data-driven evaluation (AUC, LogLoss, accuracy)
    - Metrologic technical analysis (RSI, MACD, trends)
    """

    def __init__(
        self,
        tools: ToolRegistry,
        config: MindotConfig | None = None,
    ):
        self.tools = tools
        self.config = config

        # Initialize Owl/Metrologic models if available
        self._owl_model: Optional[OwlModel] = None
        self._metrologic_model: Optional[MetrologicModel] = None
        self._stats_analyzer: Optional[StatisticalAnalyzer] = None
        self._advanced_method: Optional[AdvancedDecisionMethod] = None
        self._ensemble_method: Optional[EnsembleDecisionMethod] = None

        if MINDOT_OWL_METROLOGIC_AVAILABLE:
            self._initialize_models()

    def _initialize_models(self):
        """Initialize MindOT Owl and Metrologic models."""
        try:
            self._owl_model = OwlModel()
            self._metrologic_model = MetrologicModel()
            self._stats_analyzer = StatisticalAnalyzer()
            self._advanced_method = AdvancedDecisionMethod()
            self._ensemble_method = EnsembleDecisionMethod()
            logger.info("MindOT Owl/Metrologic models initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize MindOT Owl/Metrologic models: {e}")

    @property
    def owl_metrologic_available(self) -> bool:
        """Check if Owl/Metrologic models are available."""
        return MINDOT_OWL_METROLOGIC_AVAILABLE and self._owl_model is not None

    @property
    def enabled(self) -> bool:
        """Check if MindOT integration is enabled."""
        return self.config is not None and self.config.enabled

    async def evaluate_importance(self, content: str) -> dict[str, Any]:
        """
        Use MindOT to evaluate importance of a decision point.

        Returns dict with:
        - move_forward: bool - whether to proceed without asking
        - importance: float - 0.0 to 1.0 importance score
        - outcome: str - "auto_move" or "ask_user"
        """
        if not self.enabled:
            return {}

        mindot_tool = self.tools.get("mindot")
        if not mindot_tool:
            return {}

        # Construct context for importance evaluation
        context = {
            "target": "importance_evaluation",
            "content": content,
            "criteria": [
                {
                    "name": "risk",
                    "weight": 0.5,
                    "description": "Risk of making a wrong choice automatically",
                },
                {
                    "name": "reversibility",
                    "weight": 0.3,
                    "description": "Ease of undoing the action",
                },
                {
                    "name": "cost",
                    "weight": 0.2,
                    "description": "Financial or resource cost of the decision",
                },
            ],
            "options": [
                {"name": "auto_move", "description": "Proceed without asking user"},
                {"name": "ask_user", "description": "Stop and ask for confirmation"},
            ],
        }

        try:
            result_json = await mindot_tool.execute(context=context)
            results = json.loads(result_json)
            if not results:
                return {}

            best_decision = results[0]
            outcome = best_decision.get("outcome")
            confidence = best_decision.get("confidence", 0.0)

            move_forward = False
            importance = 1.0 - confidence if outcome == "auto_move" else confidence

            if outcome == "auto_move" and importance < self.config.high_importance_threshold:
                move_forward = True

            return {
                "move_forward": move_forward,
                "importance": importance,
                "outcome": outcome,
            }
        except Exception as e:
            logger.error("MindOT importance evaluation failed: {}", e)
            return {}

    async def evaluate_wiggum_suitability(self, task: str) -> bool:
        """
        Consult MindOT to see if a task is a good fit for Wiggum's RL loop.

        Criteria:
        - Is this a pure coding or bug fix task?
        - Can this task be easily verified with tests?
        """
        if not self.enabled:
            return False

        mindot_tool = self.tools.get("mindot")
        if not mindot_tool:
            return False

        context = {
            "target": "tool_suitability",
            "tool": "wiggumhammer",
            "task": task,
            "criteria": [
                {
                    "name": "is_coding",
                    "weight": 0.6,
                    "description": "Is this a pure coding or bug fix task?",
                },
                {
                    "name": "testability",
                    "weight": 0.4,
                    "description": "Can this task be easily verified with tests?",
                },
            ],
            "options": [
                {
                    "name": "use_wiggum",
                    "description": "Deploy Ralph Wiggum specialized loop",
                },
                {"name": "standard_loop", "description": "Use standard agent loop"},
            ],
        }

        try:
            result_json = await mindot_tool.execute(context=context)
            results = json.loads(result_json)
            return results and results[0].get("outcome") == "use_wiggum"
        except OSError:
            pass
        return False

    def is_priority_question(self, content: str) -> bool:
        """Check if content contains a priority question pattern."""
        if not content:
            return False

        patterns = ["should i", "do you want me to", "please confirm", "would you like"]
        return any(q in content.lower() for q in patterns)

    # ===== Owl + Metrologic Enhanced Methods =====

    def analyze_task_data(self, task_features: List[float]) -> Dict[str, Any]:
        """
        Analyze task features using Owl model for data-driven evaluation.

        Args:
            task_features: List of numerical features (complexity, time, deps, etc.)

        Returns:
            Dict with AUC, LogLoss, accuracy, confidence scores
        """
        if not self.owl_metrologic_available:
            return {"available": False}

        try:
            # Run Owl evaluation (dummy labels for scoring)
            labels = [1] * len(task_features)
            result = self._owl_model.evaluate(features=task_features, labels=labels)

            return {
                "available": True,
                "score": result.get("score", 0.5),
                "confidence": result.get("confidence", 0.0),
                "auc": result.get("auc", 0.0),
                "logloss": result.get("logloss", 0.0),
                "accuracy": result.get("accuracy", 0.0),
            }
        except Exception as e:
            logger.error("Owl task analysis failed: {}", e)
            return {"available": True, "error": str(e)}

    def analyze_trend_data(self, time_series: List[float]) -> Dict[str, Any]:
        """
        Analyze time-series data using Metrologic for trend detection.

        Args:
            time_series: List of numerical values over time

        Returns:
            Dict with trend direction, strength, signals
        """
        if not self.owl_metrologic_available or not time_series:
            return {"available": False}

        try:
            # Run Metrologic trend analysis
            trend_result = self._metrologic_model.analyze_trend(time_series)

            # Get technical indicators
            indicators = self._metrologic_model.get_indicators(time_series)

            return {
                "available": True,
                "trend": trend_result.get("trend", "neutral"),
                "strength": trend_result.get("strength", 0.0),
                "signals": trend_result.get("signals", []),
                "indicators": {
                    "sma": indicators.get("sma", []),
                    "ema": indicators.get("ema", []),
                    "rsi": indicators.get("rsi", 0.0),
                    "macd": indicators.get("macd", {}),
                    "bollinger": indicators.get("bollinger", {}),
                },
            }
        except Exception as e:
            logger.error("Metrologic trend analysis failed: {}", e)
            return {"available": True, "error": str(e)}

    def analyze_statistics(self, data: List[float]) -> Dict[str, Any]:
        """
        Analyze numerical data using StatisticalAnalyzer.

        Args:
            data: List of numerical values

        Returns:
            Dict with mean, std, CV, percentiles
        """
        if not self.owl_metrologic_available or not data:
            return {"available": False}

        try:
            stats = self._stats_analyzer.analyze(data)
            return {
                "available": True,
                "mean": stats.get("mean", 0),
                "std": stats.get("std", 0),
                "cv": stats.get("cv", 0),
                "min": stats.get("min", 0),
                "max": stats.get("max", 0),
                "percentiles": stats.get("percentiles", {}),
            }
        except Exception as e:
            logger.error("Statistical analysis failed: {}", e)
            return {"available": True, "error": str(e)}

    def evaluate_options_advanced(
        self,
        context: Dict[str, Any],
        options: List[Dict[str, Any]],
        criteria: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Use AdvancedDecisionMethod to evaluate options with Owl/Metrologic.

        Args:
            context: Current decision context
            options: Available options
            criteria: Evaluation criteria with weights

        Returns:
            Dict with ranked options and decision rationale
        """
        if not self.owl_metrologic_available:
            return {"available": False}

        try:
            result = self._advanced_method.decide(context=context, options=options, criteria=criteria)

            return {
                "available": True,
                "best_option": result.get("best_option"),
                "ranked_options": result.get("ranked_options", []),
                "confidence": result.get("confidence", 0.0),
                "rationale": result.get("rationale", ""),
                "analysis": result.get("analysis", {}),
            }
        except Exception as e:
            logger.error("Advanced decision evaluation failed: {}", e)
            return {"available": True, "error": str(e)}

    def ensemble_vote(
        self, methods: List[str], context: Dict[str, Any], options: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Use EnsembleDecisionMethod for multi-method voting.

        Args:
            methods: List of decision methods
            context: Decision context
            options: Options to vote on

        Returns:
            Dict with ensemble vote results
        """
        if not self.owl_metrologic_available:
            return {"available": False}

        try:
            result = self._ensemble_method.vote(methods=methods, context=context, options=options)

            return {
                "available": True,
                "winner": result.get("winner"),
                "votes": result.get("votes", {}),
                "agreement": result.get("agreement", 0.0),
                "method_results": result.get("method_results", {}),
            }
        except Exception as e:
            logger.error("Ensemble voting failed: {}", e)
            return {"available": True, "error": str(e)}


# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
"""
---
<(META)>:
	docid:
	name:
	description: >
	    MindOT SenBot Tool - Enhanced with Owl and Metrologic integration.
	version: 0.0.0.0.0.0
	authority: filesystem
	security: seclvl2
	<(WT)>: -32
"""
# -*- coding: utf-8 -*
# ======================================Standard Library Modules======================================================||
from os.path import abspath, dirname, join
import datetime as dt
import json
from typing import Any, Dict, List, Optional

# ======================================3rd Party Library Modules=====================================================||
from loguru import logger

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor import kahndor
from kahndor.logma import Logma
from skillator.tools.base import Tool

SENBOT_AVAILABLE = True
from mindot.advanced import AdvancedDecisionMethod, EnsembleDecisionMethod
from mindot.mindot import Decision, Engine
from mindot.models import OwlMethod, OwlModel
from mindot.methods import MetrologicMethod, MetrologicModel

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", ".yaml")


class MindOTTool(Tool):
    """
    A SenBot Tool that exposes MindOT decision making capabilities to agents.

    Enhanced with:
    - Owl integration for data-driven evaluation (AUC, LogLoss, PCA)
    - Metrologic integration for technical analysis (RSI, MACD, Bollinger)
    - Advanced decision methods combining Owl + Metrologic
    """

    def __init__(
        self,
        engine: Optional[Engine] = None,
        enable_owl: bool = True,
        enable_metrologic: bool = True,
        enable_advanced: bool = True,
    ):
        # Create engine with enhanced methods
        if engine is None:
            engine = self._create_enhanced_engine(
                enable_owl=enable_owl,
                enable_metrologic=enable_metrologic,
                enable_advanced=enable_advanced,
            )

        self._engine = engine
        self._enable_owl = enable_owl
        self._enable_metrologic = enable_metrologic
        self._enable_advanced = enable_advanced

        super().__init__()

    def _create_enhanced_engine(
        self,
        enable_owl: bool = True,
        enable_metrologic: bool = True,
        enable_advanced: bool = True,
    ) -> Engine:
        """
        Create an engine with Owl, Metrologic, and Advanced methods registered.
        """
        engine = Engine()

        if enable_owl:
            # Add Owl methods for data-driven evaluation
            owl_model = OwlModel()
            owl_method = OwlMethod(name="owl_evaluation", models=[owl_model])
            engine.add_method(owl_method)

            # Add Owl feature analysis method
            owl_feature_method = OwlMethod(name="owl_features", models=[OwlModel()])
            owl_feature_method._is_feature_analysis = True
            engine.add_method(owl_feature_method)
            logger.info("MindOT: Owl methods registered")

        if enable_metrologic:
            # Add Metrologic methods for technical analysis
            metrologic_model = MetrologicModel()
            metrologic_method = MetrologicMethod(name="metrologic_indicators", models=[metrologic_model])
            engine.add_method(metrologic_method)

            # Add Statistical analyzer method
            stats_method = MetrologicMethod(name="statistical_analysis", models=[MetrologicModel()])
            stats_method._is_statistical = True
            engine.add_method(stats_method)
            logger.info("MindOT: Metrologic methods registered")

        if enable_advanced:
            # Add Advanced decision method combining Owl + Metrologic
            advanced_method = AdvancedDecisionMethod()
            engine.add_method(advanced_method)

            # Add Ensemble decision method
            ensemble_method = EnsembleDecisionMethod()
            engine.add_method(ensemble_method)
            logger.info("MindOT: Advanced methods registered")

        return engine

    @property
    def name(self) -> str:
        return "mindot"

    @property
    def description(self) -> str:
        return (
            "Make complex decisions using multi-criteria analysis, data-driven evaluation (Owl), "
            "technical analysis (Metrologic), or advanced ensemble methods. "
            "Context should contain the decision parameters. "
            "Supports targets: importance_evaluation, tool_suitability, task_decomposition, "
            "owl_evaluation, metrologic_indicators, advanced_decision, ensemble_vote"
        )

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "context": {
                    "type": "object",
                    "description": (
                        "Decision context containing: target (str), content/task (str), "
                        "criteria (list of {name, weight, description}), "
                        "options (list of {name, description}), "
                        "data (optional historical data for Owl), "
                        "timeseries (optional time series for Metrologic)"
                    ),
                },
                "method": {
                    "type": "string",
                    "description": (
                        "Specific method to use: owl_evaluation, owl_features, "
                        "metrologic_indicators, statistical_analysis, "
                        "advanced_decision, ensemble_vote, or auto (default)"
                    ),
                },
                "export_format": {"type": "string", "description": "Export format: json, csv, or pdf (optional)"},
            },
            "required": ["context"],
        }

    async def execute(
        self, context: Dict[str, Any], method: Optional[str] = None, export_format: Optional[str] = None, **kwargs: Any
    ) -> str:
        """
        Executes MindOT engine with provided context.

        Args:
            context: Decision context with target, criteria, options, etc.
            method: Optional specific method name
            export_format: Optional export format (json, csv, pdf)

        Returns:
            JSON string with decision results
        """
        try:
            target = context.get("target", "general_decision")

            # Route to appropriate method based on target or specified method
            selected_method = method or self._infer_method(target)

            if selected_method and selected_method != "auto":
                decisions = self._execute_method(selected_method, context)
            else:
                # Auto mode: let engine decide
                decisions = self._engine.decide(context)

            if not decisions:
                return json.dumps({"error": "No decisions were reached."})

            # Format decisions for the agent
            results = []
            for d in decisions:
                result = {
                    "outcome": d.outcome,
                    "confidence": d.confidence,
                    "explanation": d.explanation,
                    "reasoning": d.reasoning,
                    "metadata": d.metadata,
                }

                # Include Owl/Metrologic results if available
                if hasattr(d, "owl_result"):
                    result["owl_result"] = d.owl_result
                if hasattr(d, "metrologic_result"):
                    result["metrologic_result"] = d.metrologic_result
                if hasattr(d, "stats_result"):
                    result["stats_result"] = d.stats_result

                results.append(result)

            # Handle export format
            if export_format:
                return self._format_export(results, export_format)

            return json.dumps(results, indent=2)

        except Exception as e:
            logger.error("MindOT execution error: {}", e)
            return json.dumps({"error": str(e)})

    def _infer_method(self, target: str) -> str:
        """Infer the best method based on the target type."""
        target_lower = target.lower()

        if "importance" in target_lower or "suitability" in target_lower:
            return "owl_evaluation"
        elif "indicator" in target_lower or "trend" in target_lower or "technical" in target_lower:
            return "metrologic_indicators"
        elif "statistics" in target_lower or "statistical" in target_lower:
            return "statistical_analysis"
        elif "decomposition" in target_lower or "breakdown" in target_lower:
            return "advanced_decision"
        elif "ensemble" in target_lower or "vote" in target_lower:
            return "ensemble_vote"
        else:
            return "advanced_decision"  # Default to most capable

    def _execute_method(self, method_name: str, context: Dict[str, Any]) -> List[Decision]:
        """Execute a specific method by name."""
        # Find the method
        selected_methods = [m for m in self._engine.methods if m.name == method_name]

        if not selected_methods:
            # Try to find by checking attributes
            for m in self._engine.methods:
                if hasattr(m, "_is_feature_analysis") and method_name == "owl_features":
                    selected_methods = [m]
                    break
                elif hasattr(m, "_is_statistical") and method_name == "statistical_analysis":
                    selected_methods = [m]
                    break

        if not selected_methods:
            logger.warning(f"Method '{method_name}' not found, using auto")
            return self._engine.decide(context)

        # Temporarily use only this method
        original_methods = self._engine.methods.copy()
        self._engine.methods = selected_methods
        decisions = self._engine.decide(context)
        self._engine.methods = original_methods

        return decisions

    def _format_export(self, results: List[Dict], format: str) -> str:
        """Format results for export."""
        if format == "json":
            return json.dumps(results, indent=2)
        elif format == "csv":
            # Simple CSV conversion
            if not results:
                return ""
            headers = list(results[0].keys())
            lines = [",".join(headers)]
            for r in results:
                lines.append(",".join(str(r.get(h, "")) for h in headers))
            return "\n".join(lines)
        elif format == "pdf":
            # For PDF, return a summary that could be rendered
            summary = ["# MindOT Decision Report", ""]
            for i, r in enumerate(results, 1):
                summary.append(f"## Decision {i}")
                summary.append(f"**Outcome:** {r.get('outcome')}")
                summary.append(f"**Confidence:** {r.get('confidence', 0):.2%}")
                summary.append(f"**Explanation:** {r.get('explanation', 'N/A')}")
                summary.append("")
            return "\n".join(summary)
        else:
            return json.dumps(results, indent=2)

    def get_available_methods(self) -> List[str]:
        """Get list of available method names."""
        return [m.name for m in self._engine.methods]

    def get_capabilities(self) -> Dict[str, Any]:
        """Get tool capabilities."""
        return {
            "name": self.name,
            "description": self.description,
            "methods": self.get_available_methods(),
            "owl_enabled": self._enable_owl,
            "metrologic_enabled": self._enable_metrologic,
            "advanced_enabled": self._enable_advanced,
            "supports": {
                "importance_evaluation": self._enable_owl,
                "tool_suitability": self._enable_owl,
                "technical_analysis": self._enable_metrologic,
                "trend_detection": self._enable_metrologic,
                "statistical_analysis": self._enable_metrologic,
                "advanced_decision": self._enable_advanced,
                "ensemble_voting": self._enable_advanced,
            },
        }


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
