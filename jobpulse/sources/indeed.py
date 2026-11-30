"""Indeed Philippines via a headless browser (Playwright). OFF by default.

Indeed actively blocks scripted access, so plain requests don't work and even a real
browser is often shown a bot check. This source tries politely (few searches, one
browser session per cycle) and, if it sees a challenge page, fails with a clear message
instead of retrying. Treat it as best-effort. Indeed's terms forbid scraping; personal
use at low volume only.

One-time setup:  pip install playwright   then   playwright install chromium
"""

from __future__ import annotations

import logging
import math
import re
import time
from datetime import timedelta
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from ..models import Job, utcnow
from .base import Source, SourceError, infer_remote

log = logging.getLogger("jobpulse.sources.indeed")

BLOCK_MARKERS = (
    "just a moment", "verify you are human", "additional verification required",
    "cf-challenge", "captcha", "unusual traffic", "access denied",
)
_DAYS_AGO = re.compile(r"(\d+)\+?\s*days?\s+ago", re.I)


def looks_blocked(html: str) -> bool:
    low = (html or "").lower()
    # a real results page contains job cards; a challenge page never does
    return any(m in low for m in BLOCK_MARKERS) and "job_seen_beacon" not in low and "data-jk" not in low


def parse_search_html(html: str, base_url: str, now=None) -> list[Job]:
    now = now or utcnow()
    soup = BeautifulSoup(html or "", "html.parser")
    jobs: list[Job] = []
    seen: set[str] = set()
    for card in soup.select("div.job_seen_beacon, div.cardOutline, li div[data-jk], [data-jk]"):
        link = card if card.get("data-jk") else card.select_one("a[data-jk]")
        jk = (link.get("data-jk") if link else None) or ""
        title_el = card.select_one("h2.jobTitle span[title], h2.jobTitle a span, h2.jobTitle")
        if not jk or not title_el or jk in seen:
            continue
        seen.add(jk)
        title = (title_el.get("title") or title_el.get_text(" ", strip=True)).strip()
        company_el = card.select_one("[data-testid='company-name'], .companyName")
        loc_el = card.select_one("[data-testid='text-location'], .companyLocation")
        snippet_el = card.select_one("[class*='snippet'], .job-snippet, ul")
        date_el = card.select_one("[data-testid='myJobsStateDate'], .date, [class*='date']")
        posted = None
        if date_el:
            m = _DAYS_AGO.search(date_el.get_text(" ", strip=True))
            if m:  # "Posted 3 days ago". Same-day wording gives no usable time, so first-seen is used.
                posted = now - timedelta(days=int(m.group(1)))
        location = loc_el.get_text(" ", strip=True) if loc_el else ""
        jobs.append(Job(
            source="indeed",
            external_id=jk,
            title=title,
            company=company_el.get_text(" ", strip=True) if company_el else "Unknown",
            url=f"{base_url.rstrip('/')}/viewjob?jk={jk}",
            location=location,
            remote=infer_remote(location, title),
            description=snippet_el.get_text("\n", strip=True) if snippet_el else "",
            posted_at=posted,
        ))
    return jobs


class IndeedSource(Source):
    name = "indeed"

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.base = cfg.get("base_url", "https://ph.indeed.com").rstrip("/")

    def fetch(self, since=None) -> list[Job]:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise SourceError("Indeed needs Playwright: pip install playwright && playwright install chromium") from exc

        days = 1 if since is None else max(1, min(int(self.cfg.get("max_catchup_days", 3)),
                                                 math.ceil((utcnow() - since).total_seconds() / 86400)))
        found: dict[str, Job] = {}
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=bool(self.cfg.get("headless", True)))
            try:
                ctx = browser.new_context(locale="en-PH", timezone_id="Asia/Manila",
                                          viewport={"width": 1280, "height": 900})
                page = ctx.new_page()
                for q in self.cfg.get("queries", []):
                    url = f"{self.base}/jobs?" + urlencode(
                        {"q": q["keywords"], "l": q.get("location", ""), "fromage": days, "sort": "date"})
                    page.goto(url, wait_until="domcontentloaded", timeout=45000)
                    page.wait_for_timeout(2500)
                    html = page.content()
                    if looks_blocked(html):
                        raise SourceError("Indeed showed a bot check; skipping it this cycle")
                    for job in parse_search_html(html, self.base):
                        found.setdefault(job.external_id, job)
                    time.sleep(float(self.cfg.get("request_delay_seconds", 4)))
            finally:
                browser.close()
        return list(found.values())
