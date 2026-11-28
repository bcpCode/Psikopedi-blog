# Psikopedi

A Turkish psychology blog with a FastAPI backend and a hand-drawn, comic-style frontend. Readers browse short articles by category; a single admin writes them through a JWT-protected API.

[![CI](https://github.com/bcpasaoglu/Psikopedi-blog/actions/workflows/ci.yml/badge.svg)](https://github.com/bcpasaoglu/Psikopedi-blog/actions/workflows/ci.yml)
![Tests](https://img.shields.io/badge/tests-74%20passing-brightgreen)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-SQLAlchemy%202-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![Status](https://img.shields.io/badge/status-in%20development-orange)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

![Filtering by category, searching and opening an article](docs/screenshots/demo-desktop.gif)

> **Status:** being turned into a production blog. The goal-based roadmap is in [PLAN.md](PLAN.md) (Turkish). Done so far: H1, a real PostgreSQL database with migrations.

## Why I built this

I took Psikopedi on as volunteer freelance work, mostly to get real experience. The goal was to build a blog from scratch and then improve its security and usability one step at a time. The git history follows that path: first a site that works, then an admin API that fails closed, then a real database, tests and CI, then login rate limiting, security headers and a load test, and finally a redesign that is pleasant to read on a phone.

## What it does

- Lists articles newest first, with search, pagination and a filter per category
- Shows five categories with live article counts; clicking one filters the list
- Renders each article with reading time and related posts from the same category
- Lets one admin log in with a bcrypt-hashed password and get a short-lived JWT
- Gives the admin create, partial update and delete endpoints; slugs are generated from Turkish titles (`Kaygı ve Uyku İlişkisi` becomes `kaygi-ve-uyku-iliskisi`) and kept unique
- Locks the admin API (503) until credentials are configured, and slows down password guessing with a per-IP limit on failed logins
- Sends a Content-Security-Policy and the usual security headers on every page
- Works on phones: the category cards turn into a swipeable strip

## Screenshots

| Home | Article | Phone |
|---|---|---|
| ![Home page with category cards and hero](docs/screenshots/home.png) | ![Article page](docs/screenshots/article.png) | ![Home page on a phone](docs/screenshots/mobile.png) |

<details>
<summary>More: mobile demo, full home page, API docs</summary>

![Swiping the category strip on a phone](docs/screenshots/demo-mobile.gif)

![Full home page with the article grid](docs/screenshots/home-full.png)

![Swagger UI](docs/screenshots/api-docs.png)

</details>

The illustrations (the reader, the worried cloud, the sprout, the sleepy moon and friends) are SVGs drawn for this project in `frontend/illustrations.js`. Articles without a cover image use their category's drawing, so the site needs no image host.

## How it fits together

```mermaid
flowchart LR
    Browser -- "HTML, JS, CSS" --> Static[Static files]
    Browser -- "JSON /api/*" --> Routers
    subgraph FastAPI
        Routers[articles · categories · auth · admin] --> Security[JWT + bcrypt + rate limit]
        Routers --> Repo[repository.py]
        Repo --> ORM[SQLAlchemy models]
    end
    ORM --> DB[(PostgreSQL)]
    Alembic[Alembic migrations] -. schema owner role .-> DB
```

One process serves both the API and the frontend, so there is no CORS setup and nothing to build: the frontend is plain ES modules.

**Stack:** Python, FastAPI, SQLAlchemy 2, Alembic, psycopg 3, Pydantic, PyJWT, bcrypt, PostgreSQL 17 · vanilla JavaScript, GSAP for small animations, DOMPurify for article HTML · pytest, Ruff, mypy, GitHub Actions (CodeQL, pip-audit, Trivy, gitleaks), Docker Compose

```
backend/
  main.py           app factory: middleware, routers, static frontend
  routers/          articles.py (public), auth.py, admin.py
  repository.py     queries: search, filters, pagination, slug uniqueness
  security.py       bcrypt check, JWT issue and verify
  ratelimit.py      failed-login limiter
  headers.py        CSP and security headers
  database.py       engine, sessions, schema version check
  migrations/       Alembic migrations
  cli.py            management commands (seed, import-sqlite)
  models.py, schemas.py, categories.py, seed.py, config.py
frontend/
  index.html, article.html, home.js, article.js, app.js
  illustrations.js  the drawings
  style.css         the comic theme
deploy/postgres/init-db.sh   database roles and grants
scripts/load_test.py, backup.sh, restore.sh
tests/
```

## Running it

With Docker, one command:

```bash
docker compose up --build
# http://localhost:8000
```

This starts PostgreSQL, applies the migrations, adds the sample articles to an empty database and starts the site. To enable the admin API, copy `.env.example` to `.env`, fill in the three admin values (below) and run the command again.

Without Docker for the app (the database still runs in Docker):

```bash
docker compose up -d db                                         # PostgreSQL on 127.0.0.1:5432
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                                            # local database URLs are already filled in
python -m backend.hash_password                                 # -> ADMIN_PASSWORD_HASH
python -c "import secrets; print(secrets.token_urlsafe(48))"    # -> JWT_SECRET
alembic upgrade head
python -m backend.cli seed
uvicorn backend.main:create_app --factory --reload
```

**The database has two roles.** `psikopedi_migrator` owns the schema and is the only role that can change it; Alembic and maintenance commands use it (`MIGRATION_DATABASE_URL`). The web process connects as `psikopedi_app`, which can only read and write rows (`DATABASE_URL`). `deploy/postgres/init-db.sh` creates both. The app checks at startup that the schema is migrated to the latest revision and refuses to start otherwise.

Moving data from the old SQLite version keeps article ids, so old links still work:

```bash
python -m backend.cli import-sqlite psikopedi.db
```

Writing an article from the command line:

```bash
TOKEN=$(curl -s -X POST localhost:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"<your password>"}' | jq -r .access_token)

curl -X POST localhost:8000/api/admin/articles \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"title":"Öz Şefkat Nedir?","category":"farkindalik","content":"<p>...</p>"}'
```

The full API is documented at `/docs` while the server runs.

| Method | Endpoint | Auth | |
|---|---|---|---|
| GET | `/api/articles?q=&category=&limit=&offset=` | | List, total in `X-Total-Count` |
| GET | `/api/articles/{id_or_slug}` | | One article, with `reading_minutes` |
| GET | `/api/categories` | | Categories with counts |
| POST | `/api/auth/login` | | Username and password to JWT |
| POST | `/api/admin/articles` | Bearer | Create |
| PATCH | `/api/admin/articles/{id}` | Bearer | Partial update |
| DELETE | `/api/admin/articles/{id}` | Bearer | Delete |

<details>
<summary>Configuration</summary>

| Variable | Default | |
|---|---|---|
| `ENVIRONMENT` | `local` | `local`, `test`, `staging` or `production`; deployed ones hide `/docs` |
| `DATABASE_URL` | required | PostgreSQL URL for the app role |
| `MIGRATION_DATABASE_URL` | | PostgreSQL URL for the schema owner; never set it for the web process |
| `ADMIN_USERNAME` | | Admin login name |
| `ADMIN_PASSWORD_HASH` | | From `python -m backend.hash_password` |
| `JWT_SECRET` | | Random string of at least 32 characters that signs tokens |
| `JWT_EXPIRE_MINUTES` | `60` | Token lifetime |
| `LOGIN_MAX_ATTEMPTS` / `LOGIN_WINDOW_SECONDS` | `5` / `300` | Failed logins allowed per IP |
| `ENABLE_HSTS` | `false` | Turn on behind HTTPS; required in production |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Proxies whose `X-Forwarded-For` is trusted |
| `CORS_ORIGINS` | | Only if the frontend is hosted elsewhere |

</details>

**Deploying:** production hosting is goal H10 in the plan. Until then the compose file is for local development only.

**Backups:** `scripts/backup.sh` writes an `age`-encrypted `pg_dump`; `scripts/restore.sh` restores one into an empty database.

**Tests:** `pytest` runs 74 tests against a real PostgreSQL (`docker compose up -d db` locally). The schema is migrated with Alembic once per run and every test starts from empty tables. The tests also check that the app role cannot change the schema and that the models match the migrations. CI runs Ruff, mypy, pip-audit, the suite on Python 3.11 to 3.13, the compose stack with a smoke test, a Trivy image scan, gitleaks on the whole history, CodeQL, and a load test at 100 concurrent requests.

## Technical decisions

**PostgreSQL instead of SQLite.** The first version used SQLite: one writer and many readers. The roadmap adds comments, likes and several authors, which means concurrent writes, plus Turkish full-text search and JSON columns. PostgreSQL handles all of that, and its role system lets the web process run without the right to change the schema.

**Migrations as a separate step.** The web process never creates or alters tables. `alembic upgrade head` runs before it starts (the `migrate` service in compose), and the app refuses to start against an older schema, so a forgotten migration fails loudly instead of half-working.

**One admin from environment variables instead of a users table.** The blog has one author. A users table would mean registration, password resets and roles that nothing uses yet. The admin's password is stored only as a bcrypt hash, and the API stays closed until it is set.

**Short-lived JWTs.** The admin API is stateless, so any instance can verify a token without a session store. Tokens expire after an hour; the trade-off is that there is no server-side logout.

**A load test in CI.** An early version deadlocked at about 100 concurrent requests: sync endpoints held their database connection while waiting for a worker thread to serialize the response. Read endpoints now end their transaction before returning, and the CI load test fails on any error so the problem cannot come back silently.

## Known limitations

- Rate limiting lives in process memory, so it only works with a single instance.
- There is no admin panel yet; writing happens through the API.
- Logging out does not revoke a token; it simply expires.

Next up: see [PLAN.md](PLAN.md). H2 replaces the single admin with team accounts, sessions and two-factor login; H3 adds drafts, scheduling, featured posts and tags.

## License

MIT
