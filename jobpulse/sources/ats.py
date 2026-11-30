"""Company career boards via the public JSON feeds of Greenhouse, Lever, Ashby and Workable.

One Source per company, so a bad slug or an outage only affects that company, and a
company added later gets its own silent baseline run instead of flooding you.
"""

from __future__ import annotations

import logging
from pathlib import Path

import yaml

from ..models import Job, parse_dt
from .base import Source, http_get, infer_remote, make_session

log = logging.getLogger("jobpulse.sources.ats")

URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true",
}


def _pretty(slug: str) -> str:
    return slug.replace("-", " ").replace("_", " ").title()


def parse_greenhouse(data: dict, slug: str, name: str | None = None) -> list[Job]:
    jobs = []
    for j in (data or {}).get("jobs", []):
        location = (j.get("location") or {}).get("name", "") or ""
        title = j.get("title", "")
        jobs.append(Job(
            source=f"greenhouse:{slug}",
            external_id=str(j.get("id")),
            title=title,
            company=name or j.get("company_name") or _pretty(slug),
            url=j.get("absolute_url", ""),
            location=location,
            remote=infer_remote(location, title),
            description=j.get("content", "") or "",
            posted_at=parse_dt(j.get("first_published") or j.get("updated_at")),
        ))
    return jobs


def parse_lever(data: list, slug: str, name: str | None = None) -> list[Job]:
    jobs = []
    for j in data or []:
        cats = j.get("categories") or {}
        location = cats.get("location") or ", ".join(cats.get("allLocations") or []) or ""
        title = j.get("text", "")
        parts = [j.get("descriptionPlain", "")]
        for block in j.get("lists") or []:
            parts.append(f"{block.get('text', '')}\n{block.get('content', '')}")
        parts.append(j.get("additionalPlain", ""))
        remote = True if str(j.get("workplaceType", "")).lower() == "remote" else infer_remote(location, title)
        jobs.append(Job(
            source=f"lever:{slug}",
            external_id=str(j.get("id")),
            title=title,
            company=name or _pretty(slug),
            url=j.get("hostedUrl", ""),
            location=location,
            remote=remote,
            description="\n".join(p for p in parts if p),
            posted_at=parse_dt(j.get("createdAt")),
        ))
    return jobs


def parse_ashby(data: dict, slug: str, name: str | None = None) -> list[Job]:
    jobs = []
    for j in (data or {}).get("jobs", []):
        if j.get("isListed") is False:
            continue
        location = j.get("location", "") or ""
        title = j.get("title", "")
        remote = True if j.get("isRemote") or str(j.get("workplaceType", "")).lower() == "remote" \
            else infer_remote(location, title)
        jobs.append(Job(
            source=f"ashby:{slug}",
            external_id=str(j.get("id")),
            title=title,
            company=name or _pretty(slug),
            url=j.get("jobUrl", ""),
            location=location,
            remote=remote,
            description=j.get("descriptionPlain") or j.get("descriptionHtml") or "",
            posted_at=parse_dt(j.get("publishedAt")),
        ))
    return jobs


def parse_workable(data: dict, slug: str, name: str | None = None) -> list[Job]:
    jobs = []
    company = name or (data or {}).get("name") or _pretty(slug)
    for j in (data or {}).get("jobs", []):
        location = ", ".join(p for p in (j.get("city"), j.get("state"), j.get("country")) if p)
        title = j.get("title", "")
        remote = True if j.get("telecommuting") else infer_remote(location, title)
        jobs.append(Job(
            source=f"workable:{slug}",
            external_id=str(j.get("shortcode") or j.get("id")),
            title=title,
            company=company,
            url=j.get("url") or j.get("shortlink") or "",
            location=location,
            remote=remote,
            description=j.get("description", "") or "",
            posted_at=parse_dt(j.get("published_on") or j.get("created_at")),
        ))
    return jobs


PARSERS = {
    "greenhouse": parse_greenhouse,
    "lever": parse_lever,
    "ashby": parse_ashby,
    "workable": parse_workable,
}


class ATSSource(Source):
    def __init__(self, provider: str, slug: str, name: str | None = None, session=None):
        if provider not in PARSERS:
            raise ValueError(f"unknown ATS provider: {provider}")
        self.provider = provider
        self.slug = slug
        self.display_name = name
        self.name = f"{provider}:{slug}"
        self.session = session or make_session()

    def fetch(self, since=None) -> list[Job]:
        data = http_get(self.session, URLS[self.provider].format(slug=self.slug), as_json=True)
        return PARSERS[self.provider](data, self.slug, self.display_name)


def load_ats_sources(companies_file: str | Path, session=None) -> list[ATSSource]:
    path = Path(companies_file)
    if not path.exists():
        log.warning("companies file not found: %s", path)
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    sources: list[ATSSource] = []
    for provider in PARSERS:
        for entry in data.get(provider) or []:
            if isinstance(entry, dict):
                slug, name = str(entry.get("slug", "")).strip(), entry.get("name")
            else:
                slug, name = str(entry).strip(), None
            if slug:
                sources.append(ATSSource(provider, slug, name, session=session))
    return sources
