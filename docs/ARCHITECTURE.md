# Architecture

Verified against the code on branch `h9/security` (H1–H9). Line counts and route lists come from the code itself; where something is an intention rather than a fact, it says so.

## Components

```
Browser ──► FastAPI app (uvicorn, backend.main:create_app --factory)
            ├── /api/...            public read API (JSON)              routers/articles.py
            ├── /api/v1/auth/...    sign-in, 2FA, sessions, resets      routers/auth.py
            ├── /api/v1/team/...    team, invites, audit log            routers/team.py
            ├── /api/v1/admin/...   posts, featured, stats              routers/admin.py
            │                       categories, tags, pages, settings   routers/taxonomy.py
            │                       media library                       routers/media.py
            │                       comment moderation                  routers/moderation.py
            ├── /api/posts/{id}/... readers' likes and comments          routers/interaction.py
            ├── /api/v1/auth/avatar avatar upload                       routers/media.py
            ├── /api/v1/auth/profile own name, bio, website (PATCH)     routers/auth.py
            ├── /sitemap.xml /rss.xml /robots.txt /og/...jpg            routers/feeds.py
            ├── /media/<id>/<file>  processed images from MEDIA_ROOT    routers/media.py
            ├── /panel/...          built admin SPA (panel/dist)         routers/panel.py
            ├── /static/...         CSS bundle, JS, fonts (frontend/static)  templating.py
            └── / and the rest      server-rendered public site (Jinja2)  routers/site.py
                 │
                 ├── PostgreSQL 17  (two roles: migrator owns schema, app does DML only)
                 └── Redis 7        (rate limits, 2FA login tickets; no persistence)
Worker (python -m backend.worker) ── PostgreSQL   publishes scheduled posts every 30 s
```

Compose services (`compose.yaml`): `db`, `redis`, `migrate` (one-shot: `alembic upgrade head` + `cli seed --if-empty`), `web`, `worker`. Volumes: `pgdata`, `media`. Local-only default passwords live in `compose.yaml`; deployed environments must override them (not built yet: H10).

## Public site (H6)

Server-rendered with Jinja2; every page is complete HTML and works without JavaScript. Nothing is loaded from other hosts (fonts, script and images are on this origin).

| URL | Handler (`routers/site.py`) | Template |
|---|---|---|
| `/`, `/?sayfa=N` | `home` (page 1: welcome, categories, featured, 9 latest, sidebar; later pages: 12 each) | `home.html`, `latest.html` |
| `/yazi/{slug}` | `post_page`; numeric id or old slug → 301 to the current slug | `post.html` |
| `/onizleme/{token}` | `preview_page`: any status, `noindex`, `no-store` | `post.html` (`preview=True`), `errors/preview.html` |
| `/kategori/{slug}`, `/etiket/{slug}`, `/yazar/{username}` | listings, 12 per page (`?sayfa=`); authors only with a published post | `category.html`, `tag.html`, `author.html` |
| `/ara?q=` | search; snippets from `ts_headline`, `noindex` | `search.html` |
| `/arsiv`, `/rastgele` | archive by year/month; random published post (302, `no-store`) | `archive.html` |
| `/article.html?id=…`, `/index.html` | old client-side URLs → 301 | — |
| `/{slug}` | static pages from the panel (last route: a catch-all) | `page.html` |

- `templating.py`: the Jinja environment (`make_templates`), `Assets` (hashed URLs: `/static/site.<hash>.css` for the CSS bundle, `?v=<hash>` for other files; `reload` in local/test re-reads files), `CachedStaticFiles` (immutable caching for versioned URLs), `illustration()` (inline SVG from `templates/illustrations/`), Turkish dates (UTC+3).
- CSS: `frontend/static/css/{tokens,base,components,pages}.css`, joined and minified in that order at startup; `url(/static/…)` inside it is rewritten to the hashed URL (the preloaded font must be the same URL). JS: `frontend/static/js/site.js` (progress bar, copy link, YouTube on click, menu closing). Fonts: `frontend/static/fonts/*.woff2`, made with `scripts/build_fonts.py`.
- Templates: `backend/templates/base.html` (head, header, footer), `macros.html` (`post_card`, `cover`, `chip`, `pagination`, `breadcrumb`, `search_form`, `icon`), pages, `errors/`. Post and page bodies are inserted with `|safe` (sanitized by nh3 when saved); everything else is auto-escaped.
- Errors (`main.py`): 404/429 for site paths render `errors/*.html` (the 404 shows search and latest posts, loaded in a thread with its own session); 500 renders a static page without touching the database; `/api/`, `/panel`, `/media/`, `/static/` and docs keep plain/JSON errors. A validation error on any site route (bad slug, `?sayfa=abc`) is a 404.
- `SiteGZipMiddleware` (`headers.py`) compresses everything except `/api/` (BREACH).
- The public JSON API (`routers/articles.py`) still exists with the old field names; nothing in the site uses it any more.

