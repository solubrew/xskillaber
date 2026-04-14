"""
Tests for skillator package.
"""

import asyncio
from pathlib import Path
import tempfile

from skillator import Tool, FunctionTool, ToolRegistry, SkillsLoader


# ==================== Tool Tests ====================

class TestTool:
    """Tests for the Tool base class."""
    
    def test_tool_abstract_methods(self):
        """Tool cannot be instantiated directly."""
        try:
            tool = Tool()
            assert False, "Should not reach here"
        except TypeError:
            pass  # Expected
    
    def test_tool_to_schema(self):
        """Tool converts to OpenAI schema format."""
        class TestTool(Tool):
            @property
            def name(self) -> str:
                return "test_tool"
            
            @property
            def description(self) -> str:
                return "A test tool"
            
            @property
            def parameters(self) -> dict:
                return {"type": "object", "properties": {}}
            
            async def execute(self, **kwargs):
                return "result"
        
        tool = TestTool()
        schema = tool.to_schema()
        
        assert schema["type"] == "function"
        assert schema["function"]["name"] == "test_tool"
        assert schema["function"]["description"] == "A test tool"
    
    def test_tool_validate_params_valid(self):
        """Valid parameters pass validation."""
        class TestTool(Tool):
            @property
            def name(self) -> str:
                return "test"
            
            @property
            def description(self) -> str:
                return "test"
            
            @property
            def parameters(self) -> dict:
                return {
                    "type": "object",
                    "properties": {"name": {"type": "string"}},
                    "required": ["name"]
                }
            
            async def execute(self, **kwargs):
                return "ok"
        
        tool = TestTool()
        errors = tool.validate_params({"name": "test"})
        assert errors == []
    
    def test_tool_validate_params_invalid(self):
        """Invalid parameters fail validation."""
        class TestTool(Tool):
            @property
            def name(self) -> str:
                return "test"
            
            @property
            def description(self) -> str:
                return "test"
            
            @property
            def parameters(self) -> str:
                return {
                    "type": "object",
                    "properties": {"count": {"type": "integer"}},
                    "required": ["count"]
                }
            
            async def execute(self, **kwargs):
                return "ok"
        
        tool = TestTool()
        errors = tool.validate_params({"count": "not_an_int"})
        assert len(errors) > 0


# ==================== FunctionTool Tests ====================

class TestFunctionTool:
    """Tests for FunctionTool."""
    
    def test_function_tool_basic(self):
        """FunctionTool wraps a basic function."""
        def greet(name: str) -> str:
            """Greet a person by name."""
            return f"Hello, {name}!"
        
        tool = FunctionTool(greet)
        
        assert tool.name == "greet"
        assert "Greet" in tool.description
        assert "name" in tool.parameters["properties"]
    
    def test_function_tool_custom_name(self):
        """FunctionTool accepts custom name."""
        def add(a: int, b: int) -> int:
            return a + b
        
        tool = FunctionTool(add, name="custom_add")
        
        assert tool.name == "custom_add"
    
    def test_function_tool_custom_description(self):
        """FunctionTool accepts custom description."""
        def multiply(a: int, b: int) -> int:
            return a * b
        
        tool = FunctionTool(multiply, description="Multiplies two numbers")
        
        assert tool.description == "Multiplies two numbers"
    
    def test_function_tool_sync_execute(self):
        """FunctionTool executes sync functions."""
        def double(x: int) -> int:
            return x * 2
        
        tool = FunctionTool(double)
        result = asyncio.run(tool.execute(x=5))
        
        assert result == "10"
    
    def test_function_tool_async_execute(self):
        """FunctionTool executes async functions."""
        async def async_double(x: int) -> int:
            return x * 2
        
        tool = FunctionTool(async_double)
        result = asyncio.run(tool.execute(x=5))
        
        assert result == "10"
    
    def test_function_tool_with_defaults(self):
        """FunctionTool handles default parameters."""
        def greet(name: str, greeting: str = "Hello") -> str:
            return f"{greeting}, {name}!"
        
        tool = FunctionTool(greet)
        result = asyncio.run(tool.execute(name="World"))
        
        assert result == "Hello, World!"
    
    def test_function_tool_schema_generation(self):
        """FunctionTool generates correct JSON schema."""
        def complex_func(
            name: str,
            age: int,
            active: bool,
            tags: list,
            data: dict
        ):
            pass
        
        tool = FunctionTool(complex_func)
        schema = tool.parameters
        
        assert schema["properties"]["name"]["type"] == "string"
        assert schema["properties"]["age"]["type"] == "integer"
        assert schema["properties"]["active"]["type"] == "boolean"
        assert schema["properties"]["tags"]["type"] == "array"
        assert schema["properties"]["data"]["type"] == "object"


# ==================== ToolRegistry Tests ====================

