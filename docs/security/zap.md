# OWASP ZAP baseline scan

CI's `docker` job runs the ZAP baseline scan (spider plus passive rules, image `zaproxy/zap-stable:2.17.0`) against the full compose stack and keeps the HTML and JSON reports as the `zap` artifact. `scripts/zap_check.py` reads the JSON report: any **medium or high** finding fails the job, and so does any **low** finding without a recorded reason in its `ACCEPTED` list. Informational findings are printed only.

PLAN.md H9 asks for the scan against staging; until staging exists (H10) it runs against the stack CI builds, which serves the same code and headers except TLS/HSTS. Run it again against staging and production once they exist.

## Results (2026-11-29, local run against `docker compose up web worker`)

No high or medium findings. 63 rules passed.

| Id | Finding | Risk | Decision |
|---|---|---|---|
| 10055 | CSP: Notices (`report-uri` is deprecated) | Low | Accepted. `report-uri` stays next to `report-to`: Firefox sends violation reports only to `report-uri`. |
| 90004 | Cross-Origin-Embedder-Policy missing | Low | Accepted. The YouTube player and Cloudflare Turnstile frames do not send COEP, so `require-corp`/`credentialless` would break them; the site loads no cross-origin subresources otherwise (CSP `'self'`). |
| 10096 | Timestamp disclosure | Low | Accepted. The number is the issue time inside the signed comment form token (the "sent too fast" check), not a server detail. |
| 10109 | Modern web application | Info | — |
| 10049 | Storable / non-storable content | Info | Pages are cacheable on purpose (D24); `/rastgele` is `no-store`. |

Fixed because of the scan:
- `/media/` files were `Cross-Origin-Resource-Policy: same-site`; now `cross-origin` like `/og/`, so feed readers can show post images (90004 on media).
- The scan image was out of date (10116); pinned to 2.17.0.

## Running it locally

```bash
docker compose up -d --build --wait web worker
mkdir -p zap
docker run --rm -v "$(pwd -W)/zap:/zap/wrk:rw" zaproxy/zap-stable:2.17.0 \
  zap-baseline.py -t http://host.docker.internal:8000 -j -J report.json -I
python scripts/zap_check.py zap/report.json
```

(`pwd -W` is for Git Bash on Windows; on Linux use `$PWD` and `--network host` with `http://localhost:8000`.) Do not commit `zap/`.
