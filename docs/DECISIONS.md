# Decisions

Each entry: the decision, why, and what was rejected. K-numbers refer to PLAN.md §2. "User" means the user decided; otherwise it was an engineering decision taken during the work and recorded in PLAN.md.

## Scope (user decisions)

- **D1 — No reader accounts.** Readers like (one per browser, anonymous hash) and comment (nickname, no e-mail, always pre-moderated) without signing in. Only the team signs in, by invitation. Why: the user did not want KVKK obligations that come with storing readers' accounts. Rejected: reader sign-up with e-mail verification (originally planned in H2/H7; now in PLAN.md §9 "Kapsam dışı").
- **D2 — Minimal legal/KVKK work.** One `/gizlilik` page and `/yorum-kurallari`; no cookie banner (no non-essential cookies), no lawyer review, no data inventory. Why: user pushback ("like posting on Instagram"); the site stores almost no reader data. Rejected: full KVKK package from the first plan draft.
- **D3 — No expert review / YMYL machinery, no newsletter.** The author shares what they learned from reading; a short "bilgi amaçlıdır" note is enough. Sources are an optional field. Rejected: `reviewer_id`, "uzman onaylı" badge, crisis-line block, newsletter with double opt-in.

## Architecture

- **K1 — Keep FastAPI + SQLAlchemy 2.** Working, tested base. Rejected: Django rewrite.
- **K2 — Public site server-rendered with Jinja2 (H6, not done yet).** SEO needs full HTML. Rejected: Next.js/Astro (second runtime).
- **K3 — PostgreSQL 17, Alembic, psycopg 3; SQLite dropped.** Concurrent writes, Turkish FTS, JSONB, roles. SQLite is only read by `import-sqlite`.
- **Two DB roles** (`psikopedi_migrator` owns the schema, `psikopedi_app` DML only); `alembic_version` and `audit_log` writes revoked from non-owners (`backend/grants.py`). The app refuses to start if the schema is not at head; migrations run in a separate `migrate` step.
- **K4 — Server-side sessions instead of JWT.** Revocable (logout, password change, suspension); HttpOnly `__Host-` cookie. JWT, PyJWT and the `ADMIN_*`/`JWT_*` env admin were removed in H2.
- **K5 — Argon2id.** bcrypt was removed: no stored bcrypt hashes existed to migrate.
- **2FA mandatory for everyone**; sessions without 2FA can only set it up. Known gap: whoever first knows the password of an account that has not set up 2FA can enrol (KNOWN_ISSUES K9).
- **CSRF token = HMAC(session token)** plus an Origin/Sec-Fetch-Site check on all unsafe `/api/` requests (also covers login CSRF).
- **K8 — Redis for rate limits, fail closed.** If Redis is down, requests that need limits get 503. Keys are HMACs, no raw e-mails/IPs.
- **Worker: a plain loop with an advisory lock, not `arq`.** One periodic job did not justify a queue library (H3). Rejected: `arq` (planned in K8).
- **K6 — Editor JSON rendered on the server, then nh3.** Text is always escaped; HTML input goes through the same sanitizer; unknown nodes → 422. `python -m backend.cli rerender` rebuilds HTML after sanitizer changes.
- **Images only from this site** (H4). Editor nodes reference `mediaId`; nh3 `attribute_filter` drops other `src`/`srcset`. Why: no third-party tracking, allows `img-src 'self'` later. Rejected: external image URLs (the old `image_url`).
- **Image processing synchronous in the upload request** (~1 s for 4000×3000), bounded by pixel limits. Rejected: worker + "processing" state (plan wording).
- **Local disk storage now; S3 deferred to H10** with the hosting decision. `LocalStorage` interface is small.
- **Posts replace articles** (migration 0003 copies data, ids kept). Public API keeps old field names for the current frontend.
- **Categories in a table**, editable; 5 defaults inserted by migration and by tests.
- **Optimistic locking** with `version`; stale saves → 409, the panel shows a reload banner.
- **Publishing checklist enforced by the API too** (H5), not only the panel button. Permission is checked before the checklist, so authors get 403.
- **Preview links**: HMAC, 7 days, bound to one post id; not individually revocable (rotating `SECRET_KEY` revokes all — and signs everyone out). Public pages may be framed by this site only (`frame-ancestors 'self'`) so the panel can show the preview in an iframe; panel/API never framed.
- **Autosave only for unpublished posts**; live posts are saved by hand because changes reach readers at once.
- **K7 — Admin panel as a separate SPA (React + Tiptap)** under `/panel`, same origin, built in a Docker Node stage. Rejected: headless CMS (second system), SSR admin (editor too interactive).
- **No react-router**: a 76-line router (`panel/src/router.tsx`). Why: avoid an unfamiliar major version (react-router 8) and a dependency for ~15 routes.
- **TypeScript 5.9, not 7.** Stability of tooling.
- **Test isolation by TRUNCATE, not transaction rollback.** Concurrency tests need real commits.
- **Test route discovery via `app.openapi()["paths"]`**: FastAPI 0.165 keeps included routers unflattened in `app.routes`, which made an earlier coverage test pass without checking anything.
- **`render.yaml` removed** (H1): Render free plan wipes the disk and sleeps; hosting is H10.
- **API docs (`/docs`, `/openapi.json`) hidden** in staging/production.

## Rejected or changed during the work (summary)

| Rejected | Reason |
|---|---|
| Reader accounts, newsletter, YMYL review, full KVKK | User scope decisions D1–D3 |
| JWT bearer auth, env-var single admin, bcrypt | Not revocable / no multi-user; no hashes to migrate |
| `arq` job queue | One periodic job; simple loop + advisory lock |
| Async image processing in the worker | Synchronous processing is bounded and simpler |
| External image URLs in posts | Tracking, mixed content, CSP |
| S3 storage now | Depends on hosting decision (H10) |
| Transaction-rollback test isolation | Needs real commits for concurrency tests |
| react-router, TypeScript 7 | Dependency/tooling risk |
| Render free plan | Disk wiped on deploy |
| OG image from SVG illustration + title (H4) | Needs a native SVG renderer (cairo); moved to H8 |
