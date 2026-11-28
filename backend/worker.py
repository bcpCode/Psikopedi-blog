"""Background worker: publishes scheduled posts when their time comes, and cleans up.

    python -m backend.worker

Runs a check every 30 seconds. Several workers can run at once: a
PostgreSQL advisory lock lets only one of them publish in a given round.
Every publication goes into the audit log with no actor (the system).
Once an hour it also deletes ended sessions and spent e-mail links (cleanup.py).

After each successful round it touches a heartbeat file; the container's
health check fails when the file is older than three rounds.
"""

import logging
import os
import signal
import sys
import threading
import time
from pathlib import Path

from . import audit, cleanup, logs, publishing
from .config import get_settings
from .database import ensure_schema_is_current, make_engine, make_session_factory

INTERVAL_SECONDS = 30
CLEANUP_SECONDS = 3600
HEARTBEAT = Path(os.environ.get("WORKER_HEARTBEAT_FILE", "/tmp/psikopedi-worker-heartbeat"))  # noqa: S108
log = logging.getLogger("psikopedi.worker")


def run_once(session_factory) -> int:
    with session_factory() as db:
        published = publishing.publish_due(db)
        for post in published:
            audit.record(db, "post.published_on_schedule", target_type="post", target_id=post.id, slug=post.slug)
            log.info("published %s (scheduled for %s)", post.slug, post.published_at)
        db.commit()
        return len(published)


def clean_up(session_factory) -> dict[str, int]:
    with session_factory() as db:
        counts = cleanup.purge(db)
        db.commit()
    if any(counts.values()):
        log.info("cleaned up %s", counts)
    return counts


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logs.install()
    settings = get_settings()
    engine = make_engine(settings.database_url)
    ensure_schema_is_current(engine)
    session_factory = make_session_factory(engine)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    log.info("worker started, checking every %ss", INTERVAL_SECONDS)
    last_cleanup = 0.0
    while not stop.is_set():
        try:
            run_once(session_factory)
            if time.monotonic() - last_cleanup >= CLEANUP_SECONDS:
                clean_up(session_factory)
                last_cleanup = time.monotonic()
            HEARTBEAT.touch()
        except Exception:
            # One failed round (database restarting, say) must not stop the worker.
            log.exception("worker round failed; retrying next round")
        stop.wait(INTERVAL_SECONDS)
    engine.dispose()
    log.info("worker stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
