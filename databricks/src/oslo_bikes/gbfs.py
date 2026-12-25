"""Poll the Entur GBFS feeds and write each response to a landing folder.

Plain Python on purpose: it runs in a Databricks notebook, on a laptop
(fallback uploader) and inside the dashboard.
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path

import requests

from oslo_bikes.config import FEEDS

logger = logging.getLogger(__name__)

BASE_URL = "https://api.entur.io/mobility/v2/gbfs/v2/oslobysykkel"
DEFAULT_CLIENT_NAME = "portfolio-oslobikeanalytics"


def client_name() -> str:
    """Entur asks every client to identify itself as `company-application`."""
    return os.getenv("ET_CLIENT_NAME", DEFAULT_CLIENT_NAME)


def fetch_feed(feed: str, *, session=None, timeout: int = 15, retries: int = 3) -> str:
    """Return the raw JSON text of one feed, retrying transient failures."""
    url = f"{BASE_URL}/{feed}"
    http = session or requests
    for attempt in range(1, retries + 1):
        try:
            response = http.get(url, headers={"ET-Client-Name": client_name()}, timeout=timeout)
            response.raise_for_status()
            response.encoding = "utf-8"
            body = response.text
            json.loads(body)  # fail here rather than land a truncated file
            return body
        except (requests.RequestException, ValueError) as exc:
            if attempt == retries:
                raise
            logger.warning("Fetch of %s failed (attempt %d): %s", feed, attempt, exc)
            time.sleep(2**attempt)
    raise ValueError("retries must be at least 1")


def landing_file_name(feed: str, fetched_at: datetime) -> str:
    """Relative path `<feed>/YYYY/MM/DD/<timestamp>-<random>-<feed>.json`."""
    stamp = fetched_at.strftime("%Y%m%dT%H%M%S%fZ")
    # The suffix keeps names unique when two fetches land in the same clock tick.
    return f"{feed}/{fetched_at:%Y/%m/%d}/{stamp}-{uuid.uuid4().hex[:6]}-{feed}.json"


def write_to_directory(root: str) -> Callable[[str, str], None]:
    def write(relative_path: str, body: str) -> None:
        target = Path(root) / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")

    return write


def poll(
    write: Callable[[str, str], None],
    *,
    polls: int = 1,
    interval_seconds: int = 60,
    feeds: Iterable[str] = FEEDS,
    fetch: Callable[[str], str] = fetch_feed,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Fetch status `polls` times (station metadata once) and write each response.

    Returns the number of files written.
    """
    feeds = tuple(feeds)
    written = 0
    for index in range(polls):
        for feed in feeds:
            if feed == "station_information" and index > 0:
                continue
            body = fetch(feed)
            write(landing_file_name(feed, datetime.now(timezone.utc)), body)
            written += 1
        if index < polls - 1:
            sleep(interval_seconds)
    return written
