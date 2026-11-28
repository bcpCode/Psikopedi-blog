# Handoff

For a fresh session continuing this project without the earlier conversation. Read this, then [PROJECT_STATE.md](PROJECT_STATE.md) and [TASKS.md](TASKS.md).

## Where things stand (as of 2026-11-29)

The original repo was a small FastAPI + SQLite blog with a client-rendered comic-style frontend. It now has a goal-based plan ([PLAN.md](../PLAN.md)) and goals H1–H9 done and merged into `main`:

| PR | Branch → base | Goals |
|---|---|---|
| [#3](https://github.com/bcpasaoglu/Psikopedi-blog/pull/3) | `h5/panel → main` | plan, H1 database, H2 team auth, H3 content, H4 media, H5 panel |
| [#4](https://github.com/bcpasaoglu/Psikopedi-blog/pull/4) | `h6/site → h5/panel` | H6 server-rendered site (Lighthouse CI 100/100/100/100) |
| [#5](https://github.com/bcpasaoglu/Psikopedi-blog/pull/5) | `h7/interaction → h6/site` | H7 likes and pre-moderated comments |

| [#6](https://github.com/bcpasaoglu/Psikopedi-blog/pull/6) | `h8/seo → h7/interaction` | H8 SEO |
| [#7](https://github.com/bcpasaoglu/Psikopedi-blog/pull/7) | `h9/security → h8/seo` | H9 security hardening |
| [#16](https://github.com/bcpasaoglu/Psikopedi-blog/pull/16) | `h9/security → main` | H6–H9 into `main` (#4–#7 had been merged into their stacked bases) |
| [#17](https://github.com/bcpasaoglu/Psikopedi-blog/pull/17) | `deps/ci-and-node → main` | Dependabot's GitHub Actions and Node updates (#8–#13) in one commit |

**Lesson from the merge:** stacked PRs merged in order each land on their base branch, not on `main`. Retarget each PR to `main` before merging it, or merge one combined PR. Next goal: H10 (hosting; needs the client's answers, PLAN.md §7), branched from `main`. 415 tests and 10 browser tests pass. The security review is in [security/](security/). The orchestrator setup ([ORCHESTRATION.md](ORCHESTRATION.md)) was tried for the H8 docs and cancelled by the user on 2026-11-29: the main session writes the code itself.

## The user

- Writes in Turkish; answer in Turkish. Wants long, thorough, goal-by-goal work, and gave broad permission. Pushing goal branches and opening stacked PRs was approved for H1–H7; ask once before pushing a new goal branch.
- Tried an orchestrator with sub-agents (ORCHESTRATION.md) and cancelled it on 2026-11-29: the main session does the work itself, unless the user asks for sub-agents again.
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
git log --oneline -3 origin/main   # merge of PR #17 on top of PR #16
.venv/Scripts/python -m pytest -q  # expect 415 passed, 10 deselected
.venv/Scripts/python -m pytest -q -m e2e tests/e2e   # expect 10 passed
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
- Security: no inline `style=`/`<style>` without `nonce="{{ request.state.csp_nonce }}"`, no inline scripts (the CSP refuses them and the browser tests fail on any violation); log with constant format strings (values are redacted and kept on one line by `logs.py`); a goal that adds a component, data flow or user type updates `docs/security/threat-model.md` and the affected rows of `docs/security/asvs.md`.
- Dependencies: edit `requirements*.in`, then recompile the hashed locks (README "Dependencies are locked with hashes").
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. One branch per goal, branched from the previous goal's branch (`git checkout -b h6/site` from `h5/panel`) unless the user has merged by then.

## Open questions for the user

1. Merge PR #3 (H1–H5) into `main`? The user reviews and merges; do not merge it yourself.
2. Client answers to PLAN.md §7 (domain, hosting, team size, analytics, design).
3. Client acceptance of the H9 accepted risks (`docs/security/threat-model.md` "Accepted risks"; e.g. a breach-list password check via Have I Been Pwned, WebAuthn, a secrets manager) and review of the `/gizlilik`, `/yorum-kurallari`, `/guvenlik` drafts; a `SECURITY_CONTACT` address.
