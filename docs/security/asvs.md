# OWASP ASVS 4.0.3 Level 2: where Psikopedi stands

Every Level 2 requirement of the [OWASP Application Security Verification Standard 4.0.3](https://owasp.org/www-project-application-security-verification-standard/), with what implements it (code, test or setting). Requirement texts are in the standard; the topics here are short labels of our own. Filled in for H9 on 2026-11-29 (branch `h9/security`).

Legend: ✅ done · ⚠️ partial or a deviation the client must accept · 🔜 H10 done when the site is deployed (hosting, TLS, monitoring) · ➖ does not apply.

| Status | Count |
|---|---|
| ✅ | 192 |
| ⚠️ | 27 |
| 🔜 H10 | 11 |
| ➖ | 29 |
| Total | 259 |

Open points to decide with the client (all marked ⚠️ below) are summarised in [threat-model.md](threat-model.md#accepted-risks).


## V1 Architecture, Design and Threat Modeling

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 1.1.1 | Secure development lifecycle | ✅ | Goal-based plan with acceptance criteria (PLAN.md), one reviewed branch/PR per goal, CI on every push (ci.yml, codeql.yml). |
| 1.1.2 | Threat modeling per change | ⚠️ | docs/security/threat-model.md (H9). Updated per goal, not per sprint; the checklist in docs/HANDOFF.md asks for it. |
| 1.1.3 | Security constraints in stories | ✅ | Every PLAN.md goal lists security acceptance criteria (e.g. H2 2FA, H7 pre-moderation, H9). |
| 1.1.4 | Trust boundaries documented | ✅ | threat-model.md: boundaries and data flows. |
| 1.1.5 | Architecture and remote services analysed | ✅ | docs/ARCHITECTURE.md; threat-model.md lists SMTP, Turnstile, YouTube. |
| 1.1.6 | Central, reusable controls | ✅ | security.py (auth, CSRF, permissions), headers.py, repository.is_public, content.sanitize_html, logs.py. |
| 1.1.7 | Secure coding guidance for developers | ✅ | CLAUDE.md and docs/HANDOFF.md conventions; Ruff S (bandit) rules fail CI. |
| 1.2.1 | Low-privilege accounts per component | ✅ | Container runs as a non-root user (Dockerfile); app DB role has DML only, migrations use a separate owner role (deploy/postgres/init-db.sh, D-records in DECISIONS.md). |
| 1.2.2 | Components authenticate to each other | ⚠️ | PostgreSQL: per-role passwords. Redis has no password locally (bound to 127.0.0.1); the deployed compose must set one (H10). |
| 1.2.3 | One vetted authentication mechanism | ✅ | Password (Argon2id) + mandatory TOTP for every team member; sessions.py. |
| 1.2.4 | Same strength on every path | ✅ | Login, invitation and reset all end in the same 2FA-verified session; a reset never skips 2FA (tests/test_auth.py). |
| 1.4.1 | Access control enforced on the server | ✅ | security.require_permission on every /api/v1 route; panel/src/types.ts::can is UI only. |
| 1.4.4 | One access control mechanism | ✅ | permissions.py (roles → permissions), used by every route. |
| 1.4.5 | Feature/permission-based checks | ✅ | Routes check Perm values, not role names (permissions.py). |
| 1.5.1 | Input/output handling defined | ✅ | Pydantic schemas (schemas.py, post_schemas.py) with lengths and patterns; output via Jinja autoescape and nh3. |
| 1.5.2 | No native serialization with clients | ✅ | JSON only; no pickle or YAML from clients. |
| 1.5.3 | Validation on the trusted layer | ✅ | All validation server-side (Pydantic, content.render_document); the panel's checks are convenience. |
| 1.5.4 | Output encoding at the interpreter | ✅ | Jinja autoescape for HTML, seo.json_ld escapes <, >, & in JSON-LD, xml_escape in feeds. |
| 1.6.1 | Key management policy | ✅ | docs/security/key-rotation.md. |
| 1.6.2 | Secrets in a vault | ⚠️ | Secrets come from the environment / Docker secrets, not a vault; acceptable for a single-server site, decided with the client in H10. |
| 1.6.3 | Keys replaceable, data re-encrypted | ⚠️ | Every secret can be rotated (key-rotation.md). Rotating SECRET_KEY does not re-encrypt TOTP secrets: members set 2FA up again (documented). |
| 1.6.4 | No secrets on the client | ✅ | The browser holds no keys; the Turnstile site key is public by design. |
| 1.7.1 | Common log format | ✅ | Python logging everywhere (uvicorn, app, worker), redacted by logs.py. |
| 1.7.2 | Logs shipped to a remote system | 🔜 H10 | Container logs only for now; off-site logging/alerting is part of H10 monitoring. |
| 1.8.1 | Sensitive data classified | ✅ | threat-model.md, section 'Data'. |
| 1.8.2 | Protection per level | ✅ | threat-model.md lists the controls per data class. |
| 1.9.1 | Encryption between components | ⚠️ | App, PostgreSQL and Redis share a private Docker network on one host (no TLS inside). Revisit if H10 splits them across hosts. |
| 1.9.2 | Components verify each other | ⚠️ | Same as V1.9.1: private network on one host; SMTP verifies the server certificate (mail.py). |
| 1.10.1 | Source control with traceable changes | ✅ | Git/GitHub, one PR per goal, signed-off commit messages. |
| 1.11.1 | Components and their functions documented | ✅ | docs/ARCHITECTURE.md. |
| 1.11.2 | High-value flows do not share unsynchronized state | ✅ | Session and limit state in PostgreSQL/Redis with transactions and atomic Lua (ratelimit.py); row locks on edits. |
| 1.12.2 | Uploaded files served safely | ✅ | Uploads are re-encoded images served with `CSP: default-src 'none'; sandbox` and nosniff (routers/media.py). |
| 1.14.1 | Segregation by trust level | 🔜 H10 | Single host; firewall and network layout in H10. |
| 1.14.2 | Signed binaries to remote devices | ➖ | No binaries are deployed to devices. |
| 1.14.3 | Pipeline warns of outdated components | ✅ | Dependabot, pip-audit, npm audit, Trivy in CI. |
| 1.14.4 | Build verifies the deployment | ✅ | CI `docker` job builds the image, starts the stack, smoke-tests and scans it (Trivy, ZAP). |
| 1.14.5 | Sandboxed/containerized deployment | ✅ | Docker containers, non-root, separate web/worker. |
| 1.14.6 | No deprecated client technology | ✅ | Plain HTML/CSS/JS; no plugins. |

## V2 Authentication

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 2.1.1 | Passwords at least 12 characters | ✅ | passwords.MIN_LENGTH = 12. |
| 2.1.2 | 64 allowed, over 128 refused | ✅ | passwords.MAX_LENGTH = 128 (schemas.Password). |
| 2.1.3 | No truncation | ✅ | Argon2id hashes the whole password. |
| 2.1.4 | Any printable Unicode allowed | ✅ | No character restrictions in check_policy. |
| 2.1.5 | Users can change their password | ✅ | POST /api/v1/auth/password, panel 'Hesabım'. |
| 2.1.6 | Change needs the current password | ✅ | routers/auth.py::change_password (403 without it). |
| 2.1.7 | Checked against breached passwords | ⚠️ | A built-in list of common passwords (passwords._COMMON) plus the e-mail/username rule. A full breach check (Have I Been Pwned range API) sends a hash prefix to a third party: client to decide. |
| 2.1.8 | Strength meter | ✅ | Panel PasswordInput (ui.tsx::passwordStrength) on every new-password field. |
| 2.1.9 | No composition rules | ✅ | Only length and the e-mail/common checks. |
| 2.1.10 | No forced rotation or history | ✅ | None. |
| 2.1.11 | Paste and password managers allowed | ✅ | Standard inputs with autocomplete=current-password/new-password. |
| 2.1.12 | Show the typed password | ✅ | Panel PasswordInput 'Göster/Gizle' (tests/e2e/test_panel.py). |
| 2.2.1 | Anti-automation for credential attacks | ✅ | Failed logins limited per IP and per account in Redis; reset and token guessing limited (tests/test_auth.py). |
| 2.2.2 | E-mail only as a secondary factor | ✅ | A reset e-mail sets a new password; signing in still needs TOTP. |
| 2.2.3 | Notice after credential changes | ✅ | mail.security_notice_mail after password change/reset, 2FA setup, new recovery codes, admin 2FA reset (tests/test_hardening.py). |
| 2.3.1 | Random, expiring initial secrets | ✅ | Invitation links: 256-bit token, 48 h, single use, stored hashed. |
| 2.3.2 | Security keys (FIDO/WebAuthn) | ⚠️ | Not supported; TOTP only. Possible later addition, client to decide. |
| 2.3.3 | Renewal of time-bound authenticators | ➖ | No time-bound authenticators. |
| 2.4.1 | Offline-resistant password storage | ✅ | Argon2id (argon2-cffi defaults, RFC 9106), passwords.py. |
| 2.4.2 | Salt of 32+ bits | ✅ | Argon2 uses a random 16-byte salt per hash. |
| 2.4.3 | PBKDF2 iterations | ➖ | PBKDF2 not used. |
| 2.4.4 | bcrypt work factor | ➖ | bcrypt not used. |
| 2.4.5 | Secret pepper | ⚠️ | No pepper: it would tie every password to SECRET_KEY rotation. Argon2id at 64 MiB makes offline guessing costly; deviation to be accepted by the client. |
| 2.5.1 | No initial secret in clear text | ✅ | Links carry single-use tokens in the URL fragment (never sent to servers or logs); no passwords are e-mailed. |
| 2.5.2 | No hints or secret questions | ✅ | None. |
| 2.5.3 | Recovery does not reveal the password | ✅ | Reset sets a new password only. |
| 2.5.4 | No shared or default accounts | ✅ | The first admin is created explicitly (cli create-admin); no built-in users. |
| 2.5.5 | Notice when a factor changes | ✅ | See V2.2.3. |
| 2.5.6 | Secure recovery | ✅ | Single-use, 30-minute reset link; TOTP still required; all sessions end. |
| 2.5.7 | Identity proofing after losing the second factor | ⚠️ | An admin resets 2FA (team.reset_two_factor, audited, owner notified). Proofing is by the team knowing each other; to be written in the H11 user guide. |
| 2.6.1 | Recovery codes work once | ✅ | tests/test_auth.py::test_recovery_code_works_once. |
| 2.6.2 | Recovery code randomness | ⚠️ | 80 bits from `secrets`, stored as SHA-256. Below the 112-bit bar, but random (not guessable) and rate limited; accepted deviation. |
| 2.6.3 | Not predictable | ✅ | Generated with the secrets module. |
| 2.7.1 | SMS/phone authenticators | ➖ | Not offered. |
| 2.7.2 | Out-of-band code lifetime | ➖ | No out-of-band authenticators. |
| 2.7.3 | Out-of-band single use | ➖ | No out-of-band authenticators. |
| 2.7.4 | Out-of-band channel | ➖ | No out-of-band authenticators. |
| 2.7.5 | Out-of-band code hashed | ➖ | No out-of-band authenticators. |
| 2.7.6 | Out-of-band code randomness | ➖ | No out-of-band authenticators. |
| 2.8.1 | TOTP lifetime | ✅ | 30-second steps, one step of drift (totp.py). |
| 2.8.2 | TOTP keys protected | ⚠️ | Encrypted at rest with a key derived from SECRET_KEY (crypto.SecretBox); no HSM. |
| 2.8.3 | Approved OTP algorithms | ✅ | RFC 6238 TOTP via pyotp. |
| 2.8.4 | TOTP used once | ✅ | users.totp_last_counter blocks reuse (tests/test_auth.py). |
| 2.8.5 | Reused TOTP rejected and logged | ✅ | Rejected; failed second factors are audited (login.2fa_failed). |
| 2.8.6 | Lost OTP device can be revoked | ✅ | Admin 2FA reset ends all sessions at once. |
| 2.8.7 | Biometrics | ➖ | Not used. |
| 2.9.1 | Cryptographic authenticator keys | ➖ | Not used. |
| 2.9.2 | Challenge nonce | ➖ | Not used. |
| 2.9.3 | Cryptographic authenticator algorithms | ➖ | Not used. |
| 2.10.1 | No static intra-service credentials | ⚠️ | Database and SMTP passwords are static secrets from the environment, rotated by procedure (key-rotation.md). |
| 2.10.2 | No default service credentials | ✅ | init-db.sh creates roles with configured passwords; deployed settings refuse local values (config.py). |
| 2.10.3 | Service passwords protected at rest | 🔜 H10 | Environment/secret files on the server, permissions set in H10. |
| 2.10.4 | Secrets outside the code | ✅ | Settings from the environment; gitleaks in CI. |

## V3 Session Management

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 3.1.1 | No session tokens in URLs | ✅ | Cookie only. Preview links (/onizleme/<token>) are signed, expiring capability links, noindex and no-store, not sessions. |
| 3.2.1 | New token at sign-in | ✅ | tests/test_auth.py::test_login_replaces_a_planted_session_cookie; new token when 2FA completes. |
| 3.2.2 | 64+ bits of entropy | ✅ | 256-bit tokens (crypto.new_token). |
| 3.2.3 | Stored in secure cookies | ✅ | __Host- cookie, HttpOnly, Secure, SameSite=Lax (test_session_cookie_flags). |
| 3.2.4 | Approved generation | ✅ | secrets.token_urlsafe. |
| 3.3.1 | Logout and expiry invalidate | ✅ | Server-side revocation (sessions.revoke); tests/test_auth.py::test_logout_ends_the_session. |
| 3.3.2 | Periodic re-authentication | ✅ | 12-hour sessions, 14 days with 'remember me' (config.py). |
| 3.3.3 | End other sessions after password change | ✅ | Done automatically (change_password, reset). |
| 3.3.4 | View and end sessions | ✅ | Panel 'Hesabım': session list, end one or all others (tests/test_auth.py). |
| 3.4.1 | Secure attribute | ✅ | Required in deployed environments (config.py). |
| 3.4.2 | HttpOnly attribute | ✅ | Set (sessions.py). |
| 3.4.3 | SameSite attribute | ✅ | SameSite=Lax plus CSRF token and Origin check. |
| 3.4.4 | __Host- prefix | ✅ | __Host-psikopedi_session when Secure. |
| 3.4.5 | Shared domain path scoping | ➖ | The site has its own host. |
| 3.5.1 | Revoking OAuth grants | ➖ | No OAuth. |
| 3.5.2 | Session tokens, not static API keys | ✅ | No API keys exist. |
| 3.5.3 | Stateless tokens are signed | ✅ | Preview links and comment form tokens are HMAC-signed with an expiry (crypto.py). |
| 3.7.1 | Re-authentication before sensitive actions | ⚠️ | Password change needs the current password; new recovery codes need a TOTP code. Admin actions (roles, invitations) rely on the 2FA session without a step-up. |

## V4 Access Control

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 4.1.1 | Rules enforced server-side | ✅ | See V1.4.1; tests/test_team.py checks every route. |
| 4.1.2 | Policy data not user-controlled | ✅ | Roles live in the database; requests cannot set them (UserUpdate is admin-only). |
| 4.1.3 | Least privilege | ✅ | Author/editor/admin roles (permissions.py); authors only touch their own posts and images. |
| 4.1.5 | Fail securely | ✅ | Dependencies raise before the route runs; unexpected errors return a generic 500. |
| 4.2.1 | IDOR protection | ✅ | Ownership checks with tests: posts, media, previews, sessions, comments (test_team, test_media, test_panel_api, test_auth, test_interaction). |
| 4.2.2 | Anti-CSRF | ✅ | Session-bound CSRF token + Origin/Sec-Fetch-Site check + SameSite (headers.OriginCheckMiddleware, tests/test_auth.py). |
| 4.3.1 | Admin interfaces need MFA | ✅ | 2FA is mandatory for every team account. |
| 4.3.2 | No directory listing or metadata files | ✅ | No listings; media paths validated (test_media_paths_cannot_escape); .git, .env never in the image. |
| 4.3.3 | Step-up for high-value actions | ⚠️ | See V3.7.1. |

## V5 Validation, Sanitization and Encoding

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 5.1.1 | HTTP parameter pollution | ✅ | Typed single-value parameters (FastAPI Query); unknown parameters ignored. |
| 5.1.2 | Mass assignment | ✅ | Each request body is its own Pydantic model; unknown fields are dropped. |
| 5.1.3 | All input validated | ✅ | Pydantic on bodies and parameters, Path patterns for slugs, NUL refused (schemas.Input). |
| 5.1.4 | Structured data against a schema | ✅ | Pydantic models with lengths, enums and patterns; editor JSON walked by content._Renderer with node limits. |
| 5.1.5 | Redirects only to allowed places | ✅ | All redirects are to own paths (tests/test_pentest.py::test_no_redirect_leaves_the_site). |
| 5.2.1 | WYSIWYG HTML sanitized | ✅ | nh3 allow-list (content.sanitize_html). |
| 5.2.2 | Unstructured data limited | ✅ | Length limits on every text field; comment link and duplicate checks (comments.py). |
| 5.2.3 | No SMTP header injection | ✅ | Recipients are validated addresses, subjects fixed; Python's email package builds the message. |
| 5.2.4 | No eval or dynamic code | ✅ | None; Ruff S307 fails CI. |
| 5.2.5 | No template injection | ✅ | Templates are files; user input is only data in them. |
| 5.2.6 | No SSRF | ✅ | The server fetches no user-supplied URLs (only SMTP and Turnstile verification). |
| 5.2.7 | SVG sanitized or refused | ✅ | SVG uploads are refused; only raster images, re-encoded (tests/test_media.py). |
| 5.2.8 | User-supplied template content | ➖ | Users cannot supply templates. |
| 5.3.1 | Context-specific output encoding | ✅ | HTML (Jinja), JSON-LD (seo.json_ld), XML (feeds._x), URLs (urlencode). |
| 5.3.2 | Character set preserved | ✅ | UTF-8 throughout. |
| 5.3.3 | Escaping against XSS | ✅ | Autoescape + strict CSP; tests/test_pentest.py stored XSS tests. |
| 5.3.4 | Parameterized queries | ✅ | SQLAlchemy throughout; Ruff S608. |
| 5.3.5 | Encoding where no parameters exist | ✅ | Full-text search terms go through plainto_tsquery as bound parameters. |
| 5.3.6 | JSON injection | ✅ | JSON built by serializers; JSON-LD escapes <, >, &. |
| 5.3.7 | LDAP injection | ➖ | No LDAP. |
| 5.3.8 | OS command injection | ✅ | No shell commands from the app; Ruff S603/S605. |
| 5.3.9 | File inclusion | ✅ | Templates by fixed names; media paths validated against a strict pattern. |
| 5.3.10 | XML injection | ✅ | No XML input; feeds are escaped output. |
| 5.4.1 | Memory-safe operations | ➖ | Python; image decoding in Pillow (kept current, pixel limits). |
| 5.4.2 | Constant format strings | ✅ | Log calls use constant formats; values are arguments. |
| 5.4.3 | Integer ranges | ✅ | Ids bounded (repository.MAX_ID), page numbers bounded (site.MAX_PAGE). |
| 5.5.1 | Serialized objects protected | ✅ | Only signed tokens (HMAC) are round-tripped. |
| 5.5.2 | Restrictive XML parsers | ✅ | The app parses no XML. |
| 5.5.3 | No unsafe deserialization | ✅ | JSON only. |
| 5.5.4 | JSON.parse in browsers | ✅ | fetch().json() / JSON.parse only. |

## V6 Stored Cryptography

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 6.1.1 | Personal data encrypted at rest | ⚠️ | Readers' personal data is not collected. Team e-mails and names are plain columns; disk encryption is a hosting choice (H10). |
| 6.1.2 | Health data encrypted at rest | ⚠️ | No health records are collected; readers may mention health in comments, which the comment rules discourage and the team moderates. |
| 6.1.3 | Financial data | ➖ | None. |
| 6.2.1 | Crypto fails securely | ✅ | Fernet InvalidToken handled (crypto.SecretBox); no padding oracles exposed. |
| 6.2.2 | Vetted algorithms and libraries | ✅ | cryptography (Fernet), argon2-cffi, hmac/hashlib. |
| 6.2.3 | Secure modes and IVs | ✅ | Fernet: AES-128-CBC with HMAC-SHA256 and random IVs. |
| 6.2.4 | Algorithms replaceable | ✅ | Argon2 parameters re-hash on login (passwords.needs_rehash); Fernet keys derived via HKDF with a purpose label. |
| 6.2.5 | No insecure modes or ciphers | ✅ | None used. |
| 6.2.6 | Nonces not reused | ✅ | Fernet generates a random IV per message; TOTP counters stored. |
| 6.3.1 | Cryptographic random numbers | ✅ | secrets module for every token and code. |
| 6.3.2 | Random GUIDs v4 | ✅ | Media ids are uuid4. |
| 6.4.1 | Secrets management solution | ⚠️ | Environment/secret files; see V1.6.2. |
| 6.4.2 | Key material isolated | ⚠️ | Keys live in the app process memory; no HSM or vault (accepted for this size). |

## V7 Error Handling and Logging

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 7.1.1 | No credentials in logs | ✅ | logs.py redacts tokens, passwords, cookies, Authorization (tests/test_hardening.py). |
| 7.1.2 | No other personal data in logs | ✅ | E-mail addresses redacted, IPs truncated; readers' IPs never stored in the database. |
| 7.1.3 | Security events logged | ✅ | Audit log: logins, failures, 2FA, resets, sessions, roles, content changes (audit.py). |
| 7.1.4 | Enough detail for investigation | ✅ | Audit entries have time (UTC), actor, action, target and details. |
| 7.2.1 | Authentication decisions logged | ✅ | login, login.failed, login.2fa_failed, login.password_only in the audit log. |
| 7.2.2 | Failed access decisions logged | ✅ | Every 403 is logged (main.http_error); test_refused_access_is_logged. |
| 7.3.1 | No log injection | ✅ | Values are kept on one line (logs._one_line); test_values_cannot_forge_log_lines. |
| 7.3.3 | Logs protected | ⚠️ | Audit log is append-only for the app role (tests/test_team.py). Container logs are protected by host access (H10). |
| 7.3.4 | Synchronized time, UTC | ✅ | Database timestamps in UTC (timestamptz); host time sync in H10. |
| 7.4.1 | Generic error messages | ✅ | 500 page and 'Internal Server Error' JSON without details (main.server_error). |
| 7.4.2 | Exceptions handled | ✅ | Domain errors map to 4xx (PostError, ContentError, ImageRejected); Redis outage → 503. |
| 7.4.3 | Last-resort handler | ✅ | main.server_error catches everything else. |

## V8 Data Protection

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 8.1.1 | Sensitive data not cached by servers | ✅ | /api/ answers are no-store; pages cached only when public; previews no-store. |
| 8.1.2 | Temporary copies protected | ✅ | Uploads are processed in memory; no temp files kept. |
| 8.1.3 | Few parameters | ✅ | Hidden form fields: only the signed form token and a honeypot. |
| 8.1.4 | Detect abnormal request volumes | ⚠️ | Per-IP/per-account limits refuse excess; alerting on them belongs to H10 monitoring. |
| 8.2.1 | Anti-caching headers | ✅ | Cache-Control: no-store on /api/ and private pages (headers.py). |
| 8.2.2 | No sensitive data in browser storage | ✅ | localStorage holds a random like id and the comment nickname only; the panel stores nothing. |
| 8.2.3 | Client data cleared after logout | ✅ | The panel keeps session data in memory and reloads to the sign-in screen. |
| 8.3.1 | Sensitive data in bodies, not query strings | ✅ | Credentials in JSON bodies; e-mail tokens in URL fragments. |
| 8.3.2 | Remove or export own data | ⚠️ | Readers: comment removal on request (/gizlilik). Team: admin suspends/removes accounts; no self-service export. |
| 8.3.3 | Clear language about data use | ✅ | /gizlilik draft (default_pages.py), linked in the footer. |
| 8.3.4 | Sensitive data identified, policy in place | ✅ | threat-model.md 'Data'; /gizlilik. |
| 8.3.5 | Audit access to regulated data | ➖ | No regulated personal data is kept. |
| 8.3.6 | Overwrite secrets in memory | ➖ | Not controllable in Python; secrets are short-lived in request scope. |
| 8.3.7 | Approved encryption | ✅ | Fernet for TOTP secrets. |
| 8.3.8 | Retention | ✅ | Ended sessions and spent links deleted after 7 days (cleanup.py); rejected comments deleted at once; audit log kept (decision in DECISIONS.md). |

## V9 Communication

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 9.1.1 | TLS for all clients | 🔜 H10 | Caddy with automatic certificates in H10; app already sends HSTS and upgrade-insecure-requests. |
| 9.1.2 | Strong cipher suites | 🔜 H10 | Caddy defaults; checked with SSL Labs (H9/H10 acceptance). |
| 9.1.3 | TLS 1.2+ only | 🔜 H10 | Caddy defaults. |
| 9.2.1 | Trusted certificates for outbound | ✅ | SMTP STARTTLS with the default context (certificate and host verified); Turnstile over HTTPS. |
| 9.2.2 | TLS for all connections | ⚠️ | Outbound yes; database and Redis on the private Docker network (see V1.9.1). |
| 9.2.3 | External connections authenticated | ✅ | SMTP login over TLS; Turnstile with the secret key. |
| 9.2.4 | Revocation checking (OCSP stapling) | 🔜 H10 | Caddy staples OCSP by default. |

## V10 Malicious Code

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 10.2.1 | No phone-home or data collection | ✅ | No third-party scripts; pages load nothing from other hosts (tests/test_site.py). |
| 10.2.2 | No excessive permissions | ✅ | Permissions-Policy disables camera, microphone, location, payment, USB and more. |
| 10.3.1 | Auto-update channel | ➖ | No auto-update. |
| 10.3.2 | Integrity protection | ✅ | All code self-hosted under CSP 'self'; dependency hashes in the lock files. Turnstile's script cannot carry SRI (Cloudflare updates it). |
| 10.3.3 | Subdomain takeover | 🔜 H10 | DNS records reviewed in H10. |

## V11 Business Logic

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 11.1.1 | Steps in order | ✅ | Second factor needs the first (ticket in Redis); a password-only session can do nothing else. |
| 11.1.2 | Realistic human timing | ✅ | Comment forms sent within 3 s are refused (signed form token). |
| 11.1.3 | Limits per business action | ✅ | Likes, comments, uploads, resets, reads limited per IP/account. |
| 11.1.4 | Anti-automation against bulk use | ✅ | Rate limits; Turnstile on comments in deployed sites. |
| 11.1.5 | Business risk limits | ✅ | Pre-moderated comments, publishing checklist, featured list limit. |
| 11.1.6 | No TOCTOU races | ✅ | Row locks (with_for_update), revision conflict 409, advisory lock for scheduled publishing. |
| 11.1.7 | Monitor unusual activity | 🔜 H10 | Audit log and logs exist; monitoring in H10. |
| 11.1.8 | Configurable alerts | 🔜 H10 | H10 monitoring. |

## V12 Files and Resources

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 12.1.1 | No huge files | ✅ | 10 MB uploads, 40 MP pixel limit, 1 MB request bodies (main.MAX_BODY_BYTES). |
| 12.1.2 | Compressed files | ➖ | Archives are not accepted. |
| 12.1.3 | Per-user quota | ⚠️ | 60 uploads per member per hour; no total storage quota (team-only uploads). |
| 12.2.1 | Type checked by content | ✅ | Pillow decodes and re-encodes; the extension and declared type are not trusted. |
| 12.3.1 | No user file names on the filesystem | ✅ | Stored under a random id; the name is only slugified for the download name. |
| 12.3.2 | File names cannot reach other files | ✅ | Same as V12.3.1; served paths validated. |
| 12.3.3 | No remote file execution via names | ✅ | Same as V12.3.1. |
| 12.3.4 | No reflective file download | ✅ | Fixed content types; nosniff; API JSON sent as an attachment. |
| 12.3.5 | No commands with file metadata | ✅ | No shell use. |
| 12.3.6 | No untrusted includes | ✅ | No remote code or includes. |
| 12.4.1 | Uploads outside the web root | ✅ | Media volume served by a route, never executed (storage.py). |
| 12.4.2 | Antivirus scanning | ⚠️ | Not done; every upload is decoded and re-encoded, which drops any embedded payload. Accepted deviation. |
| 12.5.1 | Only intended file types served | ✅ | Static files are the built assets; media types allow-listed (webp, jpg, png). |
| 12.5.2 | Uploads never run as HTML/JS | ✅ | Media CSP sandbox + nosniff + image types only. |
| 12.6.1 | Outbound allow list | ✅ | Outbound: SMTP host and Turnstile only; no user-controlled destinations. |

## V13 API and Web Service

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 13.1.1 | Same parsers everywhere | ✅ | One JSON parser (FastAPI/Pydantic). |
| 13.1.3 | No secrets in API URLs | ✅ | Tokens in bodies or fragments; preview capability links are the documented exception (V3.1.1). |
| 13.1.4 | Authorization at route and data level | ✅ | Route permission plus ownership checks in the handler. |
| 13.1.5 | Unexpected content types refused | ✅ | FastAPI strict content type: JSON bodies need application/json. |
| 13.2.1 | Only intended methods | ✅ | Each route declares its methods; others get 405; no CORS. |
| 13.2.2 | Schema validation | ✅ | Pydantic models on every JSON body. |
| 13.2.3 | CSRF for cookie-based APIs | ✅ | See V4.2.2. |
| 13.2.5 | Content-Type checked | ✅ | See V13.1.5. |
| 13.2.6 | Messages protected in transit | 🔜 H10 | TLS in H10. |
| 13.3.1 | XML schema validation | ➖ | No SOAP/XML APIs. |
| 13.3.2 | WS-Security | ➖ | No SOAP. |
| 13.4.1 | GraphQL limits | ➖ | No GraphQL. |
| 13.4.2 | GraphQL authorization | ➖ | No GraphQL. |

## V14 Configuration

| Id | Topic | Status | Evidence |
|---|---|---|---|
| 14.1.1 | Secure, repeatable build | ✅ | Docker build in CI from locked, hashed dependencies (requirements.txt, package-lock.json). |
| 14.1.2 | Compiler hardening flags | ➖ | No compiled code of our own. |
| 14.1.3 | Server hardened | ⚠️ | uvicorn without Server header, keep-alive 5 s, statement timeouts. Reverse proxy hardening in H10. |
| 14.1.4 | Automated re-deploy | ✅ | compose.yaml builds and starts everything; migrations run as a one-shot service. |
| 14.2.1 | Components up to date | ✅ | Dependabot weekly; pip-audit, npm audit, Trivy fail CI on known issues. |
| 14.2.2 | Unneeded features removed | ✅ | API docs off when deployed; sample data refused in production; no debug mode. |
| 14.2.3 | External assets with SRI | ✅ | No external assets: fonts and scripts are self-hosted. |
| 14.2.4 | Trusted repositories | ✅ | PyPI and npm with hashes / lock file; Docker images pinned. |
| 14.2.5 | SBOM | ✅ | CycloneDX SBOM of the image as a CI artifact. |
| 14.2.6 | Third-party code sandboxed | ⚠️ | Pillow runs in-process with pixel and size limits; no further sandbox. |
| 14.3.2 | Debug modes off | ✅ | No debug; uvicorn without --reload in the image. |
| 14.3.3 | No version details in responses | ✅ | No Server header; OpenAPI (with versions) off when deployed. |
| 14.4.1 | Content-Type with charset | ✅ | Every response; text types with charset=utf-8. |
| 14.4.2 | API answers as attachments | ✅ | Content-Disposition: attachment on /api/ JSON. |
| 14.4.3 | Content Security Policy | ✅ | Strict CSP with per-response nonce, no unsafe-inline (headers.py, test_hardening.py). |
| 14.4.4 | nosniff everywhere | ✅ | STATIC_HEADERS. |
| 14.4.5 | HSTS | ✅ | max-age 1 year, includeSubDomains (preload optional) when ENABLE_HSTS; required in production. |
| 14.4.6 | Referrer-Policy | ✅ | strict-origin-when-cross-origin. |
| 14.4.7 | Not framed by other sites | ✅ | frame-ancestors 'self' (site) / 'none' (panel, API), X-Frame-Options. |
| 14.5.1 | Only used HTTP methods | ✅ | See V13.2.1. |
| 14.5.2 | Origin not used for authentication | ✅ | The Origin check only refuses cross-site requests; authentication is the session plus CSRF token. |
| 14.5.3 | Strict CORS | ✅ | No CORS headers are sent: other origins cannot read responses. |
| 14.5.4 | Proxy headers trusted only from the proxy | ✅ | uvicorn --proxy-headers with FORWARDED_ALLOW_IPS; tests/test_pentest.py spoofing test. |
