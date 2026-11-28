# Working with an orchestrator and sub-agents

> **Cancelled on 2026-11-29.** The user tried this setup for the H8 docs and then asked the main session to take over all the work itself. Keep this file for reference; use sub-agents only if the user asks for them again.

From 2026-11-29 the user wants sessions to run like this: the main session (Opus 5.5) is the **orchestrator**. It plans, splits work into tasks, hands each task to a fresh sub-agent, has the result reviewed, commits, and reports to the user in Turkish. It does not write the code itself. Fresh agents per task keep every context window small.

## Agents (`.claude/agents/`)

| Agent | Model | Use for |
|---|---|---|
| `worker-heavy` | Opus 5.5 | New features, migrations, security-sensitive code, tricky bugs, changes across many files |
| `worker-light` | Sonnet 5.5 | Docs, PLAN.md ticks, text and copy, small template/CSS tweaks, tests that copy an existing pattern |
| `reviewer` | Opus 5.5 | Reviews the uncommitted diff against the brief, runs the full checks, reports findings; never edits |

Start each with the Agent tool (`subagent_type` = the name). A finished agent is done: start a **new** agent of the same type for the next task instead of continuing an old one (use SendMessage only for a quick follow-up on the same task, for example "fix finding 2").

## Loop for each goal

1. Orchestrator reads `CLAUDE.md`, `docs/HANDOFF.md`, `docs/TASKS.md` and the goal in `PLAN.md`; creates the goal branch (`git checkout -b hN/name` from the previous goal's branch); writes a short plan (task list).
2. For each task, a brief with: goal, files/area, what done looks like, which tests to add/run, and what not to touch. Pick `worker-heavy` or `worker-light` by difficulty, not by size alone.
3. When the task(s) are done: one `reviewer` for the combined diff. Findings go back to a worker (new one, or SendMessage to the same one for small fixes), then review again if the fix was not trivial.
4. Orchestrator commits (message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`), updates PLAN.md/docs (via `worker-light`), asks the user before pushing a new goal branch, opens the stacked PR, and reads CI once it has run.

## Parallel work: what can collide

- **One checkout, one test database.** Agents share the working tree and `psikopedi_test`; two `pytest` runs at once break each other (every test TRUNCATEs). Run workers that touch the backend one after another, or give parallel workers `isolation: "worktree"` and still let only one of them run pytest at a time. The reviewer is the one that runs the full suite.
- Never give two parallel workers the same files.
- Workers do not commit, push or switch branches; only the orchestrator does.
- Migrations: one worker at a time (revision numbers are sequential: 0007, 0008, …).

## First tasks for the next session

See `docs/TASKS.md` T7 (finish H8: PLAN ticks and docs → `worker-light`; push and PR → orchestrator; CI) and then H9 (`worker-heavy` for the CSP nonces and security review, `reviewer` after).
