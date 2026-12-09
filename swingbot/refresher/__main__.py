"""v201: `python -m swingbot.refresher` -- the refresher compose service's entry point.
Logs go to `logs/refresher.log` and the console."""
import signal
import threading

from swingbot import config
from swingbot.core.analytics import prebuilt_views
from swingbot.core.infra.event_handlers import install_event_handlers
from swingbot.core.infra.logsetup import configure_logging
from swingbot.refresher import loop, snapshot_job


def main() -> int:
    # v261: logs/refresher.log (5 MB x 3) for the admin Logs page, the console
    # handler docker logs reads, and the error/ratelimit event handlers.
    configure_logging(config.REFRESHER_LOG_FILE, config.LOG_LEVEL,
                      max_bytes=5_000_000, backups=3)
    install_event_handlers()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, lambda *_: config.reload())
    prebuilt_views.share_trades_across_builds()  # v250 V250-22: one trades parse per unchanged pass
    job = snapshot_job.worker()  # refresher process only, never the admin or bot containers
    job.start()
    try:
        loop.run_forever(stop)
    finally:
        job.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
