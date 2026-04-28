---
name: wiggumhammer
description: Specialized code development loop that follows a Red-Green-Refactor cycle.
---

# Wiggum

The `wiggum` tool allows you to trigger a specialized subagent loop (Ralph Wiggum) dedicated to code development. Ralph is designed to write code, create corresponding tests, and iterate until all tests pass.

## Actions

### wiggum
Triggers the Ralph Wiggum code development loop for a given task.

```python
# Have Ralph implement a new feature
wiggum(task="Create a Python script that calculates Fibonacci numbers and include unit tests.")

# Specify maximum iterations and a different model
wiggum(
    task="Fix the bug in 'calculator.py' where division by zero isn't handled.",
    max_iterations=15,
    model="gpt-4"
)
```

## How it works

1. **Initialization**: Ralph is initialized in the current workspace with access to filesystem and shell tools.
2. **Task Execution**: Ralph analyzes the task and starts the coding process.
3. **Test-Driven**: Ralph is instructed to always write tests for his code.
4. **Iteration**: Ralph runs the tests. If they fail, he analyzes the output, fixes the code, and tries again.
5. **Completion**: The loop continues until all tests pass or the iteration limit is reached.
6. **Victory**: Ralph reports his final results with a signature catchphrase.

## Configuration

You can enable or disable Wiggum and set its default behavior in `config.yaml`:

```yaml
wiggum:
  enabled: true
  max_iterations: 10
  model: "claude-3-5-sonnet-20240620"
```

## Tips

- Use Wiggum for tasks that require verification, such as implementing algorithms, fixing logic bugs, or creating new modules.
- Ensure `pytest` or your preferred testing framework is available in the environment if Ralph needs it.
- Ralph stays within the current workspace to ensure safety and isolation.