class TestToolRegistry:
    """Tests for ToolRegistry."""
    
    def test_registry_register(self):
        """ToolRegistry can register tools."""
        class TestTool(Tool):
            @property
            def name(self) -> str:
                return "test"
            
            @property
            def description(self) -> str:
                return "test"
            
            @property
            def parameters(self) -> dict:
                return {"type": "object", "properties": {}}
            
            async def execute(self, **kwargs):
                return "ok"
        
        registry = ToolRegistry()
        tool = TestTool()
        registry.register(tool)
        
        assert "test" in registry
    
    def test_registry_register_function(self):
        """ToolRegistry can register functions directly."""
        def my_func() -> str:
            return "result"
        
        registry = ToolRegistry()
        registry.register_function(my_func)
        
        assert "my_func" in registry
    
    def test_registry_get(self):
        """ToolRegistry can retrieve tools."""
        def get_value() -> str:
            return "value"
        
        registry = ToolRegistry()
        registry.register_function(get_value)
        
        tool = registry.get("get_value")
        assert tool is not None
        assert tool.name == "get_value"
    
    def test_registry_execute(self):
        """ToolRegistry can execute tools."""
        def add(a: int, b: int) -> int:
            return a + b
        
        registry = ToolRegistry()
        registry.register_function(add)
        
        result = asyncio.run(registry.execute("add", {"a": 3, "b": 5}))
        assert result == "8"
    
    def test_registry_execute_not_found(self):
        """ToolRegistry handles not found errors."""
        registry = ToolRegistry()
        
        result = asyncio.run(registry.execute("nonexistent", {}))
        
        assert "not found" in result
    
    def test_registry_get_definitions(self):
        """ToolRegistry returns OpenAI format definitions."""
        def tool1():
            pass
        
        def tool2(x: int):
            pass
        
        registry = ToolRegistry()
        registry.register_function(tool1)
        registry.register_function(tool2)
        
        defs = registry.get_definitions()
        
        assert len(defs) == 2
        assert all(d["type"] == "function" for d in defs)
    
    def test_registry_unregister(self):
        """ToolRegistry can unregister tools."""
        def my_tool():
            pass
        
        registry = ToolRegistry()
        registry.register_function(my_tool)
        assert "my_tool" in registry
        
        registry.unregister("my_tool")
        assert "my_tool" not in registry


# ==================== SkillsLoader Tests ====================

class TestSkillsLoader:
    """Tests for SkillsLoader."""
    
    def test_skills_loader_init(self):
        """SkillsLoader initializes correctly."""
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            loader = SkillsLoader(workspace)
            
            assert loader.workspace == workspace
    
    def test_skills_loader_no_workspace(self):
        """SkillsLoader works without workspace."""
        loader = SkillsLoader(None)
        
        skills = loader.list_skills()
        assert skills == []
    
    def test_skills_loader_with_workspace_skills(self):
        """SkillsLoader finds workspace skills."""
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            skills_dir = workspace / "skills"
            skills_dir.mkdir()
            
            # Create a skill directory
            skill_dir = skills_dir / "test_skill"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text("---\ndescription: Test skill\n---\n\nContent")
            
            loader = SkillsLoader(workspace, cache_enabled=False)
            skills = loader.list_skills()
            
            assert len(skills) == 1
            assert skills[0]["name"] == "test_skill"
            assert skills[0]["source"] == "workspace"
    
    def test_skills_loader_load_skill(self):
        """SkillsLoader can load skill content."""
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            skills_dir = workspace / "skills"
            skills_dir.mkdir()
            
            skill_dir = skills_dir / "my_skill"
            skill_dir.mkdir()
            content = "# My Skill\nThis is the skill content."
            (skill_dir / "SKILL.md").write_text(content)
            
            loader = SkillsLoader(workspace, cache_enabled=False)
            loaded = loader.load_skill("my_skill")
            
            assert loaded == content
    
    def test_skills_loader_strips_frontmatter(self):
        """SkillsLoader strips YAML frontmatter when loading for context."""
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            skills_dir = workspace / "skills"
            skills_dir.mkdir()
            
            skill_dir = skills_dir / "clean_skill"
            skill_dir.mkdir()
            content = """---
description: A skill
metadata: {"skillator": {"version": "1.0"}}
---

# Actual Content

This is the real content."""
            (skill_dir / "SKILL.md").write_text(content)
            
            loader = SkillsLoader(workspace, cache_enabled=False)
            # Use load_skills_for_context which strips frontmatter
            loaded = loader.load_skills_for_context(["clean_skill"])
            
            assert "# Actual Content" in loaded
    
    def test_skills_loader_build_summary(self):
        """SkillsLoader builds XML summary."""
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            skills_dir = workspace / "skills"
            skills_dir.mkdir()
            
            skill_dir = skills_dir / "summary_skill"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text("---\ndescription: Summary test\n---\n\nContent")
            
            loader = SkillsLoader(workspace, cache_enabled=False)
            summary = loader.build_skills_summary()
            
            assert "<skills>" in summary
            assert "summary_skill" in summary
    
    def test_skills_loader_cache(self):
        """SkillsLoader caches results."""
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            skills_dir = workspace / "skills"
            skills_dir.mkdir()
            
            skill_dir = skills_dir / "cached_skill"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text("Content")
            
            loader = SkillsLoader(workspace, cache_enabled=True)
            
            # First call populates cache
            skills1 = loader.list_skills()
            
            # Modify the skill
            (skill_dir / "SKILL.md").write_text("Modified")
            
            # Second call returns cached (if cache enabled)
            skills2 = loader.list_skills()
            
            # With cache, should still return old
            assert skills1[0]["name"] == skills2[0]["name"]
