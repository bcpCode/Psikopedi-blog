# Threat model

What Psikopedi protects, from whom, where the trust boundaries are, and what stops each threat (STRIDE). Written for H9 (2026-11-29); update it whenever a goal adds a component, a data flow or a kind of user. The requirement-by-requirement view is [asvs.md](asvs.md).

## System in one paragraph

A FastAPI app renders the public blog (server-side HTML) and serves a JSON API under `/api` for the team's React panel at `/panel`. PostgreSQL holds content, accounts and the audit log; Redis holds rate-limit counters and two-step login tickets; a worker publishes scheduled posts and cleans up. Uploaded images live on a volume. Outbound: SMTP (invitations, resets, security notices) and, in deployed sites, Cloudflare Turnstile (comment bot check). YouTube is framed only after a reader clicks a video. Hosting, TLS and the reverse proxy come in H10.

## Assets

| Asset | Why it matters |
|---|---|
| Team accounts (password hashes, TOTP secrets, sessions) | Whoever holds one can publish under the blog's name |
| Published content and its integrity | A psychology blog's credibility: a defaced or altered article can harm readers |
| Drafts and unpublished posts | Not meant to be public yet |
| Comment queue | Unmoderated text from strangers; may contain personal details readers should not have posted |
| Audit log | Evidence of who did what |
| `SECRET_KEY`, database and SMTP passwords | Everything above depends on them |
| Availability | Readers and search engines |

## Data

| Class | Examples | Where | Protection |
|---|---|---|---|
| Secret | Passwords, TOTP secrets, session tokens, e-mail link tokens, recovery codes, `SECRET_KEY` | Hashes / ciphertext in PostgreSQL, secrets in the environment | Argon2id; Fernet (key from `SECRET_KEY`); SHA-256 of random tokens; never logged (logs.py); never in URLs except fragments |
| Team personal data | Names, e-mail addresses, bios, avatars | PostgreSQL, media volume | Admin-only listing; e-mails never public; redacted in logs |
| Reader data | Comment nickname and text; anonymous like hash; per-IP rate-limit keys | PostgreSQL (comments, likes); Redis (HMAC of IP, ≤ 24 h) | No accounts, e-mail, IP or cookies; pre-moderation; deletion on request |
| Public | Published posts, pages, images, feeds | PostgreSQL, media | Integrity via roles, revisions and audit log |

## Actors

