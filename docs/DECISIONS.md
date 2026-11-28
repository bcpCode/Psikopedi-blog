# Decisions

Each entry: the decision, why, and what was rejected. K-numbers refer to PLAN.md §2. "User" means the user decided; otherwise it was an engineering decision taken during the work and recorded in PLAN.md.

## Scope (user decisions)

- **D1 — No reader accounts.** Readers like (one per browser, anonymous hash) and comment (nickname, no e-mail, always pre-moderated) without signing in. Only the team signs in, by invitation. Why: the user did not want KVKK obligations that come with storing readers' accounts. Rejected: reader sign-up with e-mail verification (originally planned in H2/H7; now in PLAN.md §9 "Kapsam dışı").
- **D2 — Minimal legal/KVKK work.** One `/gizlilik` page and `/yorum-kurallari`; no cookie banner (no non-essential cookies), no lawyer review, no data inventory. Why: user pushback ("like posting on Instagram"); the site stores almost no reader data. Rejected: full KVKK package from the first plan draft.
- **D3 — No expert review / YMYL machinery, no newsletter.** The author shares what they learned from reading; a short "bilgi amaçlıdır" note is enough. Sources are an optional field. Rejected: `reviewer_id`, "uzman onaylı" badge, crisis-line block, newsletter with double opt-in.

## Architecture

- **K1 — Keep FastAPI + SQLAlchemy 2.** Working, tested base. Rejected: Django rewrite.
- **K2 — Public site server-rendered with Jinja2 (H6).** SEO needs full HTML; pages must work without JavaScript. Rejected: Next.js/Astro (second runtime).
- **D13 — No bundler for the site (H6).** Four CSS files are joined and minified by the app at startup (name carries a content hash), one small JS file gets `?v=<hash>`; both are cached for a year. Rejected: Vite/esbuild for the site (a second build for ~30 KB of CSS and 3 KB of JS). **GSAP dropped**: the few animations are CSS transitions, off under `prefers-reduced-motion`. **DOMPurify dropped**: bodies are sanitized on the server.
- **D14 — Fonts self-hosted, subset to Latin + Turkish** (Inter 400–700, Rubik 500–800, variable WOFF2, 25 + 31 KB). Both are preloaded and use `font-display: optional`: a font that arrives late is not swapped in (the swap reflowed the text, CLS 0.17 in CI on Linux, where the fallback is much wider). Rejected: Google Fonts (third-party request, CSP host).
- **D15 — Turkish URLs**: `/yazi/`, `/kategori/`, `/etiket/`, `/yazar/`, `/ara`, `/arsiv`, `/rastgele`, `/onizleme/`, static pages at `/{slug}`; pagination `?sayfa=N`. Old `article.html?id=` links 301 to `/yazi/`.
- **D16 — CSP keeps `style-src 'unsafe-inline'` for now.** Category colors come from the database and are set as `style="--cat: #…"`; values are checked by a DB constraint (`^#[0-9a-f]{6}$`). Scripts are `'self'` only. Nonces for styles are part of H9.
- **D17 — gzip in the app, except `/api/`.** Pages and assets compress ~6× (home 43 → 6 KB). API responses hold CSRF tokens next to reflected input (BREACH), so they stay uncompressed; the reverse proxy (H10) may take over compression.
- **D18 — Search snippets via `ts_headline` on the original text**, with a query built without `unaccent` (so Turkish letters typed by the reader are marked). Matches are delimited by private-use characters and turned into `<mark>` only after escaping. Words typed without Turkish letters still find posts (the search itself uses `unaccent`) but are not highlighted.
- **Search and preview pages are `noindex`**; an author page exists only for team members with a published post (the rest of the team stays private).
- **Dark mode not built** (optional in PLAN H6); tokens make it a CSS-only change later.
- **D19 — Likes: "one per browser", stored as HMAC(SHA-256(random id)).** The browser keeps the id in localStorage and sends only its hash; the server stores a keyed hash of that. Idempotent set (`liked: true/false`) instead of a toggle, so retries and parallel clicks cannot double-count. The browser remembers which posts it liked, so pages need no per-reader request and stay cacheable.
- **D20 — Turnstile only when needed.** Its script loads when a reader starts writing a comment, the CSP allows `challenges.cloudflare.com` only when `BOT_CHECK=turnstile`, the reader's IP is not sent, and an unreachable Cloudflare means the comment is refused (fail closed). Required in staging/production by settings validation.
- **D21 — Suspicious comments are flagged, not refused** (Turkish word list, same text within 30 days, more than 2 links). Every comment is read before publishing anyway; flags sort the queue. Rejection = deletion (no "rejected" state kept), recorded in the audit log without the text.
- **D22 — Comment bodies are stored as plain text and rendered at display time** (escape, then links with `nofollow ugc noopener`, then `<br>`). A change to rendering applies to old comments too.
- **D23 — Replying to a waiting comment approves it**; reader replies need an approved parent; replies to replies join the same thread (one level).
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
| Vite/esbuild for the public site, GSAP, DOMPurify, Google Fonts (H6) | Not needed with server rendering; see D13–D14 |
| Covers from external https URLs (legacy `cover_image_url`) on the new site | `img-src 'self'`; legacy covers that are site paths still show, others fall back to the illustration |
