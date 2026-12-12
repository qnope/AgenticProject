# AgenticProject

AgenticProject is a Python library for managing agentic projects: each project has a spec and a dependency-ordered list of tasks, persisted to disk.

## Storage layout

Projects live under `<HOME>/AgenticProjects`, or under the directory given by the `AGENTIC_PROJECTS_PATH` environment variable when it is set.

```
<root>/
  {ProjectName}/
    spec.md          # project specification (Markdown)
    project.json     # project metadata, spec state and tasks (validated against a JSON schema)
    tasks/
      task_{N}.md    # content of task N (Markdown)
```

## project.json

`project.json` must be validated against a JSON schema on every read and write.

| Property     | Type                          | Notes                                                    |
|--------------|-------------------------------|----------------------------------------------------------|
| `name`       | string                        | Project name                                             |
| `spec_state` | `NotCreated` \| `Draft` \| `Approved` | State of `spec.md`                                |
| `tasks`      | array of task                 | Ordered; a task's index is its `N`                       |

Each task has:

| Property     | Type                          | Notes                                                    |
|--------------|-------------------------------|----------------------------------------------------------|
| `name`       | string                        | Task name                                                |
| `state`      | string \| `Done`              | A string state is any non-`Done` state; `Done` is terminal |
| `depends_on` | array of integers             | Indexes of tasks this task depends on (dependency graph) |

### Dependency constraints

The dependency graph must be acyclic: there must be no loop in task dependencies (a task cannot depend on itself, directly or transitively). Creating a task that would introduce a cycle must raise an exception.

### Task availability

A task is **available** when it is not `Done` and every index in its `depends_on` refers to a task whose state is `Done`.

## Public API

Use properties wherever possible so client code stays Pythonic.

| Call | Behavior |
|------|----------|
| `create_or_get_project(name) -> Project` | Create the project, or return the existing one |
| `project.create_specification(content: str)` | Create `spec.md`. If it already exists, throw an exception |
| `project.specification` | Spec content as `str`, or `None` if no spec exists |
| `project.approve_specification()` | Set `spec_state` to `Approved`. Raises `ValueError` if no spec exists |
| `project.create_task(content: str, depends_on: list[int])` | Create the next task, depending on the given indexes |
| `project.tasks` | All tasks |
| `project.available_tasks` | All available tasks (see above) |
| `task.change_state(state: str)` | Set a non-`Done` string state. Raises if the task is `Done` |
| `task.mark_as_done()` | Set the task state to `Done` |

## Persistence rule

Every modification must be written to the persisted files (`project.json`, `spec.md`, or `tasks/task_{N}.md`) immediately. In-memory state must never diverge from disk.
