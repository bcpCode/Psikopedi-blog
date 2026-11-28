# Rotating keys and passwords

Every secret the site uses, what depends on it, and how to replace it. Rotate at once when a secret may have leaked (a laptop lost, a person leaving the team who had server access, a secret pasted somewhere), and otherwise once a year. Secrets live only in the server's environment / secret files (never in the repository; CI runs gitleaks).

After any rotation: restart `web` and `worker`, check `/api/health`, sign in to the panel, and write a short note in the operations log (who, when, why).

## `SECRET_KEY`

Used for (each through its own HKDF-derived key, `crypto._derive`): CSRF tokens, encryption of TOTP secrets, preview links, comment form tokens, the keyed hashes of rate-limit keys and of readers' like ids.

Effect of a new value:
- Every team member is signed out and must **set up 2FA again** at the next sign-in (their TOTP secrets can no longer be decrypted; the app treats them as unset). Recovery codes stay valid for that set-up.
- Preview links already shared stop working (create new ones).
- Open comment forms are refused once; readers reload the page.
- Like hashes change, so a reader could like a post a second time. Counts stay.

Steps:
1. Generate: `python -c "import secrets; print(secrets.token_urlsafe(48))"` (at least 32 characters; must not contain "local").
2. Tell the team that they will need their phone to set up 2FA again.
3. Replace `SECRET_KEY` in the environment, restart `web` and `worker`.
4. `python -m backend.cli revoke-sessions --all` (already implied, but makes it explicit in the audit trail).

## Database passwords (`APP_DB_PASSWORD`, `MIGRATOR_PASSWORD`)

1. As the database superuser: `ALTER ROLE psikopedi_app PASSWORD '<new>';` (and/or `psikopedi_migrator`).
2. Update `DATABASE_URL` / `MIGRATION_DATABASE_URL` (or the compose variables) and restart `web`, `worker`.
No user-visible effect.

## Redis password (deployed compose, H10)

Change `requirepass` and `REDIS_URL` together and restart Redis, `web`, `worker`. Rate-limit counters and pending two-step logins are lost (people signing in at that moment start again).

## SMTP credentials (`SMTP_USERNAME`, `SMTP_PASSWORD`)

Create the new credential at the mail provider, update the environment, restart `web`, send a test invitation or reset to yourself, then delete the old credential.

## Cloudflare Turnstile keys

Rotate the secret key in the Cloudflare dashboard, update `TURNSTILE_SECRET_KEY` (and `TURNSTILE_SITE_KEY` if it changed), restart `web`. Comment forms open at that moment may be refused once.

## Team accounts

- Someone leaves: an admin suspends the account (Ekip → Askıya al): all their sessions end at once. Change any shared secret they knew (above).
- A lost phone: an admin resets their 2FA (Ekip → 2FA sıfırla); the member is notified by e-mail and sets it up again.
- A suspected password leak: the member changes the password (all other sessions end) or an admin suspends the account until it is changed.

## Audit

Each rotation that touches accounts shows in the audit log (sessions revoked, 2FA reset, password changed). Secret changes on the server are outside the app: record them in the operations log kept with the hosting documentation (H10).