## Search and sharing (H8)

- `backend/seo.py`: Open Graph values and JSON-LD, all URLs absolute from `PUBLIC_BASE_URL`. Pages pass `meta` (dict) and `ld` (a list; `site.py` turns it into `ld_html` with `json_ld()`, which escapes `<`, `>`, `&`) to `base.html`, which writes the OG/Twitter tags, `rel=alternate` RSS links and the JSON-LD `<script type="application/ld+json">` blocks (not executed, so the CSP does not apply to them). Builders: `website` (+ `SearchAction`), `organization`, `blog_posting`, `breadcrumbs`, `person`, `collection`; image helpers `post_image`, `category_image`, `site_image`.
- `backend/routers/feeds.py` (no session; sitemap and RSS send `Cache-Control: public, max-age=300`, `robots.txt` `max-age=3600`): `/sitemap.xml` (published posts that are not `noindex` and have no external `canonical_url`; categories; tags with at least 2 posts; authors with a published post; static pages; `lastmod`), `/rss.xml` and `/kategori/{slug}/rss.xml` (RSS 2.0, 20 latest, same post filter), `/robots.txt` (`Disallow: /` on `ENVIRONMENT=staging`; local and test show the production rules), and the share images `/og/site.jpg`, `/og/yazi/{slug}.jpg`, `/og/kategori/{slug}.jpg` (versioned with `?v=` hash: cached a year; unversioned: an hour). Routes are registered before the `/{slug}` catch-all.
- `backend/og.py`: draws the 1200x630 JPEG with Pillow (title wrapped to at most 4 lines at 76–46 px, category kicker, the category's drawing from `backend/og/*.png`, brand). Fonts and drawings are in `backend/og/` (built by `scripts/build_og_images.py` and `scripts/build_fonts.py`); `render()` is `lru_cache`d, `version()` hashes the inputs for the cache-busting URL. Posts with a cover use the cover's 1200x630 crop (H4) instead.
- `backend/views.py`: `record()` upserts into `post_views`; `most_read()` (published posts, last 30 days) and `totals()`. Used by the home page sidebar ("En çok okunanlar") and `GET /api/v1/admin/stats/reads` (panel dashboard).
- Read-count beacon: `frontend/static/js/site.js` finds `[data-view]` on the post page and, if the tab is still visible after 4 s, sends `POST /api/posts/{id}/view` (`routers/interaction.py::view`). The server decides in Redis (`view-ip`: 600 per IP per hour; `view`: one per IP and post per 30 min) and always answers 204; drafts and unknown ids are ignored silently.
- Headers (`headers.py`): `CanonicalHostMiddleware` (deployed envs: other host or http → 301 for GET/HEAD, 308 otherwise, to `PUBLIC_BASE_URL`; `/api/health` exempt), `SecurityHeadersMiddleware(noindex=True)` on staging sends `X-Robots-Tag: noindex, nofollow`. `routers/site.py::PAGE_CACHE` is the `Cache-Control` of 200 pages of the site (`render()`); previews and `/rastgele` send `no-store`, 301 redirects (including `?sayfa=1` → the page without a number) and errors send none.
- Author profile: `users.bio` (≤ 300) and `users.website` (https only) from migration 0006; edited via `PATCH /api/v1/auth/profile` (`ProfileUpdate`, audited as `user.profile_updated`) from the panel's "Hesabım" screen (`panel/src/pages/Team.tsx`); shown on `author.html` and as `Person` JSON-LD.
- Editor link suggestions: `GET /api/v1/admin/posts/{id}/link-suggestions` → `repository.link_suggestions` (most shared tags, then same category); shown in the editor sidebar.

## Backend modules (`backend/`)

| Module | Responsibility | Key names |
|---|---|---|
| `main.py` | App factory; installs log redaction first; request bodies 1 MB (`max_body_size`); middleware (gzip, Origin check, security headers, canonical host); Redis client; routers, `/static`, CSS bundle route; HTML error pages for the site, every 403 logged, Redis errors → 503 | `create_app`, `make_redis`, `MAX_BODY_BYTES` |
| `config.py` | Pydantic settings, fail-fast validation; deployed envs require https, Secure cookie, SMTP, non-"local" `SECRET_KEY`, HSTS in production | `Settings`, `get_settings`, `normalize_database_url` |
| `database.py` | Engine (pool 20+30, connect timeout 10 s, `statement_timeout` 15 s, idle-in-transaction 60 s), sessions, `get_db`, startup check that schema is at Alembic head | `make_engine`, `ensure_schema_is_current`, `get_db`, `alembic_config` |
| `models.py` | All ORM models (see Data model) | `User`, `UserSession`, `EmailToken`, `RecoveryCode`, `AuditLog`, `Category`, `Tag`, `Post`, `PostSource`, `PostRevision`, `SlugRedirect`, `Page`, `SiteSetting`, `Media` |
| `permissions.py` | The only place roles/permissions are defined | `Role`, `UserStatus`, `Perm`, `ROLE_PERMISSIONS`, `has_permission` |
| `security.py` | Request auth dependencies; CSRF check on unsafe methods | `require_session`, `require_auth`, `require_permission`, `client_ip`, `Auth` |
| `sessions.py` | Server-side sessions (cookie token, DB stores SHA-256) | `start_session`, `find_session`, `revoke_token`, `revoke_all`, `active_sessions` |
| `crypto.py` | Tokens, hashes, CSRF HMAC, preview-link HMAC, Fernet box for TOTP secrets (keys derived from `SECRET_KEY` by HKDF per purpose) | `new_token`, `hash_token`, `csrf_token`, `preview_token`, `read_preview_token`, `SecretBox`, `rate_limit_key` |
| `passwords.py` | Argon2id hashing, policy (12–128 chars, common list, personal info), constant-work verify | `check_policy`, `hash_password`, `verify_password` |
| `totp.py` | TOTP verify with replay protection (`last_counter`), recovery codes | `matching_counter`, `new_recovery_codes` |
| `ratelimit.py` | Sliding window in Redis via Lua scripts; keys are HMACs | `RateLimiter.hit/blocked_for/record/reset` |
| `mail.py` | `console` (printed, not logged, so local links keep their token) / `memory` / `smtp` backends; invite and reset mails (token in URL fragment); security notices after password/2FA changes | `Mailer`, `invite_mail`, `reset_mail`, `security_notice_mail`, `SECURITY_NOTICES` |
| `audit.py` | Append-only audit entries in the same transaction | `record` |
| `grants.py` | SQL that revokes privileges from non-owner roles (used for `alembic_version`, `audit_log`) | `revoke_from_non_owners` |
| `content.py` | Editor JSON → HTML (every text escaped), nh3 sanitizer with an `attribute_filter` that only allows site-path images, TOC, plain text | `render_document`, `render_html`, `sanitize_html`, `ContentError`, `SIZE_HINTS` |
| `publishing.py` | Workflow state machine; scheduled publishing with an advisory lock | `TRANSITIONS`, `apply`, `publish_due`, `can_edit_content` |
| `posts.py` | Saving posts: render, revisions (10-minute merge window per editor), slugs + redirects, tags, sources, cover | `create`, `update`, `change_slug`, `restore_revision`, `PostError` |
| `repository.py` | Queries. **`is_public()` is the single rule for reader visibility** | `is_public`, `published`, `list_public`, `featured`, `public_post`, `related`, `search_snippets`, `adjacent`, `archive`, `random_slug`, `public_author`, `editable_post`, `unique_slug` |
| `likes.py` | One like per browser and post; counter moved only when a row was really added/removed (safe under concurrency); spike detection | `set_like`, `spikes`, `SPIKE_PER_HOUR` |
| `comments.py` | Normalizing, flags (words, duplicate, links), submit, approve, remove, team reply, recount, public threads, rendering (escape + links + `<br>`) | `submit`, `approve`, `remove`, `reply`, `public_threads`, `render`, `comments_open` |
| `botcheck.py` | Turnstile verification (fail closed, no IP sent) or nothing locally; `app.state.bot_check` | `make_bot_check`, `Turnstile`, `NoBotCheck` |
| `templating.py` | Jinja environment, hashed static URLs, CSS bundle, template helpers | `make_templates`, `Assets`, `CachedStaticFiles`, `illustration`, `date_tr`, `minify_css` |
| `checklist.py` | Publishing checklist; errors block publish/schedule in `routers/admin.py` | `run`, `blocking` |
| `images.py` | Upload validation (magic bytes, single decoder, pixel limits) and re-encoding to variants | `process_image`, `process_avatar`, `social_crop`, `ImageRejected` |
| `media.py` | Store uploads (dedupe by sha256), describe images, resolver for the renderer, usage lookup | `store_upload`, `ref`, `resolver`, `usage`, `refresh_social_crop` |
| `storage.py` | Local disk storage under `MEDIA_ROOT`, strict key pattern | `LocalStorage`, `SAFE_PATH` |
| `site_settings.py` | Allowed setting keys and shapes: `identity`, `announcement`, `social`, `menu` | `SETTINGS`, `defaults` |
| `categories.py` | The 5 default categories, inserted by migration 0003 and by the test fixture | `DEFAULT_CATEGORIES`, `insert_default_categories` |
| `seed.py` | 8 sample posts for empty local/staging databases | `SAMPLE_ARTICLES`, `seed_if_empty` |
| `cli.py` | `create-admin`, `revoke-sessions`, `seed`, `add-default-pages`, `import-sqlite`, `rerender` | `main` |
| `default_pages.py` | Turkish drafts of `/gizlilik`, `/yorum-kurallari`, `/guvenlik`; created only when missing | `DEFAULT_PAGES`, `add_missing` |
| `logs.py` | Record factory that redacts every log record (e-mails, last part of IPs, tokens in URLs/cookies/JSON/Authorization, tracebacks) and keeps request values on one line; uvicorn access-log arguments are redacted one by one | `install`, `redact`, `KEEP_ARGS` |
| `cleanup.py` | Deletes sessions and e-mail tokens a week after they stopped working | `purge`, `KEEP_FOR` |
| `sqlite_import.py` | One-off import from the pre-PostgreSQL SQLite file, keeping ids | `import_sqlite` |
| `worker.py` | Loop: `publish_due` every 30 s, `cleanup.purge` once an hour, heartbeat file for the health check | `run_once`, `clean_up`, `main` |
| `headers.py` | CSP with a per-response nonce (`request.state.csp_nonce`), report endpoint, security headers (Permissions-Policy, CORP, HSTS ± preload, `no-store` + `Content-Disposition` on `/api/`); Origin/Sec-Fetch-Site check for unsafe `/api/` requests; gzip except the API; deployed envs: unknown Host → 400, www/bare twin and `REDIRECT_HOSTS` → 301; staging `X-Robots-Tag` | `SecurityHeadersMiddleware`, `OriginCheckMiddleware`, `SiteGZipMiddleware`, `CanonicalHostMiddleware`, `site_csp`, `PERMISSIONS_POLICY` |
| `seo.py` | Open Graph values and JSON-LD builders | `json_ld`, `blog_posting`, `breadcrumbs`, `person`, `collection`, `website`, `organization`, `post_image` |
| `og.py` | Share images (1200x630 JPEG) drawn with Pillow; `DESIGN_VERSION` in every `?v=` hash | `render`, `version`, `site_tagline` |
| `views.py` | Cookie-less read counts per post and day | `record`, `most_read`, `totals`, `WINDOW_DAYS` |
| `routers/feeds.py` | Sitemap, RSS, robots.txt, `/.well-known/security.txt` (when `SECURITY_CONTACT` is set), share image routes | `indexable_posts`, `sitemap`, `site_feed`, `category_feed`, `robots`, `security_txt` |
| `routers/reports.py` | `POST /api/csp-report`: CSP violations (report-uri and report-to formats) logged without query strings, 10 per IP per minute, 16 KB bodies | `csp_report` |

Migrations: `backend/migrations/versions/` 0001 (articles + extensions), 0002 (team accounts), 0003 (content model; copies `articles` → `posts`, data steps in `backend/migrations/content_0003.py`; defines SQL functions `immutable_unaccent` and `search_query`), 0004 (media, covers, avatars), 0005 (likes and comments), 0006 (`users.bio`, `users.website`, table `post_views`). `env.py` re-locks `alembic_version` after every run.

## Data model (PostgreSQL)

- `users` — team only (`author`/`editor`/`admin`; `invited`/`active`/`suspended`), Argon2id hash, encrypted TOTP secret, `avatar_media_id`.
- `sessions`, `email_tokens` (invite/reset), `recovery_codes`, `audit_log` (app role cannot UPDATE/DELETE/TRUNCATE).
- `categories` (color, illustration key, sort order), `tags` (citext name), `post_tags`.
- `posts` — `status`, `content_json` (editor doc) + `content_html` (sanitized) + `content_text` + `toc`, `reading_minutes`, `author_id`, `category_id`, `cover_media_id`, `is_featured`/`featured_rank`, SEO fields, `published_at`, `scheduled_at`, `content_updated_at`, `deleted_at` (trash), `version` (optimistic lock, SQLAlchemy `version_id_col`), generated `search_vector` (weighted Turkish tsvector), trigram index on the title.
- `post_revisions`, `slug_redirects`, `post_sources`, `pages`, `site_settings`.
- `media` — UUID id, `kind` (`image`/`avatar`), `sha256` (unique per kind), dimensions, alt/caption/credit, focal point, `variants` JSONB (keys of stored files).

- `post_likes` — (`post_id`, `visitor`) primary key; `visitor` = HMAC of the browser's SHA-256 (no cookie, no IP).
- `comments` — `post_id`, `parent_id` (one level), `author_name` (nickname), `body` (plain text), `body_hash`, `status` (`pending`/`approved`; rejected ones are deleted), `flags` JSONB, `is_team` + `user_id` for team replies, `approved_at/by`. No e-mail, no IP.
- `posts.like_count`, `posts.comment_count` (approved only), kept in step in the same transaction.

- `post_views` — (`post_id`, `day`) primary key, `count`; nothing about the reader (a schema test pins the column names). `users.bio`, `users.website` (migration 0006).

## Security model (summary)

- Two DB roles from `deploy/postgres/init-db.sh`; the web process never gets `MIGRATION_DATABASE_URL`.
- Sessions: `__Host-psikopedi_session` cookie (HttpOnly, Secure, SameSite=Lax); `psikopedi_session` when `SESSION_COOKIE_SECURE=false` (local http only). Login revokes any planted session. 2FA required for every account; a session without 2FA can only set it up (`mfa_setup_required`).
- CSRF: `X-CSRF-Token` = HMAC of the session token, required on unsafe methods with a session. Plus Origin check for all unsafe `/api/` requests (blocks login CSRF).
- Rate limits in Redis; Redis down → 503 (fail closed). Readers: likes 30/min and 300/h per IP, comments 2/min and 20/day per IP.
- Reader writes (`/api/posts/{id}/like`, `/comments`) have no session: they rely on the Origin check, rate limits, and for comments a honeypot field, a signed form timestamp (≥ 3 s, ≤ 2 days) and the bot check. Comments are always pre-moderated.
- Headers: CSP (site and panel: `script-src 'self'`, `style-src 'self' 'nonce-…'` (one `<style>` in `base.html` with the category colors; no style attributes anywhere; focal points are `fx-*`/`fy-*` classes), `img-src 'self' data:`, `font-src 'self'`, `frame-src 'self' https://www.youtube-nocookie.com`, `report-uri`/`report-to` → `/api/csp-report`, `upgrade-insecure-requests` with HSTS; only `/docs` (local) keeps `'unsafe-inline'`); public pages `frame-ancestors 'self'` + `X-Frame-Options: SAMEORIGIN` (needed by the panel preview iframe); `/panel`, `/api/`, docs: `'none'` + `DENY`. `/media` responses: `default-src 'none'; sandbox`, immutable cache.
- Content: server-side rendering of editor JSON + nh3; images only from this site.
- Request bodies: 1 MB, posts 4 MB, uploads 10 MB + form (FastAPI `max_body_size`, 413).
- Logs: redacted at record creation (`logs.py`); the audit log is the place for who-did-what.
- The security review (ASVS L2 item by item, threat model, key rotation, ZAP) is in `docs/security/`.

## Admin panel (`panel/`)

Vite 8 + React 19 + TypeScript 5.9 + Tiptap 3.35, built into `panel/dist` (git-ignored) and served under `/panel`. No router library: `src/router.tsx` (history API, `setNavigationGuard`).

| File | Role |
|---|---|
| `src/api.ts` | fetch wrapper, CSRF header, `ApiError`, dispatches `session-lost` (never for the session check itself) |
| `src/session.tsx` | Session context; `accept`, `reload`, `signOut` |
| `src/App.tsx` | Gate (sign-in / 2FA setup / shell), nav by role, routes |
| `src/pages/auth.tsx` | Login + second factor, 2FA setup (QR via `qrcode`), invite, forgot/reset password, recovery codes |
| `src/pages/PostEditor.tsx` | Editor page: autosave, conflict banner, checklist, actions, schedule, preview iframe, revisions diff (`diff`), SEO panel, tags, sources, cover |
| `src/editor/Editor.tsx`, `extensions.tsx`, `MediaPicker.tsx` | Tiptap setup and custom nodes (`image` with `mediaId`, `gallery`, `callout`, `pullQuote`, `youtube`); upload helpers; Tiptap runs with `injectCSS: false` and its base styles live in `tiptap-base.css` (the CSP refuses injected `<style>`) |
| `src/ui.tsx` | Shared fields and dialogs; `PasswordInput` (show/hide, strength meter via `passwordStrength`) on every password field |
| `src/pages/Posts.tsx` | Dashboard, post list with filters and bulk actions |
| `src/pages/Media.tsx` | Library grid, focal point, usage, delete |
| `src/pages/Site.tsx` | Featured (dnd-kit), categories, tags, pages, site settings |
| `src/pages/Team.tsx` | Team, audit log, "Hesabım" (name, bio, website, avatar, password, sessions) |
| `src/types.ts` | API shapes; `can.*` mirrors backend permissions (UI only; server enforces) |

The editor's node names/attributes must match `backend/content.py` (`_Renderer.n_*`). Change both together.

## Tests

- `tests/` (pytest, real PostgreSQL + Redis). Per-test isolation: `TRUNCATE` all tables + `insert_default_categories` + Redis `FLUSHDB` (db 15). Session start migrates `base → head`.
- Key fixtures (`tests/conftest.py`): `make_client(seed=True, **settings)`, `make_member(role, totp=, status=)`, `sign_in(client, member)`, `totp_code(secret)` (never reuses a code), `publishable(**fields)`.
- `tests/test_site.py`: the public pages (rendering, visibility for every status, redirects, previews, errors, assets, CSP).
- `tests/e2e/` (fixtures in `conftest.py`): `test_panel.py` and `test_site.py` (no-JavaScript navigation, axe on 8 pages × desktop/phone, no sideways scrolling, reading conveniences). Playwright (sync API, headless Chromium) against uvicorn on a free port; marked `e2e`, excluded by default (`pyproject.toml` addopts `-m 'not e2e'`).
- CI (`.github/workflows/ci.yml`): `lint`, `test` (3.11/3.12/3.13), `panel`, `e2e`, `lighthouse` (mobile, thresholds in `lighthouserc.json`), `load` (now also `/` and a post page), `docker` (compose smoke + Trivy), `secrets` (gitleaks); `codeql.yml`; `dependabot.yml` (pip, npm `/panel`, actions, docker).
