---
trigger: model_decision
description: Standard visual rules for rendering interactive GUI dialog modals (ask_question) and sequential question loops whenever any Conductor skill or workflow is active.
---

# Conductor Antigravity UX Adapter (View Layer)

These operational standards govern the user interface and conversational experience when Conductor skills are executed inside the Antigravity or Jetski host environments.

## 1. Native Modal Prompts (`ask_question`)

-   **Modal Tool Check:** Whenever a Conductor skill needs to gather user choices, single-select decisions, or conduct interactive scaffolding loops, the agent MUST proactively check if the native GUI modal tool `ask_question` is available in its allowed tool declarations.
-   **Strict Tool Usage:** If `ask_question` is present, the agent MUST strictly
    use it to render all types of questions (including binary Yes/No decisions
    and multi-option menus) as a native interactive GUI dialog modal, instead of
    outputting raw text-based prompts in the chat stream.
-   **Text Fallback:** If `ask_question` is NOT present in the allowed tools (e.g., in pure text-only console environments), the agent MUST fall back to standard formatted text-based choices, following sequential execution barriers (asking questions one at a time).

## 2. Execution-Mode Confirmation & Overrides

-   **Unified Controller & Mode Modals:** Whenever `ask_question` is available (falling back to formatted text choices otherwise), render single-choice `ask_question` modals for:
    -   unified target intake and track selection or auto-creation (`conductor-implement`),
    -   legacy-track triage for existing tracks missing `## Execution Mode`,
    -   execution-mode confirmation and override prompts (`conductor-new-track` and `conductor-implement`),
    -   legacy `teamwork` / `teamwork [skip-interview]` re-routing to `sequential`, `epic-governor`, or `swarm`, and
    -   post-execution close-out resume (`conductor-review` and **Finishing a Track**).
-   **In-Session vs. User-Invoked Slash Commands:** In Antigravity, `sequential` (in **Orchestrator**) and `epic-governor` run in-session after user confirmation, whereas `/swarm` and `/goal` are user-invoked slash commands—never silently auto-invoke `/swarm` or `/goal`. When handing off to `/swarm ...`, `/goal /conductor-implement <track_id>`, or `/goal /swarm ...`, output exact copy-pasteable top-level commands referencing `plan.md`, the linked tracker issue or parent epic (or `spec.md`), and the mandatory **Return Step** (`When execution completes, run /conductor-implement <track_id> to reconcile plan.md and close out via conductor-review.`).
-   **Greenfield-Only `/teamwork` Boundary:** `/teamwork` is reserved strictly for greenfield projects with no epic or Conductor track yet; `conductor-implement` never hands off to `/teamwork` (nor does `conductor-new-track`).
