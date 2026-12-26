"""freehire.me: a free tech-job aggregator with a public JSON API (no key).

Search results carry the full description, so no per-job follow-up request is needed.
Endpoint and param names come from the repo's freehire skill; parsing is deliberately
tolerant because the live schema can't be verified offline. Run
`python -m jobpulse check --sources` to confirm it works on your machine.
"""

from __future__ import annotations

import logging
import math
import time
from datetime import datetime

from ..models import Job, parse_dt, utcnow
from .base import Source, http_get, infer_remote, make_session

log = logging.getLogger("jobpulse.sources.freehire")


def _first(d: dict, *keys, default=None):
    for key in keys:
        value = d.get(key)
        if value not in (None, "", []):
            return value
    return default


def extract_results(data) -> list[dict]:
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("results", "jobs", "data", "items"):
            if isinstance(data.get(key), list):
                return [r for r in data[key] if isinstance(r, dict)]
    return []


def parse_result(r: dict, base_url: str) -> Job | None:
    ident = _first(r, "id", "public_slug", "slug")
    title = _first(r, "title", "name")
    if not ident or not title:
        return None
    company = _first(r, "company", "company_name", default="")
    if isinstance(company, dict):
        company = company.get("name", "")
    location = _first(r, "location", default="")
    if isinstance(location, list):
        location = ", ".join(str(x) for x in location)
    mode = str(_first(r, "work_mode", "workMode", default="")).lower()
    remote = True if mode == "remote" else infer_remote(str(location), str(title))
    return Job(
        source="freehire",
        external_id=str(ident),
        title=str(title),
        company=str(company or "Unknown"),
        url=_first(r, "url", default=f"{base_url.rstrip('/')}/jobs/{ident}"),
        location=str(location or ""),
        remote=remote,
        description=str(_first(r, "description", default="") or ""),
        posted_at=parse_dt(_first(r, "date", "posted_at", "published_at")),
        extra={"seniority": str(_first(r, "seniority", default="")),
               "region": str(_first(r, "region", "regions", default="")),
               "country": str(_first(r, "country", "country_code", "countries", default=""))},
    )


class FreehireSource(Source):
    name = "freehire"

    def __init__(self, cfg: dict, session=None):
        self.cfg = cfg
        self.session = session or make_session()

    def _days(self, since: datetime | None) -> int:
        default = int(self.cfg.get("job_age_days", 3))
        if since is None:
            return default
        gap_days = math.ceil((utcnow() - since).total_seconds() / 86400)
        return max(1, min(14, max(gap_days, 1)))

    def fetch(self, since=None) -> list[Job]:
        base = self.cfg.get("base_url", "https://freehire.me").rstrip("/")
        found: dict[str, Job] = {}
        for search in self.cfg.get("searches", []):
            params = {
                "limit": self.cfg.get("limit", 25),
                "page": 1,
                "posted_within_days": self._days(since),
                **search,
            }
            data = http_get(self.session, f"{base}/api/v1/agent/jobs/search", params=params, as_json=True)
            for raw in extract_results(data):
                job = parse_result(raw, base)
                if job:
                    found.setdefault(job.external_id, job)
            time.sleep(float(self.cfg.get("request_delay_seconds", 1)))
        return list(found.values())
