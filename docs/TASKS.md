# Tasks

In order. The full goal definitions and acceptance criteria are in [PLAN.md](../PLAN.md) §5 (Turkish); this file is the short, actionable version for the next session.

## T1 — Get CI running — done 2026-11-28

Pushed all branches, opened PR #3 (`h5/panel → main`). The first run failed once in `test (3.12)` (the flaky 2FA helper, K3, fixed); the second run was green on every job. H1–H5 CI boxes ticked in PLAN.md.

### Original task

Ask the user (in Turkish) before pushing. Then:

1. Push all six branches: `git push -u origin docs/transformation-plan h1/postgres h2/team-auth h3/content h4/media h5/panel`.
2. Open one pull request `h5/panel → main` (it contains everything), or a chain of PRs if the user prefers reviewing per goal. PR description ends with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
3. Fix whatever fails in CI (likely candidates: PROJECT_STATE.md "Unverified").

**Done when:** every job in `ci.yml` (`lint`, `test` ×3 Python versions, `panel`, `e2e`, `load`, `docker`, `secrets`) and `codeql.yml` is green; then tick "GitHub Actions'ta tüm işler yeşil" for H1–H5 in PLAN.md.

## T2 — Fix the revision-restore 500 (KNOWN_ISSUES K1) — done 2026-11-28

In `backend/routers/admin.py::restore_revision`, catch `posts.PostError` like `update_post` does (rollback, 422 with the message). Optionally make `media.usage` also report revisions, or let the panel explain why a restore failed.

**Done when:** a test reproduces the scenario in K1 and gets 422 with a readable message; the full suite is green.

## T3 — H6: server-rendered public site and a more blog-like UI — done locally 2026-11-28 (branch `h6/site`)

PR #4 is green; Lighthouse CI scored 100 in every category on all 4 pages (LCP 1.38 s, CLS 0). Open: client approval of the design (screenshots in `docs/screenshots/`); dark mode only if the client wants it.

### Original task

Follow PLAN.md H6. Concrete starting points:

1. Add Jinja2 (`jinja2` to requirements); a `backend/routers/site.py` rendering `/`, `/yazi/{slug}`, `/kategori/{slug}`, `/etiket/{slug}`, `/yazar/{username}`, `/ara`, `/arsiv`, static pages (`/hakkinda`, `/gizlilik`, …), 404/429/500 pages. All post queries through `repository.is_public()` / `published()`.
2. 301 from `/article.html?id=<slug-or-id>` to `/yazi/<slug>`; slug redirects (`repository.public_post` already returns the new slug). Keep `/api/preview/{token}` for previews, or render previews server-side with `noindex`.
3. Self-host fonts and GSAP; drop DOMPurify (content is sanitized on the server); tighten CSP (`img-src 'self' data:`, no CDN hosts). Keep the comic identity (PLAN.md H6 "Tasarım yönü"), reuse `frontend/illustrations.js` drawings.
4. Article page: breadcrumb, author box with avatar, dates (published and `content_updated_at`), reading time, TOC from `posts.toc`, `<picture>` cover with `fetchpriority="high"`, sources, tags, related posts, share links, the "bilgi amaçlıdır" note; click-to-load YouTube for `div.video-embed[data-youtube-id]`.
5. Home: smaller hero, featured (1 big + up to 4), latest with pagination, most read placeholder until H8, categories.
6. Update the panel preview to the new URL scheme if previews move.

**Done when (PLAN.md H6):** pages readable with JavaScript off; Lighthouse mobile Performance ≥ 90, Accessibility ≥ 95, Best Practices ≥ 95, SEO = 100 (add Lighthouse CI); LCP < 2.5 s, CLS < 0.1, INP < 200 ms; axe shows no serious/critical issues (Playwright); the client approves the design from screenshots/staging.

## T4 — H0 client questions (user/client input)

PLAN.md §7 questions 1–9 are unanswered (domain, hosting budget, team size, moderation notifications, analytics, design/dark mode, existing content, social links, future plans). They block H8 (domain), H10 (hosting, SMTP, S3) and parts of H6 (design approval). Ask the user when relevant; record answers in PLAN.md §7.

## T5 — Smaller follow-ups

- K17: find why the first click on a freshly inserted image does not select it in the editor (panel UX).
- Add U+203A and other punctuation to the font subset if the content needs them (`scripts/build_fonts.py`).

- Decide K4 (re-check the checklist when the worker publishes).
- Click through the panel screens not covered by e2e (PROJECT_STATE.md "Unverified") and add e2e tests for the important ones (team invite, media focal point, featured order, revisions restore).
- Consider lazy-loading the editor chunk (panel bundle 264 KB gzip).
- Pin the `node:22-slim` image to a specific version in the Dockerfile.

