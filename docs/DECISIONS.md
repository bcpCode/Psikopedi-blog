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
- **D24 — Public pages get a short CDN cache and none of their own in the browser (H8).** `Cache-Control: public, max-age=0, s-maxage=60, stale-while-revalidate=300` (`routers/site.py::PAGE_CACHE`, sent on every 200 page of the site). `max-age=0` only stops the browser from adding a cache of its own on top of the CDN's. Why: today there is no CDN, every request reaches the app, so an approved comment, a corrected post or an unpublished one shows at once, which a browser-side `max-age=60` would hide. Behind a CDN (H10) that no longer holds: everyone, the editor included, gets the CDN's copy for up to 60 s, and up to 360 s (60 + the 300 s stale window) when it is served stale while revalidating; the benefit is that bursts are absorbed. There is no purge: expiry is the invalidation. Previews and `/rastgele` send `no-store`; 301 redirects and error pages send no `Cache-Control`. Rejected: `max-age=60` for browsers (stale own comment), no caching at all (nothing protects the single app process from a traffic spike, K21), purge calls to a CDN API (no CDN chosen yet). See K24 for the open points.
- **D25 — Share images are drawn on the server with Pillow for posts and categories without a photo (H8).** 1200x630 JPEG: title on the category's color, the category's drawing (`backend/og/*.png`), brand. URLs carry a content hash (`?v=`), so they are cached a year and change when the title, category or site name changes; `render()` is `lru_cache`d. Posts with a cover use the cover's social crop (H4). Pillow was already a dependency (image processing), so no new library. Rejected: converting the SVG illustrations at request time (needs cairo, a native dependency; this was why H4 deferred it), one generic image for the whole site (every share looks the same), a design tool run by the team per post (extra work for every post).
- **D26 — Reads are counted without cookies and without storing anything about the reader (H8).** The post page sends `POST /api/posts/{id}/view` once it has been visible for 4 s (`site.js`); the server lets one read per IP and post through every 30 min and at most 600 reads per IP per hour (Redis; the keys are keyed hashes of the IP, and of IP plus post id, never the address itself), then adds 1 to `post_views(post_id, day)` (`views.py`). The database holds only post, day and count (a test pins the columns); only those keyed hashes live in Redis, for the window, and nowhere else. "En çok okunanlar" and the panel dashboard use the last 30 days. Why a beacon: bots that run no scripts and readers who leave at once are not counted. Consequences: counts are approximate (readers behind one IP count once per 30 min; scripted bots that run JavaScript do count). Rejected: counting on page load (bots, bounces, and it would make every cached page a write), a cookie or localStorage id (needs consent talk and D2 wants none), third-party analytics (tracking, CSP hosts), storing IPs or user agents in PostgreSQL (personal data for no benefit).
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
| OG image from SVG illustration + title (H4) | Needs a native SVG renderer (cairo); solved in H8 with Pillow and prepared PNG drawings (D25) |
| Vite/esbuild for the public site, GSAP, DOMPurify, Google Fonts (H6) | Not needed with server rendering; see D13–D14 |
| Covers from external https URLs (legacy `cover_image_url`) on the new site | `img-src 'self'`; legacy covers that are site paths still show, others fall back to the illustration |
