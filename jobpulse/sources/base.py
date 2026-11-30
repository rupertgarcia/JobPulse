from __future__ import annotations

import logging
import re
import time

import requests

from ..models import Job

log = logging.getLogger("jobpulse.sources")

USER_AGENT = "Mozilla/5.0 (compatible; JobPulse/0.1; personal job-alert tool)"


class SourceError(Exception):
    """A source failed this cycle (the pipeline logs it and moves on)."""


class RateLimited(SourceError):
    """HTTP 429: stop hitting this source until the next cycle."""


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    })
    return session


def http_get(session: requests.Session, url: str, *, params: dict | None = None,
             timeout: int = 20, retries: int = 2, backoff: float = 2.0, as_json: bool = False):
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, params=params, timeout=timeout)
        except requests.RequestException as exc:
            last = exc
            time.sleep(backoff * (attempt + 1))
            continue
        if resp.status_code == 429:
            raise RateLimited(f"rate limited (429) by {url}")
        if resp.status_code >= 500:
            last = SourceError(f"{resp.status_code} from {url}")
            time.sleep(backoff * (attempt + 1))
            continue
        if resp.status_code >= 400:
            raise SourceError(f"{resp.status_code} from {url}")
        return resp.json() if as_json else resp.text
    raise SourceError(f"request failed for {url}: {last}")


_REMOTE_WORDS = re.compile(r"\b(remote|work from home|wfh|anywhere)\b", re.I)


def infer_remote(*texts: str | None) -> bool | None:
    """True when any text says remote; None (unknown) otherwise. Never guesses False."""
    return True if any(t and _REMOTE_WORDS.search(t) for t in texts) else None


class Source:
    """A place jobs come from. Subclasses implement fetch() and optionally enrich()."""

    name = "base"
    needs_enrich = False

    def fetch(self, since=None) -> list[Job]:  # since: datetime of last good run, or None
        raise NotImplementedError

    def enrich(self, jobs: list[Job]) -> list[Job]:
        """Fill in details (e.g. descriptions). Return only jobs that were fully enriched."""
        return jobs
