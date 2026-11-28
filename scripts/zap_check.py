"""Read an OWASP ZAP JSON report and fail on findings that are not accepted (PLAN.md H9).

    python scripts/zap_check.py zap-report.json

High and medium findings always fail. Low findings fail unless they are listed
in ACCEPTED below with the reason they do not apply; informational ones are
only printed. Keep the reasons in step with docs/security/zap.md.
"""

import json
import sys

RISK = {"0": "info", "1": "low", "2": "medium", "3": "high"}

# ZAP plugin id -> why the finding is accepted. Low risk only; never add medium or high here.
ACCEPTED: dict[str, str] = {
    "10055": "the CSP keeps report-uri next to report-to on purpose: Firefox sends reports only to report-uri",
    "90004": "no Cross-Origin-Embedder-Policy: the YouTube player and Cloudflare Turnstile frames do not send one, "
    "so COEP would break them; the site loads no cross-origin subresources otherwise (CSP 'self')",
    "10096": "the number is the issue time inside the signed comment form token (a bot-check), not a server detail",
}


def main(path: str) -> int:
    with open(path, encoding="utf-8") as f:
        report = json.load(f)
    failed = False
    for site in report.get("site", []):
        for alert in site.get("alerts", []):
            risk = RISK.get(str(alert.get("riskcode")), "?")
            pid = str(alert.get("pluginid"))
            urls = sorted({i.get("uri", "") for i in alert.get("instances", [])})[:3]
            label = f"[{risk}] {pid} {alert.get('name')} ({alert.get('count', len(urls))}x) e.g. {', '.join(urls)}"
            if risk in ("medium", "high", "?") or (risk == "low" and pid not in ACCEPTED):
                print(f"FAIL {label}")
                failed = True
            elif risk == "low":
                print(f"ok   {label}: {ACCEPTED[pid]}")
            else:
                print(f"info {label}")
    print("ZAP: findings need attention" if failed else "ZAP: nothing above the accepted level")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