## Later goals

H7 (anonymous likes, pre-moderated comments, moderation screen in the panel), H8 (SEO: meta, JSON-LD, sitemap, RSS, robots.txt, OG images for posts without a cover), H9 (ASVS L2 review, strict CSP with nonces, ZAP, privacy page), H10 (hosting, Caddy, staging, backups off-site, monitoring, S3 if chosen), H11 (Turkish user guide, training, handover). Acceptance criteria: PLAN.md.

## T6 — H7 likes and comments — done locally 2026-11-28 (branch `h7/interaction`)

Open: push and see CI; real Turnstile keys on staging (K18); the client should write `/gizlilik` and `/yorum-kurallari` (mention localStorage for likes and Cloudflare Turnstile for comments) and an `/iletisim` page for removal requests.

## H8 (SEO) — done locally, see T7

The original starting points (meta, JSON-LD, sitemap, RSS, robots.txt, share images, read counts) are all implemented; what remains is in T7 below.

## T7 — Finish H8 (SEO) — code and docs done 2026-11-29 on `h8/seo`, not pushed

Done in code (commit "H8 (in progress)"): Open Graph/Twitter tags, JSON-LD (WebSite+SearchAction, Organization, BlogPosting, BreadcrumbList, CollectionPage, Person), `sitemap.xml`, RSS (site and per category), `robots.txt`, drawn share images (`backend/og.py`, `/og/...jpg`), canonical-host 301 in deployed envs, staging `X-Robots-Tag: noindex`, `?sayfa=1` → 301, thin tag pages `noindex`, `Cache-Control: public, max-age=0, s-maxage=60, stale-while-revalidate=300`, author bio/website (migration 0006, `PATCH /api/v1/auth/profile`, panel "Hesabım"), cookie-less read counts (`backend/views.py`, beacon in `site.js`, "En çok okunanlar"), editor link suggestions. Tests: `tests/test_seo.py` (21).

Left:
1. ~~PLAN.md: tick H8 items with notes~~ — done 2026-11-29. Left open there: Search Console/Bing and analytics (need the domain and the client), rich-results and social preview checks (need a public URL: staging), the Hakkında/İletişim page content (client), CI green.
2. ~~Docs: README, ARCHITECTURE, DECISIONS D24–D26, KNOWN_ISSUES K22–K25, PROJECT_STATE, HANDOFF, CLAUDE.md~~ — done 2026-11-29.
3. Push `h8/seo`, open PR `h8/seo → h7/interaction`, check CI (Lighthouse must stay at 100; JSON-LD blocks must not produce CSP console errors).
4. ~~Then H9~~ — done locally 2026-11-29 (T8). H10 (hosting) needs client answers (PLAN §7).

## T8 — H9 security hardening — done locally 2026-11-29 on `h9/security` (on `h8/seo`), not pushed

Done: strict CSP with a per-response nonce and no `'unsafe-inline'` (D27), CSP reports at `/api/csp-report`, HSTS preload option, CORP, wider Permissions-Policy, Host allow list in deployed sites (D31), body limits (1 MB / posts 4 MB / uploads 10 MB), DB statement timeout, log redaction (D28), hourly cleanup of ended sessions and spent links, security notice e-mails (D33), API `no-store`, `/.well-known/security.txt`, privacy/comment rules/security policy drafts (`cli add-default-pages`, D32), hashed uv locks with a CI check (D29), ZAP baseline + SBOM in CI (D30), panel show-password and strength meter, pen-test round as tests (`tests/test_pentest.py`), `docs/security/` (ASVS L2, threat model, key rotation, ZAP). Tests: `tests/test_hardening.py` (22), `tests/test_pentest.py` (10), e2e: no cookies, password toggle, CSP watcher.

Left:
1. Ask the user, push `h8/seo` and `h9/security`, open PR #6 `h8/seo → h7/interaction` and PR #7 `h9/security → h8/seo`, read CI. New CI steps to watch: the lock check in `lint`, ZAP and SBOM in `docker` (the ZAP step uses `--network host` on the runner; if the scan cannot reach the stack, check that first). Then tick "GitHub Actions'ta tüm işler yeşil" for H8 and H9.
2. With the client: accepted risks (threat-model.md), legal page drafts, `SECURITY_CONTACT`.
3. In H10: ZAP against staging, Observatory / securityheaders.com / SSL Labs A+, Redis password in the deployed compose, `FORWARDED_ALLOW_IPS`, Dependabot behaviour with the uv locks (K26).
