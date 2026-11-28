# Project state

As of 2026-11-28, branch `h6/site` (on `h5/panel`). "Verified" means it was run or observed in this environment; "Unverified" means it was not.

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
| H6 SSR public site and blog UI | Done; PR #4 green (Lighthouse 100/100/100/100 on 4 pages) | Open: client design approval, dark mode (optional, not built). |
| H7 Likes and comments | Done; PR #5 green | Open: real Turnstile keys on staging (K18). |
| H8 SEO | Code done on `h8/seo` (not pushed) | Docs, PLAN ticks, push + CI left (TASKS T7). Search Console, analytics need the domain. |
| H9 Security hardening and privacy | Not started | Some items already done in H1/H2 (scanners, headers). |
| H10 Operations and launch | Not started | No hosting chosen; `render.yaml` was removed in H1. |
| H11 Handover | Not started | |

H1–H5: every checkbox in PLAN.md ticked, including "GitHub Actions'ta tüm işler yeşil" (PR #3).

## Git

- Remote `origin` = `https://github.com/bcpasaoglu/Psikopedi-blog.git`. `origin/main` = `dd8d645` (the original project).
- Branches, each stacked on the previous, all pushed to `origin` (2026-11-28). [PR #3](https://github.com/bcpasaoglu/Psikopedi-blog/pull/3) `h5/panel → main` carries H1–H5; every CI job is green:

| Branch | Head | Contents |
|---|---|---|
| `docs/transformation-plan` | `696ec37` | PLAN.md (2 commits) |
| `h1/postgres` | `94df377` | H1 |
| `h2/team-auth` | `44ec2e0` | H2 + format fix |
| `h3/content` | `6a2e3f1` | H3 + format fix |
| `h4/media` | `6e96240` | H4 |
| `h5/panel` | `24aee87` + handoff docs + the K1/K3 fix + CI notes | H5; the PR branch |
| `h6/site` | one H6 commit on `h5/panel` | H6 (current) |

- Working tree clean apart from ignored files: `.env` (local settings incl. a local SECRET_KEY — never commit), `psikopedi.db*` (the original SQLite data, kept for `import-sqlite`), `media/` (local uploads), `panel/dist/`, `panel/node_modules/`, caches, `.venv/`.
- The user approved pushing and one PR on 2026-11-28. Merging PR #3 is theirs to do.

## Test results (verified locally)

| Check | Result | When |
|---|---|---|
| `pytest -q` | 327 passed, 8 deselected (e2e), ~90 s | after H6 |
| `pytest -m e2e tests/e2e` | 8 passed, ~20 s (4 panel, 4 site incl. axe on desktop + phone) | after H6; the panel image test repeated 4× after the K17 fix |
| `ruff check`, `ruff format --check`, `mypy` | clean | after H6 |
| `alembic check` | no differences (H6 has no migration) | after H6 |
| Lighthouse (mobile, local, antivirus script blocked) | performance 89–90, accessibility 100, best practices 82 (antivirus HTTP requests), SEO 100; LCP 1.5–1.9 s, CLS 0, TBT 0 | after H6; see KNOWN_ISSUES K15 |
| GitHub Actions on PR #3 (H1–H5) | all jobs green | 2026-11-28 |
| `pip-audit`, `npm audit`, Trivy, gitleaks | clean | after H5 (CI) |
| Load test 100 concurrent × 2000 | 0 errors; ~44 rps here (K2) | after H4 (now also hits `/` and a post page; not rerun locally) |

Per test file (collected): test_articles 20, test_auth 49, test_database 28, test_media 32, test_panel_api 21, test_posts 65, test_site 30, test_taxonomy 40, test_team 42, e2e 8.

## Verified end to end (on the compose stack or in a browser)

- Compose from an empty volume: db, redis, migrate, web, worker healthy; site and `/panel` served.
- CLI `create-admin`, sign-in with 2FA setup, invite an author (link printed in the `web` log), author drafts and submits, editor schedules, **worker publishes on time**, featured, search, slug change → 301, upload with GPS EXIF (stripped), `<picture>` in the article, delete blocked while in use.
- In the built-in browser: panel sign-in, 2FA setup with QR, dashboard, new post with autosave, checklist live update, preview iframe, publish, every panel route renders without errors, sign-out without request loops.
- The new public site in the built-in browser (desktop 1280 px and phone 375 px): home, post with cover, category, search, archive, menu on the phone; images from the media library load; no console errors.

## Unverified

- Python 3.11 and 3.12 locally (only 3.13 used; the Docker image uses 3.12 and works).
- SMTP mail delivery (only `console` and `memory` backends exercised).
- The new site on a real phone, on a staging host, behind a reverse proxy; Lighthouse in CI (first run pending).
- Panel interactions not covered by e2e and not clicked through manually: team page actions, settings forms, categories/tags editing, featured drag-and-drop, media page upload and focal-point picker, account page (avatar, password change, sessions), revisions modal restore, bulk actions, mobile layout of the panel.
- Tiptap markdown shortcuts (`## ` → heading) did not fire when text was typed by the built-in browser automation; whether they work for a human typing is untested (Playwright e2e uses the toolbar select instead).
- Staging/production settings (`ENVIRONMENT=staging|production`) are tested only as settings validation, never run as a deployment.
