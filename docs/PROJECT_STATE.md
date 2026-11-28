# Project state

As of 2026-11-28, branch `h5/panel`, commit `24aee87`. "Verified" means it was run or observed in this environment; "Unverified" means it was not.

## Requirements (from the user and the client)

Original request (Turkish, paraphrased): make this a real, professional blog. Security, usability, SEO and everything a professional blog needs. The client liked the existing comic-style UI but it should feel more like a blog. Security in the backend matters. The author must be able to check posts easily and lay out text and images as they wish before publishing. Featured posts. Likes and comments. A real, secure database. Work by goals, not by time.

Later scope decisions by the user (DECISIONS.md D1–D3): no reader accounts (likes/comments without login); keep KVKK/legal minimal (one privacy page); no expert-review/YMYL machinery; no newsletter. The author is someone sharing what they learned from reading, "like an Instagram post".

## Goals (PLAN.md)

| Goal | State | Notes |
|---|---|---|
| H0 Decisions and workflow | **Open** | Client questions (PLAN.md §7) unanswered: domain, hosting budget, team size, analytics, design choices, social links. Branch protection, issue templates not set up. Dependabot config exists (H1). |
| H1 Real database | Done locally | PostgreSQL, Alembic, two roles, CLI, backups, CI scanners. |
| H2 Team accounts and auth | Done locally | Invites, Argon2id, mandatory TOTP, server sessions, CSRF + Origin check, Redis rate limits, audit log. |
| H3 Content model and workflow | Done locally | Posts with statuses, worker for scheduling, nh3 pipeline, Turkish FTS, revisions, redirects, featured, trash, categories/tags/pages/settings. Optional "pin in category" not done. |
| H4 Media | Done locally | Re-encoding, variants, library, covers, avatars, `/media`. Deferred: S3 storage (H10), OG image for posts without a cover (H8). |
| H5 Admin panel | Done locally | `panel/` SPA, checklist enforced server-side, preview links, 4 Playwright tests. Comment moderation screen waits for H7. |
| H6 SSR public site and blog UI | Not started | Next goal. |
| H7 Likes and comments | Not started | Anonymous likes, pre-moderated comments. |
| H8 SEO | Not started | |
| H9 Security hardening and privacy | Not started | Some items already done in H1/H2 (scanners, headers). |
| H10 Operations and launch | Not started | No hosting chosen; `render.yaml` was removed in H1. |
| H11 Handover | Not started | |

"Done locally" = all checkboxes in PLAN.md ticked except the last acceptance criterion of each goal: **"GitHub Actions'ta tüm işler yeşil"** is unchecked everywhere, because nothing has been pushed.

## Git

- Remote `origin` = `https://github.com/bcpasaoglu/Psikopedi-blog.git`. `origin/main` = `dd8d645` (the original project).
- Local branches, each stacked on the previous, **none pushed**:

| Branch | Head | Contents |
|---|---|---|
| `docs/transformation-plan` | `696ec37` | PLAN.md (2 commits) |
| `h1/postgres` | `94df377` | H1 |
| `h2/team-auth` | `44ec2e0` | H2 + format fix |
| `h3/content` | `6a2e3f1` | H3 + format fix |
| `h4/media` | `6e96240` | H4 |
| `h5/panel` | `24aee87` + one commit adding these handoff docs | H5 (current) |

- Working tree clean apart from ignored files: `.env` (local settings incl. a local SECRET_KEY — never commit), `psikopedi.db*` (the original SQLite data, kept for `import-sqlite`), `media/` (local uploads), `panel/dist/`, `panel/node_modules/`, caches, `.venv/`.
- The user was asked after H1–H5 whether to push and open a PR; each time they chose to continue with the next goal instead. Pushing is still pending their go-ahead.

## Test results (verified locally)

| Check | Result | When |
|---|---|---|
| `pytest -q` | 296 passed, 4 deselected (e2e), ~130–145 s | after H5, twice in a row |
| `pytest -m e2e tests/e2e` | 4 passed, ~13 s | after H5 |
| `ruff check`, `ruff format --check`, `mypy` (48 files) | clean | after H5 |
| `alembic check` | no differences | after H5 |
| `pip-audit -r requirements.txt` | no known vulnerabilities | after H5 |
| `npm audit --omit=dev` (panel) | 0 vulnerabilities | after H5 |
| `tsc --noEmit` + `vite build` | clean; JS bundle 838 KB (264 KB gzip) | after H5 |
| Trivy on `psikopedi-web:latest` (HIGH/CRITICAL, ignore unfixed) | 0 | after H5 |
| gitleaks on full history with `.gitleaks.toml` | no leaks | after H5 |
| Load test 100 concurrent × 2000 | 0 errors; ~44 rps here (environment limit, see KNOWN_ISSUES K2) | after H4 |
| Migration round trips | 0003 and 0004 `downgrade -1`/`upgrade` on dev data OK; test session runs `base → head` every time | H3, H4 |

Per test file (collected): test_articles 20, test_auth 49, test_database 28, test_media 31, test_panel_api 21, test_posts 65, test_taxonomy 40, test_team 42, e2e 4.

## Verified end to end (on the compose stack or in a browser)

- Compose from an empty volume: db, redis, migrate, web, worker healthy; site and `/panel` served.
- CLI `create-admin`, sign-in with 2FA setup, invite an author (link printed in the `web` log), author drafts and submits, editor schedules, **worker publishes on time**, featured, search, slug change → 301, upload with GPS EXIF (stripped), `<picture>` in the article, delete blocked while in use.
- In the built-in browser: panel sign-in, 2FA setup with QR, dashboard, new post with autosave, checklist live update, preview iframe, publish, every panel route renders without errors, sign-out without request loops.
- The old public frontend still works against the new API (article page, images load, no console errors).

## Unverified

- **GitHub Actions** — never run. Possible first-run failures: Postgres/Redis service networking, `init-db.sh` over TCP in CI (simulated locally once, OK), Playwright `--with-deps` install, `node:22-slim` build stage, artifact passing between `panel` and `e2e` jobs, CodeQL on TypeScript.
- Python 3.11 and 3.12 locally (only 3.13 used; the Docker image uses 3.12 and works).
- SMTP mail delivery (only `console` and `memory` backends exercised).
- Panel interactions not covered by e2e and not clicked through manually: team page actions, settings forms, categories/tags editing, featured drag-and-drop, media page upload and focal-point picker, account page (avatar, password change, sessions), revisions modal restore, bulk actions, mobile layout of the panel.
- Tiptap markdown shortcuts (`## ` → heading) did not fire when text was typed by the built-in browser automation; whether they work for a human typing is untested (Playwright e2e uses the toolbar select instead).
- Staging/production settings (`ENVIRONMENT=staging|production`) are tested only as settings validation, never run as a deployment.
