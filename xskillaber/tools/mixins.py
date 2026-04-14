"""Mixin classes for reducing code duplication in tools."""

from typing import Any


class ToolValidationMixin:
    """Mixin providing common validation methods for tools."""

    def _validate_required_fields(
        self, data: dict[str, Any], required: list[str], path: str = ""
    ) -> list[str]:
        """Validate that required fields are present in data."""
        errors = []
        for field in required:
            if field not in data:
                errors.append(f"{path}{field} is required" if path else f"{field} is required")
        return errors

    def _validate_type(
        self, value: Any, expected_type: type | tuple[type, ...], field_name: str
    ) -> list[str]:
        """Validate that a value is of the expected type."""
        if not isinstance(value, expected_type):
            return [f"{field_name} must be {expected_type}, got {type(value).__name__}"]
        return []

    def _validate_range(
        self, value: float, min_val: float | None, max_val: float | None, field_name: str
    ) -> list[str]:
        """Validate that a numeric value is within range."""
        errors = []
        if min_val is not None and value < min_val:
            errors.append(f"{field_name} must be >= {min_val}")
        if max_val is not None and value > max_val:
            errors.append(f"{field_name} must be <= {max_val}")
        return errors


class ToolSchemaMixin:
    """Mixin providing common schema generation methods for tools."""

    def _make_property(self, prop_type: str, description: str, **kwargs: Any) -> dict[str, Any]:
        """Create a JSON schema property definition."""
        prop = {"type": prop_type, "description": description}
        if "enum" in kwargs:
            prop["enum"] = kwargs["enum"]
        if "default" in kwargs:
            prop["default"] = kwargs["default"]
        if "minimum" in kwargs:
            prop["minimum"] = kwargs["minimum"]
        if "maximum" in kwargs:
            prop["maximum"] = kwargs["maximum"]
        if "minLength" in kwargs:
            prop["minLength"] = kwargs["minLength"]
        if "maxLength" in kwargs:
            prop["maxLength"] = kwargs["maxLength"]
        return prop

    def _make_parameter(
        self, name: str, param_type: str, description: str, required: bool = False, **kwargs: Any
    ) -> dict[str, Any]:
        """Create a full parameter definition with metadata."""
        param = self._make_property(param_type, description, **kwargs)
        return param
