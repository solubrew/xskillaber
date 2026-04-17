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

            if (
                outcome == "auto_move"
                and importance < self.config.high_importance_threshold
            ):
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
            "tool": "wiggum",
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
            result = self._advanced_method.decide(
                context=context, options=options, criteria=criteria
            )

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
            result = self._ensemble_method.vote(
                methods=methods, context=context, options=options
            )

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
