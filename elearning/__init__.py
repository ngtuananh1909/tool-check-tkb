"""TDTU eLearning crawler package."""

from elearning.crawler import (
    DeadlineCrawlResult,
    PlaywrightElearningCrawler,
    compute_crawl_window,
)
from elearning.exceptions import (
    ElearningAuthError,
    ElearningCrawlError,
    ElearningError,
)
from elearning.ical_crawler import (
    IcalElearningCrawler,
    compute_ical_window,
)

__all__ = [
    "DeadlineCrawlResult",
    "ElearningAuthError",
    "ElearningCrawlError",
    "ElearningError",
    "IcalElearningCrawler",
    "PlaywrightElearningCrawler",
    "compute_crawl_window",
    "compute_ical_window",
]
