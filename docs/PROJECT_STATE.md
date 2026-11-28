# Project state

As of 2026-11-29, branch `h9/security` (on `h8/seo`). "Verified" means it was run or observed in this environment; "Unverified" means it was not.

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
| H4 Media | Done locally | Re-encoding, variants, library, covers, avatars, `/media`. Deferred: S3 storage (H10). (OG image for posts without a cover: done in H8.) |
| H5 Admin panel | Done locally | `panel/` SPA, checklist enforced server-side, preview links, 4 Playwright tests. Comment moderation screen waits for H7. |
| H6 SSR public site and blog UI | Done; PR #4 green (Lighthouse 100/100/100/100 on 4 pages) | Open: client design approval, dark mode (optional, not built). |
| H7 Likes and comments | Done; PR #5 green | Open: real Turnstile keys on staging (K18). |
| H8 SEO | Done; PR #6 green, merged into `main` via #16 | Open: Search Console/Bing and analytics (need the domain and the client), rich-results and share-preview checks (need a public URL), Hakkında/İletişim page text (client). |
| H9 Security hardening and privacy | Done; PR #7 green, merged into `main` via #16 | Strict CSP with nonces, CSP reports, body limits, Host allow list, log redaction, cleanup, security notices, hashed locks, ZAP + SBOM in CI, pen-test tests, ASVS L2 checklist (`docs/security/`). Open: ZAP against staging, Observatory/securityheaders/SSL Labs on the real domain (H10), client acceptance of 27 partial ASVS items, client review of the legal page drafts, CI on push. |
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
| `h5/panel` | `c25d806` | H5; the PR branch (PR #3) |
| `h6/site` | `bb2159f` | H6; PR #4 `h6/site → h5/panel`, green |
| `h7/interaction` | `621b934` | H7; PR #5 `h7/interaction → h6/site`, green |
| `h8/seo` | merged | H8; PR #6 |
| `h9/security` | merged | H9; PR #7, then PR #16 into `main` |

- Working tree clean apart from ignored files: `.env` (local settings incl. a local SECRET_KEY — never commit), `psikopedi.db*` (the original SQLite data, kept for `import-sqlite`), `media/` (local uploads), `panel/dist/`, `panel/node_modules/`, caches, `.venv/`.
- 2026-11-29: everything up to H9 is in `main` (PRs #3, #16; Dependabot updates in #17). The user gave full permission for pushes and merges that day.

## Test results (verified locally)

| Check | Result | When |
|---|---|---|
| `pytest -q` | 415 passed, 10 deselected (e2e), ~2:00 | 2026-11-29, on `h9/security` |
| `pytest -m e2e tests/e2e` | 10 passed (5 panel, 4 site incl. axe on desktop + phone, 1 interaction: likes, comments, no cookies); fail on any CSP console error | 2026-11-29 |
| `ruff check`, `ruff format --check`, `mypy` | clean (101 files formatted; mypy: no issues in 68 files) | 2026-11-29 |
| OWASP ZAP baseline 2.17.0 against the local compose stack | no high/medium; 3 low accepted (docs/security/zap.md); `scripts/zap_check.py` passes | 2026-11-29 |
| Hashed locks | `pip install --dry-run -r requirements-dev.txt` ok; recompiling gives identical files; the Docker image builds from the hashed `requirements.txt` | 2026-11-29 |
| `panel` build (`npm run build`) | ok | 2026-11-29 |
| `alembic check` | no differences (migration 0006 included) | 2026-11-29 |
| Lighthouse (mobile, local, antivirus script blocked) | performance 89–90, accessibility 100, best practices 82 (antivirus HTTP requests), SEO 100; LCP 1.5–1.9 s, CLS 0, TBT 0 | after H6; see KNOWN_ISSUES K15 |
| GitHub Actions on PR #3 (H1–H5) | all jobs green | 2026-11-28 |
| GitHub Actions on PRs #6 (H8) and #7 (H9) | all jobs green after fixes (robots.txt for Lighthouse, gitleaks allow list, a CodeQL regex in a test) | 2026-11-29 |
| `pip-audit`, `npm audit`, Trivy, gitleaks | clean | after H5 (CI) |
| Load test 100 concurrent × 2000 | 0 errors; ~44 rps here (K2) | after H4 (now also hits `/` and a post page; not rerun locally) |

Per test file (`pytest --collect-only -q -q`, 2026-11-29): test_articles 20, test_auth 49, test_database 30, test_hardening 22, test_interaction 32, test_media 32, test_panel_api 21, test_pentest 10, test_posts 65, test_seo 21, test_site 31, test_taxonomy 40, test_team 42 (415); e2e 10 (`test_panel.py` 5, `test_site.py` 4, `test_interaction.py` 1).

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
- Staging/production settings (`ENVIRONMENT=staging|production`) are tested only as settings validation, never run as a deployment (the canonical-host redirect and `X-Robots-Tag` are tested with a fake `PUBLIC_BASE_URL`).
- H9 on a deployed site: ZAP against staging, Mozilla Observatory, securityheaders.com and SSL Labs grades, HSTS/`upgrade-insecure-requests` over real TLS, the Host allow list behind the real proxy (K27); security notice e-mails over SMTP (K28); Dependabot with the uv lock files (K26); the CI jobs added in H9 (lock check, ZAP, SBOM) have not run yet.
- H8 on a public URL: Google Rich Results Test, Schema.org validator, Facebook/LinkedIn share debuggers, Search Console (KNOWN_ISSUES K22, K23); the CDN cache header behind a real CDN (K24); Lighthouse in CI (the JSON-LD blocks cause no CSP console error in the local browser tests).
