"""v260 B5: drop yfinance's two noisy log shapes, nothing else.

The 1m fallback's misses are logged once, at INFO, by ``data._log_yf_miss``;
yfinance's own ERROR lines for the same miss buried real errors. The filter
drops exactly two shapes: any message containing "possibly delisted" (the
per-ticker line and the per-error summary line) and the failed-downloads
header, which begins with a newline ("\\n1 Failed download:"). Every other
record, rate limits included, passes.
"""
import logging

_DELISTED = "possibly delisted"
_SUMMARY = "Failed download"


class YfNoiseFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except (TypeError, ValueError):
            return True
        return not (_DELISTED in msg or (msg.startswith("\n") and _SUMMARY in msg))


def install_yf_noise_filter() -> None:
    logger = logging.getLogger("yfinance")
    if not any(isinstance(f, YfNoiseFilter) for f in logger.filters):
        logger.addFilter(YfNoiseFilter())
