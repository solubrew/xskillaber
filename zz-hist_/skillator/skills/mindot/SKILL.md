---
name: mindot
description: Advanced decision making engine using multi-criteria analysis, simulations, and expert methods.
---

# MindOT

MindOT (Mind of Theseus) is a decision engine that helps make complex decisions by evaluating multiple options against multiple criteria.

## Actions

### mindot
The main action to trigger a decision process.

```python
# Evaluate options for a new server location
mindot(
    context={
        "target": "server_location",
        "options": ["London", "New York", "Singapore"],
        "criteria": {
            "latency": {"weight": 0.5, "type": "minimize"},
            "cost": {"weight": 0.3, "type": "minimize"},
            "reliability": {"weight": 0.2, "type": "maximize"}
        },
        "data": {
            "London": {"latency": 20, "cost": 500, "reliability": 0.99},
            "New York": {"latency": 15, "cost": 600, "reliability": 0.98},
            "Singapore": {"latency": 40, "cost": 450, "reliability": 0.995}
        }
    }
)

# Use a specific method
mindot(
    context={...},
    method="SimpleDecisionMethod"
)
```

## How it works

1. **Context**: You provide a dictionary containing the decision parameters (options, criteria, data).
2. **Evaluation**: MindOT runs its internal methods to score and rank the options.
3. **Response**: Returns a JSON list of outcomes with confidence scores, explanations, and reasoning details.

## Task Management Integration

MindOT is integrated into the SenBot task management loop to handle "priority questions." 

If `mindot.auto_move_forward` is enabled in `config.yaml`, SenBot will consult MindOT whenever the agent loop hits a decision point where it would normally stop to ask the user (e.g., "Should I proceed with deleting these files?").

- **Low Importance**: If MindOT evaluates the decision as low importance (below `high_importance_threshold`), SenBot will automatically inject a "move forward" instruction and continue the loop.
- **High Importance**: If the decision is of high importance, SenBot will stop and wait for your manual confirmation.

### Configuration

```yaml
mindot:
  enabled: true
  auto_move_forward: true
  high_importance_threshold: 0.8
```
