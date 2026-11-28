# Psikopedi — notes for Claude

A freelance job: turning a small FastAPI demo blog (Turkish psychology blog) into a production blog. The goal-based roadmap is **[PLAN.md](PLAN.md)** (Turkish, goals H0–H11 with acceptance criteria). H1–H5 are pushed and in PR #3 (`h5/panel → main`, CI green, the user merges); H6 is in PR #4 (`h6/site → h5/panel`), H7 in PR #5 (`h7/interaction → h6/site`), all green; H8 (SEO) is done locally on `h8/seo` and H9 (security) on `h9/security`, both with docs and not pushed (ask, then PR #6 `h8/seo → h7/interaction` and PR #7 `h9/security → h8/seo`; TASKS T7, T8). The security review lives in `docs/security/`. The main session writes the code itself (the orchestrator setup in docs/ORCHESTRATION.md was cancelled by the user on 2026-11-29).

**Start here:** [docs/HANDOFF.md](docs/HANDOFF.md), then [docs/PROJECT_STATE.md](docs/PROJECT_STATE.md) and [docs/TASKS.md](docs/TASKS.md).

| Doc | What it holds |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data model, request flow, important files and functions |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Decisions with reasons, and rejected approaches |
| [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md) | Bugs, environment quirks, unverified behavior |
| [docs/TASKS.md](docs/TASKS.md) | Next steps with acceptance criteria |

## Working with the user

- Talk to the user in **Turkish**. Code, comments, commits and README are in English; PLAN.md is Turkish.
- The user gave broad permission ("her türlü izine sahipsin") and wants long, thorough, goal-by-goal work. Still ask before pushing to GitHub: the user approved the first push and PR #3 on 2026-11-28; ask again for new branches.
- Scope decisions the user made: **no reader accounts** (likes and comments are anonymous; comments are pre-moderated), minimal KVKK/legal work, no expert-review machinery, no newsletter. See DECISIONS.md D1–D3.
- One branch per goal, stacked (`h8/seo` on `h7/interaction` on `h6/site` on `h5/panel` on `h4/media` on …). Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- When a goal closes: tick its boxes in PLAN.md, update README, and update these docs.

## Commands (Windows; Bash tool is Git Bash)

```bash
docker compose up -d db redis          # needed by every test run
export PYTHONUTF8=1
.venv/Scripts/ruff check . && .venv/Scripts/ruff format --check .   # never pipe the format check
.venv/Scripts/mypy
.venv/Scripts/python -m pytest -q      # ~415 tests, ~2 min here
.venv/Scripts/alembic check            # models vs migrations
(cd panel && npm run build)            # type-checks and builds the panel
.venv/Scripts/python -m pytest -q -m e2e tests/e2e   # 10 browser tests (panel, site with axe, likes/comments); fail on CSP violations; needs panel build + playwright chromium
docker compose up -d --build --wait web worker       # full stack at http://localhost:8000
```

## Gotchas (details in KNOWN_ISSUES.md)

- Use `127.0.0.1`, not `localhost`, for Postgres/Redis on this machine (IPv6 first, hangs).
- The Origin check compares against `PUBLIC_BASE_URL` exactly: open the site at the same host you configured (compose uses `http://localhost:8000`).
- Python edit scripts: write with `newline="\n"` (Windows CRLF breaks `.sh` and the Dockerfile). Long inline heredocs can break; put scripts in the scratchpad.
- FastAPI 0.165 does not flatten included routers into `app.routes`; list routes with `app.openapi()["paths"]`.
- Local Lighthouse numbers are distorted by the antivirus on this machine (KNOWN_ISSUES K15); trust the CI `lighthouse` job.
- The CSP allows no inline styles or scripts: a `<style>` needs `nonce="{{ request.state.csp_nonce }}"`, colors/positions go through classes (D27).
- `requirements*.txt` are generated hashed locks: edit `requirements*.in` and recompile with uv (README).
- Never commit `.env`, `psikopedi.db*`, `media/`, `panel/dist/`, `panel/node_modules/`, `zap/`, `sbom.cdx.json`.
