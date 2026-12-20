"""v270 trend detection audit: hindsight truths, detector adapters and the
staged scoring of the general (SPY daily) and intraday (SPY 15-minute) trend
detectors.

Research tooling only -- no live module imports this package. Every stage reads
no bar dated after END (2023-12-31): 2024-2025 is VALIDATION and 2026 the
holdout. See docs/superpowers/specs/implemented/2026-12-10-v270-trend-detection-audit-design.md.
"""
from datetime import date

from swingbot.core.backtesting.instrument import stats as _stats

END = date(2023, 12, 31)
GENERAL_START = date(1993, 12, 13)
INTRADAY_START = date(2016, 1, 4)
SEED = _stats.WEEK_BOOTSTRAP_SEED
RESAMPLES = 10_000
