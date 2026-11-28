# Handoff

For a fresh session continuing this project without the earlier conversation. Read this, then [PROJECT_STATE.md](PROJECT_STATE.md) and [TASKS.md](TASKS.md).

## Where things stand (as of 2026-11-29)

The original repo was a small FastAPI + SQLite blog with a client-rendered comic-style frontend. It now has a goal-based plan ([PLAN.md](../PLAN.md)) and goals H1–H7 done, each on its own branch, stacked, pushed, each with a green PR:

| PR | Branch → base | Goals |
|---|---|---|
| [#3](https://github.com/bcpasaoglu/Psikopedi-blog/pull/3) | `h5/panel → main` | plan, H1 database, H2 team auth, H3 content, H4 media, H5 panel |
| [#4](https://github.com/bcpasaoglu/Psikopedi-blog/pull/4) | `h6/site → h5/panel` | H6 server-rendered site (Lighthouse CI 100/100/100/100) |
| [#5](https://github.com/bcpasaoglu/Psikopedi-blog/pull/5) | `h7/interaction → h6/site` | H7 likes and pre-moderated comments |

The user merges them in order (#3, #4, #5); do not merge. **H8 (SEO) is done locally on `h8/seo` (on `h7/interaction`): code, PLAN.md ticks and docs; waiting for the push and PR #6 `h8/seo → h7/interaction`** (383 tests and 9 browser tests pass). What is left for H8 is in [TASKS.md](TASKS.md) T7 (push, PR, CI). How to run the next goals with an orchestrator and sub-agents: [ORCHESTRATION.md](ORCHESTRATION.md).

## The user

- Writes in Turkish; answer in Turkish. Wants long, thorough, goal-by-goal work, and gave broad permission. Pushing goal branches and opening stacked PRs was approved for H1–H7; ask once before pushing a new goal branch.
- Wants the next session to work as an orchestrator that hands tasks to sub-agents (see ORCHESTRATION.md).
- Freelance client: liked the UI, wants it more blog-like, security first, easy editing with images, featured posts, likes and comments, a real database, SEO.
- Made scope cuts: no reader accounts, minimal KVKK, no expert review, no newsletter ([DECISIONS.md](DECISIONS.md) D1–D3). Do not reintroduce these without asking.

## Getting a working environment

Prerequisites present on this machine: Git, Docker Desktop, Python 3.13 (`.venv/` already created), Node 24 / npm 11, `gh` authenticated as the repo owner. On a new machine:

```bash
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements-dev.txt
cp .env.example .env          # then set SECRET_KEY (≥ 32 chars); local URLs use 127.0.0.1
docker compose up -d db redis
export PYTHONUTF8=1
.venv/Scripts/alembic upgrade head
.venv/Scripts/python -m backend.cli seed --if-empty
(cd panel && npm ci && npm run build)
.venv/Scripts/python -m playwright install chromium   # for pytest -m e2e
```

Check the state is as documented:

```bash
git branch -vv                     # h5/panel at c25d806, h6/site bb2159f, h7/interaction 621b934 (all on origin); h8/seo has no upstream yet
git log --oneline h7/interaction..h8/seo   # the unpushed H8 commits
.venv/Scripts/python -m pytest -q  # expect 383 passed, 9 deselected
.venv/Scripts/python -m pytest -q -m e2e tests/e2e   # expect 9 passed
.venv/Scripts/alembic check        # "No new upgrade operations detected."
```

Full stack: `docker compose up -d --build --wait web worker`, then `http://localhost:8000` (site) and `http://localhost:8000/panel` (open with `localhost`, not `127.0.0.1`: the Origin check compares with `PUBLIC_BASE_URL`).

## Accounts for manual testing

No credentials are recorded in the repo. Create a local admin:

```bash
docker compose exec web python -m backend.cli create-admin --email you@example.com --name "Ad Soyad"
```

The password must not contain the e-mail name or username (policy). The first sign-in shows a QR code; for automated runs read the secret from the "Tarayamıyorum: kodu elle gir" box and compute codes with `pyotp.TOTP(secret).now()`. Invitation and reset e-mails go to the `web` container log (`docker compose logs web`), because `MAIL_BACKEND=console` locally. In tests, use `make_member()` and `sign_in()` from `tests/conftest.py`.

Earlier e2e runs left test accounts and posts in the local dev database (`psikopedi`); they are throwaway. `docker compose down -v` resets everything (also uploaded images).

## How the pieces connect (pointers)

- Reader visibility: `backend/repository.py::is_public` — every public query uses it, including every page in `routers/site.py`.
- Public pages: `routers/site.py` → `templates/*.html` (macros in `macros.html`); assets via `templating.Assets` (hashed URLs; CSS parts joined and minified). New page? Add a route before the `/{slug}` catch-all, a template extending `base.html`, and a test in `tests/test_site.py` (plus the URL in the axe list in `tests/e2e/test_site.py`).
- Saving a post: `routers/admin.py` → `posts.create/update` → `content.render_document` (with `media.resolver`) → nh3 → revision → audit.
- Publishing: `routers/admin.py::transition` → `checklist.run` (publish/schedule) → `publishing.apply`; scheduled ones via `worker.run_once` → `publishing.publish_due`.
- Auth: `security.require_session/require_auth/require_permission`; sessions in `sessions.py`; roles in `permissions.py` (mirrored in `panel/src/types.ts::can`, UI only).
- Editor blocks: `panel/src/editor/extensions.tsx` ↔ `backend/content.py::_Renderer` (keep in sync).
- Details: [ARCHITECTURE.md](ARCHITECTURE.md).

## Conventions that matter

- New `/api/v1` route? It must be listed in `tests/test_team.py::test_every_api_route_is_covered_by_an_access_test` (or the test fails), and if private it is automatically checked for 401.
- New model change → `alembic revision --autogenerate`, review, `alembic check` in tests.
- Posts used in publish tests need `publishable(**fields)` (checklist).
- Before committing: `ruff check`, `ruff format --check` (no pipe), `mypy`, `pytest`, `npm run build` in `panel/` if the panel changed, gitleaks if unsure (`docker run --rm -v "$(pwd -W):/repo" zricethezav/gitleaks:v8.21.2 detect --source /repo --config /repo/.gitleaks.toml --no-banner --redact`).
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. One branch per goal, branched from the previous goal's branch (`git checkout -b h6/site` from `h5/panel`) unless the user has merged by then.

## Open questions for the user

1. Merge PR #3 (H1–H5) into `main`? The user reviews and merges; do not merge it yourself.
2. Client answers to PLAN.md §7 (domain, hosting, team size, analytics, design).
