---
name: taskaxn
description: Structured task and action management system. Integrates with MindOT for importance evaluation and Glain for context.
---

# Axn

Axn is a structured task management system that allows you to discover, manage, and execute actions defined in YAML files. It supports complex task hierarchies and integrates with SenBot's memory and decision engines.

## Directory Layout

```
axn/
├── tasks/                    # Active tasks
│   ├── MASTER_INDEX.md      # Priority tracking & overview
│   ├── SCHEMA.md            # Task definition schema
│   ├── WORK_STREAMS.md      # Stream organization
│   ├── COMPLETED.md         # Rolling archive of completed tasks
│   ├── *.md                 # Individual task files
│   └── zz-ark_dispositioned/
│       ├── merged/
│       ├── complete/
│       └── cancelled/
└── pipelines/               # Pipeline definitions
```

## Priority Tracking (MASTER_INDEX.md)

### Top 5 Streams
| # | Stream | Tasks | Priority | Status |
|---|--------|-------|----------|--------|
| 1 | TradeBot | 5 | P0 | 🔴 Active |
| 2 | BlackAcres | 8 | P0 | 🔴 Active |
| 3 | SolutionsBrewer | 3 | P1 | 🟡 Pending |
| 4 | System | 10 | 🟡 Pending |
| 5 | Projects | 15 | P1/P2 | 🟡 Pending |

### Priority Levels
- **P0**: Drop everything - critical/blocking
- **P1**: High priority - complete soon
- **P2**: Medium priority - schedule around P0/P1

## Rolling Archive

Track last 3 completed tasks. After 3 items, oldest rolls to `zz-ark_dispositioned/`.

```markdown
### ✅ Recently Completed (Rolling Archive)
| # | Task | Completed | Status |
|---|------|-----------|--------|
| 1 | task_tbot_002_stop_commands | 2026-02-27 | ✅ Done |
| 2 | task_sys_003_monitoring_thresholds | 2026-02-27 | ✅ Done |
| 3 | [pending...] | - | - |
```

Also maintain `COMPLETED.md` for permanent archive.

## Dispositioned Tasks

When a task is merged, completed, or cancelled:
1. Move file to `zz-ark_dispositioned/<status>/`
2. Add to `COMPLETED.md` (if completed)
3. Update `MASTER_INDEX.md`

## Task Creation Rule

**Always create formal AXN tasks** for any requested work beyond an immediate answer:
- New project requests
- Feature development
- Service offerings
- Research tasks
- Any multi-step work

### Task File Template
```markdown
---
id: TASK_ID
status: TODO
priority: P1
created: 2026-02-27
stream: STREAM_NAME
---

# Task Title

## Description
Brief description of the work.

## Deliverables
- [ ] Deliverable 1
- [ ] Deliverable 2

## Dependencies
- Dependency 1
```

## Actions

### discover
Search configured directories for task definitions (YAML files).
```python
axn(action="discover")
axn(action="discover", task_dirs=["/path/to/my/tasks"])
```

### list
List all currently discovered tasks and their status.
```python
axn(action="list")
```

### run
Execute a specific task by its ID. Integrates with Glain for context retrieval and result storage, and MindOT for importance evaluation.
```python
axn(action="run", task_id="OP01")
axn(action="run", task_id="TSK05", params={"key": "value"})
```

### get_status
Check the current status of a specific task.
```python
axn(action="get_status", task_id="JOB02")
```

### set_schedule
Schedule a task for future execution.
```python
axn(action="set_schedule", task_id="ACTV03", schedule={"cron": "0 9 * * *"})
```

## Task Hierarchy
Axn uses a standard hierarchy for structured work:
- **PRJ**: Project - High-level goal.
- **OP**: Operation - A major part of a project.
- **JOB**: Job - A group of related activities.
- **ACTV**: Activity - A set of tasks.
- **TSK**: Task - An individual unit of work.
- **STP**: Step - A single execution step within a task.

## Integration

### Glain
When running a task, AxnTool automatically:
1. Queries Glain for relevant context related to the `task_id`.
2. Stores the task execution result back into Glain for future reference.

### MindOT
If MindOT is enabled, it may be consulted to evaluate the importance or risk of running a specific task automatically.

## Configuration
Enable Axn in `config.yaml`:
```yaml
axn:
  enabled: true
  task_dirs: ["~/my_tasks"]
```
