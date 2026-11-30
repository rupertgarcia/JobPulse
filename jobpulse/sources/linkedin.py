"""LinkedIn public (logged-out) job listings.

Uses the same unauthenticated "jobs-guest" endpoints the public site uses. LinkedIn's
terms forbid automated access, so this is for personal use only and kept low-volume:
a handful of searches per cycle and a capped number of detail pages. A 429 stops the
source for that cycle.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import timedelta

from bs4 import BeautifulSoup

from ..models import Job, parse_dt, utcnow
from .base import RateLimited, Source, SourceError, http_get, infer_remote, make_session

log = logging.getLogger("jobpulse.sources.linkedin")

SEARCH_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
DETAIL_URL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}"

_RELATIVE = re.compile(r"(\d+)\s*(minute|hour|day|week|month)s?\s+ago", re.I)
_UNITS = {"minute": "minutes", "hour": "hours", "day": "days", "week": "weeks", "month": "days"}


def parse_relative(text: str, now) -> object | None:
    """'25 minutes ago' -> a datetime. More precise than the date-only datetime attribute."""
    if not text:
        return None
    low = text.lower()
    if "just now" in low or "moments ago" in low:
        return now
    m = _RELATIVE.search(low)
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2).lower()
    if unit == "month":
        n *= 30
    return now - timedelta(**{_UNITS[unit]: n})


def parse_search_html(html: str, now=None) -> list[Job]:
    now = now or utcnow()
    soup = BeautifulSoup(html or "", "html.parser")
    jobs: list[Job] = []
    for card in soup.select("[data-entity-urn*='jobPosting']"):
        job_id = (card.get("data-entity-urn") or "").split(":")[-1]
        link = card.select_one("a.base-card__full-link, a[href*='/jobs/view/']")
        if not job_id and link and link.get("href"):
            m = re.search(r"-(\d{6,})\?", link["href"] + "?")
            job_id = m.group(1) if m else ""
        title_el = card.select_one(".base-search-card__title")
        if not job_id or not title_el:
            continue
        company_el = card.select_one(".base-search-card__subtitle")
        loc_el = card.select_one(".job-search-card__location")
        time_el = card.select_one("time")
        posted = None
        if time_el:
            posted = parse_relative(time_el.get_text(" ", strip=True), now) or parse_dt(time_el.get("datetime"))
        location = loc_el.get_text(" ", strip=True) if loc_el else ""
        title = title_el.get_text(" ", strip=True)
        jobs.append(Job(
            source="linkedin",
            external_id=job_id,
            title=title,
            company=company_el.get_text(" ", strip=True) if company_el else "Unknown",
            url=f"https://www.linkedin.com/jobs/view/{job_id}",
            location=location,
            remote=infer_remote(location, title),
            posted_at=posted,
        ))
    return jobs


def parse_detail_html(html: str) -> tuple[str, dict]:
    soup = BeautifulSoup(html or "", "html.parser")
    desc_el = soup.select_one(".show-more-less-html__markup, .description__text")
    description = str(desc_el) if desc_el else ""
    criteria: dict[str, str] = {}
    for item in soup.select(".description__job-criteria-item"):
        header = item.select_one("h3")
        value = item.select_one("span")
        if header and value:
            criteria[header.get_text(strip=True).lower()] = value.get_text(strip=True)
    extra = {}
    if "seniority level" in criteria:
        extra["seniority"] = criteria["seniority level"]
    if "employment type" in criteria:
        extra["employment_type"] = criteria["employment type"]
    return description, extra


class LinkedInSource(Source):
    name = "linkedin"
    needs_enrich = True

    def __init__(self, cfg: dict, session=None):
        self.cfg = cfg
        self.session = session or make_session()
        self._remote_ids: set[str] = set()

    def _window_seconds(self, since) -> int:
        window = int(self.cfg.get("window_minutes", 90)) * 60
        if since is not None:
            gap = int((utcnow() - since).total_seconds()) + 15 * 60  # cover a missed cycle
            window = max(window, gap)
        cap = int(self.cfg.get("max_catchup_hours", 24)) * 3600
        return min(window, cap)

    def fetch(self, since=None) -> list[Job]:
        delay = float(self.cfg.get("request_delay_seconds", 2))
        found: dict[str, Job] = {}
        for q in self.cfg.get("queries", []):
            params = {
                "keywords": q["keywords"],
                "location": q.get("location", ""),
                "f_TPR": f"r{self._window_seconds(since)}",
                "sortBy": "DD",
                "start": 0,
            }
            if self.cfg.get("experience_levels"):
                params["f_E"] = self.cfg["experience_levels"]
            if q.get("remote"):
                params["f_WT"] = 2
            try:
                html = http_get(self.session, SEARCH_URL, params=params)
            except RateLimited:
                log.warning("LinkedIn rate-limited us; returning what we have this cycle")
                break
            for job in parse_search_html(html):
                if q.get("remote"):
                    job.remote = True
                found.setdefault(job.external_id, job)
            time.sleep(delay)
        return list(found.values())

    def enrich(self, jobs: list[Job]) -> list[Job]:
        cap = int(self.cfg.get("max_details_per_cycle", 40))
        delay = float(self.cfg.get("request_delay_seconds", 2))
        done: list[Job] = []
        for job in jobs[:cap]:
            try:
                html = http_get(self.session, DETAIL_URL.format(id=job.external_id))
            except RateLimited:
                log.warning("LinkedIn rate-limited during details; the rest retry next cycle")
                break
            except SourceError as exc:
                log.info("skipping %s: %s", job.external_id, exc)
                continue
            description, extra = parse_detail_html(html)
            job.description = description
            job.extra.update(extra)
            done.append(job)
            time.sleep(delay)
        if len(jobs) > len(done):
            log.info("LinkedIn: %d job(s) not enriched this cycle; they retry next cycle", len(jobs) - len(done))
        return done
