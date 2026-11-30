"""JobStreet Philippines (a SEEK site).

Search uses the site's own JSON search endpoint; descriptions come from the job page.
The endpoint, its parameters and the response field names could NOT be checked against
the live site when this was written, so parsing accepts both camelCase and snake_case
keys and every URL/param is configurable in config.yaml. If it fails, run
`python -m jobpulse check --sources` and send me the error.
"""

from __future__ import annotations

import logging
import math
import time

from bs4 import BeautifulSoup

from ..models import Job, parse_dt, utcnow
from .base import RateLimited, Source, SourceError, http_get, infer_remote, make_session

log = logging.getLogger("jobpulse.sources.jobstreet")


def _first(d: dict, *keys, default=None):
    for key in keys:
        value = d.get(key)
        if value not in (None, "", []):
            return value
    return default


def _labels(value) -> list[str]:
    """Normalize ['Makati'], [{'label': 'Makati'}] or {'displayText': 'Hybrid'} into strings."""
    if value is None:
        return []
    if isinstance(value, (str, int, float)):
        return [str(value)]
    if isinstance(value, dict):
        value = [value]
    out = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, dict):
            text = _first(item, "label", "displayText", "name", "description", default="")
            if text:
                out.append(str(text))
        elif item:
            out.append(str(item))
    return out


def extract_results(data) -> list[dict]:
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("data", "jobs", "results"):
            if isinstance(data.get(key), list):
                return [r for r in data[key] if isinstance(r, dict)]
    return []


def parse_result(r: dict, base_url: str) -> Job | None:
    ident = _first(r, "id", "jobId", "job_id")
    title = _first(r, "title", "jobTitle", "job_title")
    if not ident or not title:
        return None
    company = _first(r, "companyName", "company_name", "advertiser_name", default="")
    if not company and isinstance(r.get("advertiser"), dict):
        company = _first(r["advertiser"], "description", "name", default="")
    locations = _labels(_first(r, "locations", "location", default=[]))
    arrangement = _labels(_first(r, "workArrangements", "work_arrangements", "workArrangement", default=[]))
    teaser = str(_first(r, "teaser", "abstract", default="") or "")
    bullets = _labels(_first(r, "bulletPoints", "bullet_points", default=[]))
    description = "\n".join(p for p in [teaser, *bullets] if p)
    work_types = _labels(_first(r, "workTypes", "work_types", default=[]))
    arrangement_text = " ".join(arrangement)
    remote = True if "remote" in arrangement_text.lower() or r.get("is_remote") else \
        infer_remote(" ".join(locations), str(title))
    return Job(
        source="jobstreet",
        external_id=str(ident),
        title=str(title),
        company=str(company or "Unknown"),
        url=f"{base_url.rstrip('/')}/job/{ident}",
        location=", ".join(locations),
        remote=remote,
        description=description,
        posted_at=parse_dt(_first(r, "listingDate", "listing_date", "postedAt")),
        extra={"work_types": work_types, "arrangement": arrangement},
    )


def parse_detail_html(html: str) -> str:
    soup = BeautifulSoup(html or "", "html.parser")
    node = soup.select_one("[data-automation='jobAdDetails']") or soup.select_one("[data-automation='jobDescription']")
    return str(node) if node else ""


class JobStreetSource(Source):
    name = "jobstreet"
    needs_enrich = True

    def __init__(self, cfg: dict, session=None):
        self.cfg = cfg
        self.session = session or make_session()
        self.base = cfg.get("base_url", "https://ph.jobstreet.com").rstrip("/")

    def _days(self, since) -> int:
        if since is None:
            return 1
        gap = math.ceil((utcnow() - since).total_seconds() / 86400)
        return max(1, min(int(self.cfg.get("max_catchup_days", 7)), gap))

    def fetch(self, since=None) -> list[Job]:
        delay = float(self.cfg.get("request_delay_seconds", 2))
        found: dict[str, Job] = {}
        for q in self.cfg.get("queries", []):
            params = {
                "siteKey": self.cfg.get("site_key", "PH-Main"),
                "sourcesystem": "houston",
                "page": 1,
                "keywords": q["keywords"],
                "where": q.get("where", ""),
                "daterange": self._days(since),
                "pageSize": int(self.cfg.get("page_size", 32)),
                "sortmode": "ListedDate",
                "locale": self.cfg.get("locale", "en-PH"),
            }
            try:
                data = http_get(self.session, self.base + self.cfg.get("search_path", "/api/jobsearch/v5/search"),
                                params=params, as_json=True)
            except RateLimited:
                log.warning("JobStreet rate-limited us; returning what we have")
                break
            for raw in extract_results(data):
                job = parse_result(raw, self.base)
                if job:
                    found.setdefault(job.external_id, job)
            time.sleep(delay)
        return list(found.values())

    def enrich(self, jobs: list[Job]) -> list[Job]:
        """Fetch full descriptions. If a detail page fails we keep the job with its search teaser."""
        cap = int(self.cfg.get("max_details_per_cycle", 30))
        delay = float(self.cfg.get("request_delay_seconds", 2))
        stop = False
        for i, job in enumerate(jobs):
            if i >= cap or stop:
                break
            try:
                html = http_get(self.session, job.url)
            except RateLimited:
                log.warning("JobStreet rate-limited during details; the rest keep their teaser")
                stop = True
                continue
            except SourceError as exc:
                log.info("no detail for %s: %s", job.external_id, exc)
                continue
            full = parse_detail_html(html)
            if full:
                job.description = full
            time.sleep(delay)
        return jobs
