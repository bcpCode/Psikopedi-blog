# Psikopedi

A Turkish psychology blog with a FastAPI backend and a hand-drawn, comic-style design. Readers get fast, server-rendered pages that work without JavaScript; a small team writes in an admin panel protected by sessions and two-factor sign-in.

[![CI](https://github.com/bcpasaoglu/Psikopedi-blog/actions/workflows/ci.yml/badge.svg)](https://github.com/bcpasaoglu/Psikopedi-blog/actions/workflows/ci.yml)
![Tests](https://img.shields.io/badge/tests-415%20passing-brightgreen)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-SQLAlchemy%202-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![Status](https://img.shields.io/badge/status-in%20development-orange)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)


> **Status:** being turned into a production blog. The goal-based roadmap is in [PLAN.md](PLAN.md) (Turkish). Done so far: H1, a real PostgreSQL database with migrations; H2, team accounts with two-factor login; H3, drafts, review, scheduling and the content pipeline; H4, image uploads and the media library; H5, the admin panel.

## Why I built this

I took Psikopedi on as volunteer freelance work, mostly to get real experience. The goal was to build a blog from scratch and then improve its security and usability one step at a time. The git history follows that path: first a site that works, then an admin API that fails closed, then a real database, tests and CI, then login rate limiting, security headers and a load test, and finally a redesign that is pleasant to read on a phone.

## What it does

- Serves every public page as complete HTML from the server (Jinja2): home with featured posts, article, category, tag, author, search, archive and static pages, with readable Turkish URLs (`/yazi/…`, `/kategori/…`) and 301s from the old ones. Nothing is loaded from other sites: fonts, the one small script and all images come from the blog itself
- Lists articles newest first, with Turkish full-text search and highlighted matches in the results ("kaygılar" finds "Kaygı", typos in titles are forgiven), pagination and filters by category, tag and author
- Shows categories with live article counts; categories, tags, static pages and site settings are edited by the team
- Renders each article with author, dates, reading time, a table of contents (a sticky side column on wide screens, folding on phones), a reading progress bar, sources, tags, share links without tracking scripts, previous/next and related posts
- Takes posts from draft through review to published, scheduled or archived; authors submit, editors publish, and a worker publishes scheduled posts on time
- Keeps every saved version of a post, which can be restored; refuses an edit based on an outdated version (409); keeps old addresses working with a 301 after a slug change
- Renders the editor's JSON on the server and passes all article HTML through an allow-list sanitizer (nh3): aligned and sized images with captions, galleries, callouts, tables, click-to-load YouTube
- Lets editors choose and order the featured posts for the home page; deleted posts go to a trash and can be restored
- Lets readers like posts and comment without an account: one like per browser (the server keeps only a keyed hash), comments with a nickname only, every one approved by the team first. Spam is caught by a hidden honeypot field, a minimum time on the page, per-IP limits, Cloudflare Turnstile in production, and flags for rude words, repeated text and link lists; team replies appear with a "Yazar" badge
- Accepts image uploads only after re-encoding them from pixels: the format is read from the file's bytes, camera data and GPS position are dropped, oversized and crafted files are refused. Each image gets 480/960/1600 px WebP, a JPEG or PNG fallback and a 1200x630 social preview cut around a chosen focal point
- Keeps a shared media library with alt text, captions and credits; an image still shown by a post, page or avatar cannot be deleted; articles show library images as responsive `<picture>` elements and never load images from other sites
- Signs the site team in with an Argon2id password and a required authenticator-app code (TOTP), with one-time recovery codes; readers need no account
- Keeps sessions on the server, in an HttpOnly `__Host-` cookie, so they can be listed and ended (logout, "sign out everywhere", password change, suspension)
- Brings new team members in by e-mailed invitation; there is no public sign-up. Password resets use single-use links that do not reveal whether an address exists
- Gives authors, editors and admins different rights: authors edit only their own drafts, editors any post, admins also manage the team and read the audit log
- Protects every state-changing request with a per-session CSRF token and an Origin check, and limits failed logins per IP and per account in Redis
- Records security-relevant actions in an audit log the app itself cannot alter
- Generates slugs from Turkish titles (`Kaygı ve Uyku İlişkisi` becomes `kaygi-ve-uyku-iliskisi`) and keeps them unique
- Sends a strict Content-Security-Policy on every page: nothing inline is allowed (the one `<style>` element carries a fresh nonce per response), violations are reported to the site, and the panel and API are never framed. Also HSTS (with optional preload), a narrow Permissions-Policy, Cross-Origin-Resource-Policy, `no-store` on the API, 1 MB request bodies, and a 400 for any Host header the site does not own
- Keeps personal data and secrets out of the logs (e-mail addresses, the last part of IPs, tokens and cookies are masked in every log line, and request values cannot forge log lines), tells team members by e-mail whenever their password or 2FA changes, and deletes ended sessions and spent e-mail links after a week
- Comes with Turkish drafts of the privacy page, the comment rules and a vulnerability disclosure policy, and serves `/.well-known/security.txt`. Readers get no cookie at all, so no consent banner is needed (checked in a real browser)
- Makes posts findable and shareable: unique title and description, canonical link, Open Graph and Twitter Card tags, JSON-LD (`BlogPosting`, `BreadcrumbList`, `WebSite` with a search action, `Organization`, `Person`, `CollectionPage`), `sitemap.xml` and `robots.txt` (everything closed outside production), RSS for the site and for each category, and 1200x630 share images drawn on the server for posts and categories without a photo
- Counts reads without cookies (one per IP and post per 30 minutes, nothing about the reader is stored) for the "En çok okunanlar" list and the panel dashboard; authors can add a short bio and a website that show on their author page and in structured data; the editor suggests related posts to link
- Deployed sites answer on one address only (other hosts and plain http get a 301), staging is never indexed, and public pages carry a short CDN cache header (60 s, plus a stale window) and no browser-side cache of their own
- Works on phones: the category cards turn into a swipeable strip, the menu folds, nothing scrolls sideways. Pages are checked with axe in a real browser on desktop and phone sizes

## Screenshots

| Home | Category | Phone |
|---|---|---|
| ![Home page with a welcome band, category cards and featured posts](docs/screenshots/home.png) | ![Category page with its posts](docs/screenshots/category.png) | ![An article on a phone](docs/screenshots/mobile-article.png) |

The admin panel at `/panel`:

| Editor | Posts | Dashboard |
|---|---|---|
| ![Post editor with toolbar, publishing checklist and actions](docs/screenshots/panel-editor.png) | ![Post list with filters](docs/screenshots/panel-posts.png) | ![Dashboard with counts per status](docs/screenshots/panel-dashboard.png) |

<details>
<summary>More: full home page, article, home on a phone, API docs</summary>

![Full home page with featured posts, latest posts and the sidebar](docs/screenshots/home-full.png)

![Article page with its cover](docs/screenshots/article.png)

![Home page on a phone](docs/screenshots/mobile.png)

![Swagger UI](docs/screenshots/api-docs.png)

</details>

The illustrations (the reader, the worried cloud, the sprout, the sleepy moon and friends) are SVGs drawn for this project in `backend/templates/illustrations/`, inlined into the pages. Articles without a cover image use their category's drawing, so the site needs no image host.

## How it fits together

```mermaid
flowchart LR
    Browser -- "pages" --> Site[site.py + Jinja2 templates]
    Browser -- "CSS, JS, fonts" --> Static[/static, hashed, cached a year/]
    Panel[Admin panel /panel] -- "JSON /api/v1/*" --> Routers
    subgraph FastAPI
        Site --> Repo
        Routers[auth · team · admin · media] --> Security[sessions + Argon2id + TOTP + CSRF]
        Security --> Redis[(Redis: rate limits, login tickets)]
        Routers --> Repo[repository.py]
        Repo --> ORM[SQLAlchemy models]
    end
    ORM --> DB[(PostgreSQL)]
    Alembic[Alembic migrations] -. schema owner role .-> DB
```

One process serves the pages, the panel and the API, so there is no CORS setup. The public site needs no build step: the app joins and minifies its CSS at startup and names the file after its content.

**Stack:** React 19, TypeScript, Vite and Tiptap for the panel · Python, FastAPI, SQLAlchemy 2, Alembic, psycopg 3, Pydantic, argon2-cffi, pyotp, PostgreSQL 17, Redis 7 · Jinja2 templates, plain CSS and a 3 KB script for the public site · pytest, Ruff, mypy, GitHub Actions (CodeQL, pip-audit, Trivy, gitleaks), Docker Compose

```
backend/
  main.py           app factory: middleware, routers, static files, error pages
  routers/          site.py (public pages), feeds.py (sitemap, RSS, robots, share images), articles.py (public JSON), auth.py (sign-in), team.py, admin.py (posts), taxonomy.py, media.py, panel.py, reports.py (CSP violation reports)
  templates/        Jinja2 pages, macros and the drawings (illustrations/*.svg)
  templating.py     the template environment, hashed asset URLs, the CSS bundle
  repository.py     queries: search, filters, pagination, slug uniqueness
  security.py       request authentication, CSRF and permission checks
  permissions.py    roles and what each may do
  sessions.py       server-side sessions
  passwords.py      Argon2id and the password policy
  totp.py           authenticator codes and recovery codes
  crypto.py         token hashes, CSRF tokens, encryption of 2FA secrets
  ratelimit.py      sliding-window limits in Redis
  mail.py           invitation, reset and security-notice e-mails
  audit.py          audit log entries
  content.py        editor JSON to HTML, sanitizer, table of contents
  publishing.py     the draft → review → published workflow and scheduled publishing
  posts.py          saving posts: revisions, slugs, tags, sources
  worker.py         background worker (scheduled posts, hourly cleanup)
  cleanup.py        deletes ended sessions and spent e-mail links
  logs.py           masks e-mails, IPs and tokens in every log record
  default_pages.py  privacy, comment rules and security policy drafts
  site_settings.py  shapes of the site-wide settings
  images.py         checking and re-encoding uploads
  media.py          the media library and where images are used
  storage.py        where image files are kept (MEDIA_ROOT)
  headers.py        CSP (per-response nonce) and security headers, canonical host and Host allow list
  seo.py            Open Graph values and JSON-LD
  og.py             share images drawn with Pillow
  views.py          read counts per post and day
  database.py       engine, sessions, schema version check
  migrations/       Alembic migrations
  cli.py            management commands (create-admin, seed, add-default-pages, import-sqlite, ...)
  models.py, schemas.py, post_schemas.py, categories.py, seed.py, config.py
panel/              the admin panel (Vite, React, TypeScript, Tiptap), built into panel/dist
  src/pages/        sign-in, dashboard, posts, editor, media, site, team, account
  src/editor/       the editor, its custom blocks and the media picker
frontend/static/
  css/              tokens, base, components, pages (bundled into one file)
  js/site.js        reading progress, copy link, YouTube on click, read-count beacon
  fonts/            Inter and Rubik, cut down to Latin + Turkish (scripts/build_fonts.py)
deploy/postgres/init-db.sh   database roles and grants
scripts/load_test.py, backup.sh, restore.sh, build_fonts.py, zap_check.py
docs/security/       ASVS L2 checklist, threat model, key rotation, ZAP results
requirements*.in     version ranges; requirements*.txt are the hashed locks
lighthouserc.json    Lighthouse thresholds checked in CI
tests/
```

## Running it

With Docker, one command:

```bash
docker compose up --build
# http://localhost:8000
```

This starts PostgreSQL, Redis and the background worker, applies the migrations, adds the sample articles to an empty database and starts the site. Then create the first admin account:

```bash
docker compose exec web python -m backend.cli create-admin --email you@example.com --name "Your Name"
```

Sign in with that e-mail and password; the first sign-in asks you to set up an authenticator app before anything else works. Locally, e-mails (invitations, password resets) are printed to the `web` container's output instead of being sent. `docker compose exec web python -m backend.cli add-default-pages` adds the privacy, comment rules and security policy drafts (`/gizlilik`, `/yorum-kurallari`, `/guvenlik`) to edit in the panel.

Without Docker for the app (the database still runs in Docker):

```bash
docker compose up -d db redis                                   # on 127.0.0.1:5432 and :6379
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                                            # local URLs are already filled in
python -c "import secrets; print(secrets.token_urlsafe(48))"    # -> SECRET_KEY in .env
alembic upgrade head
python -m backend.cli seed
python -m backend.cli create-admin --email you@example.com --name "Your Name"
uvicorn backend.main:create_app --factory --reload
```

**Dependencies are locked with hashes.** `requirements.in` and `requirements-dev.in` hold the version ranges; `requirements.txt` and `requirements-dev.txt` are generated from them and pin every package with its hash, for Python 3.11+ on Linux and Windows alike. After changing an `.in` file (or to update), run:

```bash
uv pip compile requirements.in --universal --python-version 3.11 --generate-hashes -o requirements.txt
uv pip compile requirements-dev.in --universal --python-version 3.11 --generate-hashes -o requirements-dev.txt
```

(add `--upgrade` to move to the newest allowed versions). CI fails when a lock file no longer matches its `.in` file.

**The database has two roles.** `psikopedi_migrator` owns the schema and is the only role that can change it; Alembic and maintenance commands use it (`MIGRATION_DATABASE_URL`). The web process connects as `psikopedi_app`, which can only read and write rows (`DATABASE_URL`). `deploy/postgres/init-db.sh` creates both. The app checks at startup that the schema is migrated to the latest revision and refuses to start otherwise.

Moving data from the old SQLite version keeps article ids, so old links still work:

```bash
python -m backend.cli import-sqlite psikopedi.db
```

The admin panel is at http://localhost:8000/panel. To work on it with hot reload, run `npm run dev` in `panel/` (it proxies the API to port 8000) and open http://localhost:5173/panel/. The Docker image builds it in a separate Node stage.

The API can also be used from `/docs` or a script; sign-in takes two steps and every change needs the CSRF token from the response:

```python
import httpx

c = httpx.Client(base_url="http://localhost:8000")
ticket = c.post("/api/v1/auth/login", json={"email": "you@example.com", "password": "..."}).json()["ticket"]
session = c.post("/api/v1/auth/login/2fa", json={"ticket": ticket, "code": input("Code: ")}).json()
c.headers["X-CSRF-Token"] = session["csrf_token"]
post = c.post(
    "/api/v1/admin/posts", json={"title": "Öz Şefkat Nedir?", "category": "farkindalik", "content_html": "<p>...</p>"}
).json()
c.post(f"/api/v1/admin/posts/{post['id']}/transition", json={"action": "publish"})  # editors and admins
```

The full API is documented at `/docs` while the server runs locally.

| Method | Endpoint | Who | |
|---|---|---|---|
| GET | `/api/articles?q=&category=&limit=&offset=` | anyone | List, total in `X-Total-Count` |
| GET | `/api/articles/{id_or_slug}` | anyone | One article, with `reading_minutes` |
| GET | `/api/categories` | anyone | Categories with counts |
| POST | `/api/v1/auth/login`, `/login/2fa` | anyone | Password, then authenticator or recovery code |
| GET / POST | `/api/v1/auth/session`, `/logout`, `/sessions`, `/password` | signed in | Current session, sign out, list and end sessions, change password |
| POST | `/api/v1/auth/password-reset`, `/password-reset/confirm` | anyone | Reset by e-mailed link |
| POST | `/api/v1/auth/invites/lookup`, `/invites/accept` | anyone with an invite | Accept an invitation |
| POST | `/api/v1/auth/2fa/setup`, `/2fa/confirm`, `/2fa/recovery-codes` | signed in | Set up 2FA, new recovery codes |
| GET | `/api/featured`, `/api/tags`, `/api/pages/{slug}`, `/api/settings` | anyone | Featured posts, tags, static pages, site settings |
| GET | `/media/{id}/{name}-{size}.webp` | anyone | Image files (immutable, sandboxed) |
| GET / POST / PATCH / DELETE | `/api/v1/admin/media`, `/media/{id}/usage` | team; changes by uploader or editor | Upload, library, alt text and focal point, where used |
| PUT / DELETE | `/api/v1/auth/avatar` | signed in | Profile picture |
| PATCH | `/api/v1/auth/profile` | signed in | Own display name, bio and website (shown on the author page) |
| GET | `/sitemap.xml`, `/robots.txt`, `/rss.xml`, `/kategori/{slug}/rss.xml`, `/og/…jpg` | anyone | Sitemap, robots, RSS feeds, drawn share images |
| POST | `/api/posts/{id}/view` | anyone | Count one read (beacon after 4 s; no cookie) |
| GET / POST / PATCH / DELETE | `/api/v1/admin/posts`, `/posts/{id}/transition`, `/posts/{id}/revisions` | author (own drafts), editor (any) | Write, submit, publish, schedule, restore versions, trash |
| PUT | `/api/v1/admin/featured` | editor | Featured posts in order |
| GET / POST / PATCH / DELETE / PUT | `/api/v1/admin/categories`, `/tags`, `/pages/{slug}` | editor | Categories, tags, static pages |
| GET / PUT | `/api/v1/admin/settings/{key}` | admin | Site settings |
| GET / POST / PATCH | `/api/v1/team/...` | admin | Invite, change role or status, reset 2FA, audit log |

<details>
<summary>Configuration</summary>

| Variable | Default | |
|---|---|---|
| `ENVIRONMENT` | `local` | `local`, `test`, `staging` or `production`; deployed ones hide `/docs` |
| `DATABASE_URL` | required | PostgreSQL URL for the app role |
| `MIGRATION_DATABASE_URL` | | PostgreSQL URL for the schema owner; never set it for the web process |
| `REDIS_URL` | required | Rate limits and 2FA login tickets |
| `SECRET_KEY` | required | At least 32 characters; signs CSRF tokens and encrypts 2FA secrets |
| `PUBLIC_BASE_URL` | `http://localhost:8000` | Used in e-mail links and the Origin check; https when deployed |
| `SESSION_COOKIE_SECURE` | `true` | `false` only for plain-http local development |
| `SESSION_HOURS` / `SESSION_REMEMBER_DAYS` | `12` / `14` | Session lifetime without and with "remember me" |
| `LOGIN_MAX_FAILURES_PER_IP` / `_PER_ACCOUNT` / `LOGIN_WINDOW_SECONDS` | `20` / `10` / `900` | Failed sign-ins allowed before 429 |
| `MAIL_BACKEND` | `console` | `console`, `memory` (tests) or `smtp`; deployed sites need `smtp` |
| `MAIL_FROM`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` | | Outgoing mail (STARTTLS) |
| `ENABLE_HSTS` | `false` | Turn on behind HTTPS; required in production |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Proxies whose `X-Forwarded-For` is trusted |

</details>

**Deploying:** production hosting is goal H10 in the plan. Until then the compose file is for local development only.

**Backups:** `scripts/backup.sh` writes an `age`-encrypted `pg_dump` (and, with `BACKUP_MEDIA_DIR`, an archive of the uploaded images); `scripts/restore.sh` restores one into an empty database.

**Tests:** `pytest` runs 415 tests against a real PostgreSQL and Redis (`docker compose up -d db redis` locally). The schema is migrated with Alembic once per run and every test starts from empty tables. The tests also check that the app role cannot change the schema or the audit log, that the models match the migrations, that every private `/api/v1` route (read from the API schema) refuses a request without a session, that limits hold across two app instances, that unpublished posts never appear anywhere public, that a list of XSS payloads never survives the sanitizer, that hostile uploads (HTML or SVG named .jpg, decompression bombs, truncated files) are refused while photos lose their EXIF and GPS data, that no page carries an inline style or script and every `<style>` has the response's nonce, that log lines never contain an e-mail address, a full IP or a token, and the H9 penetration round (stored XSS through profiles and comments, spoofed proxy headers against the login limit, open redirects, Host header injection into reset links; `tests/test_pentest.py`). `pytest -m e2e` runs 10 browser tests (any CSP violation in the browser console fails them) with Playwright: a reader liking and commenting while an editor approves and replies in the panel, the site with JavaScript turned off, an axe accessibility scan of eight pages at desktop and phone sizes, and the panel (headless Chromium; needs `npm run build` in `panel/` and `python -m playwright install chromium`), including writing a post with two captioned images, previewing it and scheduling it. CI runs Ruff, mypy, pip-audit, npm audit, the panel build, the browser tests, Lighthouse on mobile settings (performance ≥ 90, accessibility and best practices ≥ 95, SEO 100), the suite on Python 3.11 to 3.13, the compose stack with a smoke test, a Trivy image scan and an SBOM, an OWASP ZAP baseline scan of the running stack (fails on medium or high findings and on low ones without a recorded reason), a check that the lock files match their `.in` files, gitleaks on the whole history, CodeQL, and a load test at 100 concurrent requests. The security review itself is in `docs/security/`: the OWASP ASVS 4.0.3 Level 2 checklist item by item, the threat model, key rotation and the ZAP results.

## Technical decisions

**PostgreSQL instead of SQLite.** The first version used SQLite: one writer and many readers. The roadmap adds comments, likes and several authors, which means concurrent writes, plus Turkish full-text search and JSON columns. PostgreSQL handles all of that, and its role system lets the web process run without the right to change the schema.

**Migrations as a separate step.** The web process never creates or alters tables. `alembic upgrade head` runs before it starts (the `migrate` service in compose), and the app refuses to start against an older schema, so a forgotten migration fails loudly instead of half-working.

**Team accounts, no reader accounts.** Readers like and comment without signing in (goal H7), so the site stores almost nothing about them. Only the team signs in, and only by invitation: there is no registration form to attack.

**Server-side sessions instead of JWTs.** The first version issued one-hour JWTs, which cannot be revoked. Sessions live in PostgreSQL (only a hash of the cookie value) and end at once on logout, password change or suspension. The cookie is HttpOnly, so page scripts cannot read it, and uses the `__Host-` prefix, so no subdomain can set it.

**2FA for everyone on the team.** A stolen password alone opens nothing: until an authenticator app is set up, a session can do nothing but set it up. Codes are accepted once, secrets are encrypted at rest, and recovery codes are stored hashed.

**Server-rendered pages, no frontend build.** The first public site fetched JSON and built the page in the browser, which search engines and readers without JavaScript could not see. Pages are now rendered on the server from the same queries that guard visibility (`repository.is_public()`), so a draft cannot leak through a template. The old CDN scripts (GSAP, DOMPurify) and Google Fonts are gone; the content security policy allows scripts, fonts and images from the blog only.

**A load test in CI.** An early version deadlocked at about 100 concurrent requests: sync endpoints held their database connection while waiting for a worker thread to serialize the response. Read endpoints now end their transaction before returning, and the CI load test fails on any error so the problem cannot come back silently.

## Known limitations

- "One like per browser" is not "one per person": clearing site data allows another like. The panel warns about posts with unusually many likes.
- Images are stored on the local disk (a Docker volume); an S3-compatible store waits for the hosting decision (goal H10).
- Animated GIFs become still images (their first frame).
- Someone who learns the password of an account that has not set up 2FA yet can set it up first. New accounts are asked to set it up right after accepting the invitation.
- No dark mode yet; the colors are design tokens, so it is a CSS change when wanted.
- The security review stops short of ASVS Level 2 in 27 places that need a decision (for example no breach-list password check, no security keys, secrets in the environment rather than a vault); each is listed with its reason in `docs/security/threat-model.md`.

Next up: see [PLAN.md](PLAN.md). H8 (SEO) and H9 (security hardening) are done on their branches; H10 is hosting.

## License

MIT
