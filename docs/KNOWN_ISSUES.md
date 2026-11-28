# Known issues

Status labels: **Verified** (reproduced or measured here), **Suspected** (from reading code or a single observation), **Environment** (this machine, not the code).

## Bugs

- **K1 — Restoring a revision that shows a deleted image returns 500.** Verified with a temporary probe test (removed afterwards): post with a library image → save without it (new revision) → delete the image (allowed, current content no longer uses it) → restore the old revision → `posts.restore_revision` calls `render()`, which raises `PostError` ("a picture in the text is not in the media library"); `routers/admin.py::restore_revision` does not catch it, so the request fails with 500. Fix idea: catch `posts.PostError` in the router and return 422 (like `update_post`), and/or check revisions in `media.usage`. Not fixed (the handoff task forbade code changes).
- **K3 — One unexplained test error.** Once, the full suite reported `295 passed, 1 error`. Two immediate reruns were clean (296 passed). The error output was not captured, so the test and cause are unknown. If it recurs, run with `-rE` and keep the output. Suspected areas: timing-dependent tests (`test_unknown_email_takes_as_long_as_a_wrong_password` is a failure, not an error, so less likely), DB/Redis connection hiccups during fixture setup.
- **K4 — Scheduled posts are not re-checked.** The checklist runs at `schedule`; an editor can edit a scheduled post afterwards (e.g. clear the excerpt) and the worker still publishes it. Suspected/by design so far; decide whether `publish_due` should skip and flag failing posts.
- **K5 — Editing a legacy HTML post in the panel converts it to editor JSON.** Formatting Tiptap does not know is dropped; `<img>` without a library id is dropped on parse. The panel shows a banner. Only the 8 sample/imported posts are legacy.
- **K6 — Orphaned files possible.** `media.store_upload` writes files before the DB commit; if the commit fails, the files stay in `MEDIA_ROOT`. Suspected, rare.

## Security gaps (accepted for now)

- **K9 — First 2FA enrolment.** Whoever first signs in with the password of an account that has not set up 2FA can enrol their own authenticator. Mitigation: invitees set up 2FA right after accepting; `create-admin` users should sign in immediately.
- **K10 — Password-reset timing.** Responses are identical in content; the known-address path does DB writes, the unknown path does not. Not timing-tested (the login path is).
- **K11 — Preview links cannot be revoked one by one** (only by rotating `SECRET_KEY`).
- Public frontend still loads GSAP, DOMPurify and Google Fonts from CDNs (H6/H9 remove them); CSP still allows those hosts and `img-src https:`.

## Environment quirks (this Windows machine)

- **K2 — Docker Desktop networking caps throughput** at about 44 requests/s at 100 concurrent connections, even for `/api/health` (no DB). At concurrency 10 it is ~150 rps. Measure performance on staging (H10), not here.
- `localhost` for Postgres/Redis tries IPv6 first and hangs: use `127.0.0.1` (the `.env.example` does).
- The test suite takes ~130 s here (it took ~55 s earlier in the day; the same code was equally slow, so the machine, not the code).
- Bash tool heredocs with many quotes sometimes fail ("unexpected EOF"); write scripts to the scratchpad instead. Python `write_text` on Windows writes CRLF: pass `newline="\n"` for `.sh` files and the Dockerfile (`.gitattributes` keeps them LF in the repo).
- `ruff format --check . | tail -1` hides failures in an `&&` chain; this let two unformatted files into commits (fixed by follow-up commits). Run it without a pipe.
- The built-in browser's automated typing does not trigger Tiptap input rules (`## ` → heading). Playwright e2e uses the toolbar select. Whether real typing triggers them: unverified.
- Screenshots from the built-in browser are cropped/scaled relative to the page (viewport 1024 px); measure layout with JS before concluding something is misplaced.

## Unsuccessful or abandoned attempts

- The first route-coverage test (`test_every_api_route_is_covered_by_an_access_test`) iterated `app.routes` and silently checked nothing in FastAPI 0.165 (included routers are `_IncludedRouter` objects). Replaced by OpenAPI-based discovery with a minimum-count guard, plus `test_every_private_route_refuses_requests_without_a_session`.
- First preview iframe attempt was blank: the site's own `X-Frame-Options: DENY`/`frame-ancestors 'none'`. Fixed by allowing same-origin framing for public pages only.
- A Tiptap toolbar component defined inside render made clicks get lost; moved to module level with `onMouseDown` preventDefault.
- The panel's `session-lost` event looped forever when signed out (the session check itself dispatched it). Fixed in `api.ts`/`session.tsx`.
- Opening a post showed "unsaved changes": `editor.setEditable()` emits an update by default; now `setEditable(editable, false)`.