- **Reader** (anonymous, untrusted): reads, likes, comments.
- **Bot / attacker on the internet** (untrusted): scrapes, floods, probes, tries stolen passwords, injects content.
- **Author** (trusted with own drafts and images), **editor** (all content, moderation), **admin** (team, settings).
- **Compromised team member**: a trusted account in the wrong hands.
- **Server operator**: has the host and the secrets (outside the app's control).

## Trust boundaries and data flows

```
 Reader / bot ──HTTPS──▶ [reverse proxy, H10] ──▶ web (FastAPI) ──▶ PostgreSQL
 Team browser ──HTTPS──▶        "                     │      └────▶ Redis
                                                       ├──▶ SMTP server (TLS)
                                                       └──▶ Turnstile verify (HTTPS)
 worker ──▶ PostgreSQL (scheduled publishing, cleanup)
```

1. **Internet → web**: everything a browser sends is untrusted. Validated by Pydantic, sanitized (nh3), rate limited, size limited (1 MB / 4 MB posts / 10 MB uploads), Host checked in deployed sites.
2. **Public site → panel/API**: a session cookie and the CSRF token cross it; the Origin check refuses other sites' requests. The panel's own permission checks are UI only.
3. **Web → database**: the app role may only read and write rows (no DDL; no UPDATE/DELETE on the audit log).
4. **Web → third parties**: only SMTP and Turnstile receive data; pages load nothing from other hosts until a reader clicks a video.
5. **Uploads → media**: files are decoded and re-encoded before they are stored, and served with a sandbox CSP.

## STRIDE

| Threat | Example | Controls | Tests / evidence |
|---|---|---|---|
| **S**poofing | Password stuffing against the panel | Argon2id, 12+ character policy and common list, per-IP and per-account limits, mandatory TOTP with single-use codes | test_auth.py (limits, TOTP reuse, timing) |
| Spoofing | Session fixation or theft | New token at every sign-in and privilege change, `__Host-` HttpOnly Secure cookie, server-side revocation, session list | test_auth.py |
| Spoofing | Reset link abuse | Single use, 30 min, hashed, sent to the account e-mail only; 2FA still required; owner notified | test_auth.py, test_hardening.py |
| **T**ampering | Stored XSS through posts, comments, profiles | nh3 allow-list, Jinja autoescape, JSON-LD escaping, CSP without `unsafe-inline` | test_pentest.py, test_hardening.py, test_posts.py |
| Tampering | CSRF from another site | CSRF token bound to the session, Origin/Sec-Fetch-Site check, SameSite | test_auth.py |
| Tampering | Author edits someone else's post (IDOR) | Ownership checks on posts, images, previews, sessions | test_team.py, test_media.py, test_panel_api.py |
| Tampering | Malicious upload (SVG script, HTML as JPEG, decompression bomb) | Raster only, decoded and re-encoded, pixel and size limits, sandbox CSP on /media | test_media.py |
| **R**epudiation | "I did not unpublish that" | Append-only audit log with actor, action, target, time | test_team.py::test_audit_log_is_append_only_for_the_app |
| **I**nformation disclosure | Drafts visible to readers | One visibility rule (`repository.is_public`) on every public query; sitemap/feeds through it | test_site.py, test_seo.py |
| Information disclosure | Secrets or personal data in logs | logs.py redacts e-mails, tokens, IPs; values kept on one line | test_hardening.py |
| Information disclosure | Host header used to build links | Links from `PUBLIC_BASE_URL`; unknown Host → 400 when deployed | test_pentest.py, test_seo.py |
| Information disclosure | Readers tracked | No cookies, no third-party scripts, YouTube on click only, IPs only as short-lived HMACs | e2e test_interaction.py (no cookies), test_site.py |
| **D**enial of service | Comment/like floods, large bodies, slow queries | Redis limits, body limits, statement timeout 15 s, 40-worker pool sized for it, Turnstile | test_interaction.py, test_hardening.py, CI load test |
| **E**levation of privilege | Author calls an editor/admin endpoint | Permission check on every route; route coverage test fails for unlisted routes | test_team.py::test_every_api_route_is_covered_by_an_access_test |
| Elevation of privilege | SQL injection | SQLAlchemy parameters only; Ruff S608 | CI lint |

## Accepted risks

Points where the build stops short of ASVS Level 2, with the reason. Each needs the client's acceptance (PLAN.md H9 acceptance criteria); the rows marked ⚠️ in [asvs.md](asvs.md) give the details.

| Risk | Why accepted (for now) | What would close it |
|---|---|---|
| No breach-list password check (2.1.7) | A full check sends a hash prefix to Have I Been Pwned | Client agrees to the k-anonymity API call, or a bundled list |
| No security keys (2.3.2) | TOTP covers a small team | WebAuthn as a second option |
| No pepper (2.4.5), recovery codes 80 bits (2.6.2) | A pepper would tie passwords to `SECRET_KEY` rotation; 80 random bits are not guessable | Re-hash scheme with a separate pepper key |
| Secrets in the environment, no vault/HSM (1.6.2, 2.8.2, 6.4.x, 2.10.1) | One server, one operator | A secrets manager if hosting offers one (H10) |
| TOTP secrets not re-encrypted on key rotation (1.6.3) | Members set 2FA up again instead | Key versioning in `SecretBox` |
| No step-up for admin actions (3.7.1, 4.3.3) | Every session is already 2FA-verified and 12 h at most | Ask for a TOTP code before role changes |
| Lost 2FA proofing is informal (2.5.7) | The team knows each other | A written procedure in the H11 guide |
| Internal traffic not encrypted (1.9.x, 9.2.2), Redis without password locally (1.2.2) | One host, private Docker network | TLS/passwords if H10 splits hosts; Redis password in the deployed compose |
| No antivirus on uploads (12.4.2), no storage quota (12.1.3) | Team-only uploads, every image re-encoded | ClamAV in the worker; a quota |
| Team e-mails not encrypted at rest (6.1.1) | Not sensitive beyond contact details | Disk encryption at the host (H10) |
| Readers may write health details in comments (6.1.2) | Pre-moderation; rules ask readers not to | Moderators remove such text |
| No self-service export for team members (8.3.2) | Admin can do it on request | An export button |
| Abnormal-traffic alerts, log protection, proxy hardening (8.1.4, 7.3.3, 14.1.3) | Need the hosting and monitoring of H10 | H10 |
| Pillow runs in-process (14.2.6) | Limits on size and pixels; Pillow kept current | Decode uploads in a separate process |
| No COEP header (ZAP 90004) | The YouTube and Turnstile frames do not send COEP | — |
