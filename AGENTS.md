# AGENTS — How to Work on This Repo

This document is for coding agents. Humans can read it, but it is not the main README.

## 1. Initial Context

Before making any changes, read these files in this order:

1. `README.md` — high-level overview.
2. `docs/ARCHITECTURE.md` — services, data flow, Kafka topics, DBs.
3. `docs/ENGINEERING_GUIDELINES.md` — coding style and principles.
4. `docs/MILESTONES.md` — current milestone goals.
5. `docs/TASK_BOARD.md` — concrete tasks and status.
6. 'poalim-center-smart-building-requirement.md' and 'poalim-center-bms-pdm-gap-analysis.md' - Specifications agreed up on by the product manager and the client

When working on a specific service, also read:

- `services/<service-name>.md`

Examples:

- `anomaly-service` → `services/anomaly_service.md`
- `dashboard-api` → `services/dashboard_api.md`
- `synthetic-generator` → `services/synthetic_generator.md`

## 2. Picking a Task

1. Open `docs/TASK_BOARD.md`.
2. Identify the current active milestone (top of the file).
3. Choose a task with:
   - Checkbox `[ ]` (TODO), and
   - Dependencies that are all `[x]` (DONE) or have no dependencies.
4. Prefer tasks that:
   - Affect a single service.
   - Have clear acceptance criteria.

Do not attempt to complete multiple unrelated tasks in one run.

## 3. Scope and Boundaries

- Only modify:
  - Files listed in the chosen task, and
  - Small supporting files if strictly necessary (e.g. shared config module).
- Do not modify these files unless explicitly instructed by a human:
  - `docs/PRD.md`
  - `docs/ARCHITECTURE.md`
  - `docs/ENGINEERING_GUIDELINES.md`
  - `docs/MILESTONES.md`
  - `docs/DECISIONS.md`

Respect service boundaries defined in `docs/ARCHITECTURE.md`:

- No direct DB access to other services’ private tables.
- Cross-service communication only via Kafka topics or published HTTP APIs.

## 4. Implementation Rules

Follow `docs/ENGINEERING_GUIDELINES.md`:

- **Package Management**: Use `uv` for dependency management.
  - Add packages: `uv add <package>`
  - Add dev packages: `uv add --dev <package>`
  - Sync environment: `uv sync`
- Backend services: Python 3.11+.
- Use type hints, `black` for formatting, `ruff` for linting, `pytest` for tests.
- Use `logging` for logs; avoid `print()` in service code.
- Principles:
  - DRY — do not duplicate business logic.
  - YAGNI — implement only what PRD + current tasks require.
  - KISS — keep solutions simple and readable.
  - Single Responsibility — each module/service has one main reason to change.
  - Dependency Inversion — external integrations (Kafka, DB, Telegram, ThingsBoard) via small adapter modules.

## 5. After Completing a Task

1. Run tests for the affected service (if tests exist).
2. Update `docs/TASK_BOARD.md`:
   - Change the task from `[ ]` to `[x]` if fully implemented and passing tests.
   - If you split the work into subtasks, append them as new tasks under the same section.
3. Keep changes focused and minimal relative to the chosen task.

## 6. What Not To Do

- Do not attempt to implement the entire PoC in one step.
- Do not introduce new external dependencies without a clear need tied to a task.
- Do not refactor unrelated services without a task explicitly authorizing it.
- Do not redesign the architecture or change DB schemas without updating `docs/DECISIONS.md` and receiving human approval.

After completing a task:
- Optionally append a short entry to `AGENT_LOG.md` with date, tasks, and a one-line summary.