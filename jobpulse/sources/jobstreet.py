"""JobStreet Philippines (a SEEK site).

The site loads search results through a GraphQL call (POST https://ph.jobstreet.com/graphql,
operation JobSearchV7). The query below is a trimmed copy of the one the website sends, so it
only asks for the fields we use. The shape of the response was copied from a real response;
the search parameters (variables.params) were copied from a real request too. Anything in
config.yaml `graphql_params` is merged on top of them (e.g. to set a sort). Descriptions come from the job page.
"""

from __future__ import annotations

import logging
import math
import time
import uuid

from bs4 import BeautifulSoup

from ..config import deep_merge
from ..models import Job, parse_dt, utcnow
from .base import RateLimited, Source, SourceError, http_get, infer_remote, make_session

log = logging.getLogger("jobpulse.sources.jobstreet")

GRAPHQL_QUERY = """query JobSearchV7Shadow($params: JobSearchV7QueryInput!, $locale: Locale!) {
  jobSearchV7(params: $params) {
    results {
      jobs {
        id title abstract url
        advertiser { id name }
        organisation { id name }
        categories { id label(locale: $locale) }
        location { countryCode displayName { text } }
        cjs { workTypes { name(locale: $locale) } product { bullets } }
        listedAt { dateTimeUtc }
        workArrangements { id label { text } }
      }
      pagination { page pageSize resultCount }
    }
  }
}"""


# Full description. Trimmed from the site's own `jobDetails` request: the job page itself answers 403 to scripts.
DETAIL_QUERY = """query jobDetails($jobId: ID!, $jobDetailsViewedCorrelationId: String!, $sessionId: String!, $zone: Zone!) {
  jobDetails(id: $jobId, tracking: {channel: "WEB", jobDetailsViewedCorrelationId: $jobDetailsViewedCorrelationId, sessionId: $sessionId}) {
    job {
      id title status isExpired abstract
      content2(zone: $zone)
      listedAt { dateTimeUtc }
      products { bullets }
    }
  }
}"""


def extract_detail(data) -> dict:
    job = (((data or {}).get("data") or {}).get("jobDetails") or {}).get("job") if isinstance(data, dict) else None
    return job if isinstance(job, dict) else {}


def detail_text(job: dict) -> str:
    """Description HTML plus the advertiser's highlight bullets, from a jobDetails job object."""
    body = job.get("content2") or job.get("content") or ""
    bullets = (job.get("products") or {}).get("bullets") or []
    extra = "".join(f"<p>{b}</p>" for b in bullets if isinstance(b, str))
    return f"{body}{extra}".strip()


def _text(value) -> str:
    """Pull display text out of strings or nested {label|displayName|text|name} objects."""
    if value is None:
        return ""
    if isinstance(value, (str, int, float)):
        return str(value)
    if isinstance(value, dict):
        for key in ("text", "displayName", "label", "displayText", "name", "description"):
            if key in value:
                got = _text(value[key])
                if got:
                    return got
    return ""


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
            text = _text(item)
            if text:
                out.append(text)
        elif item:
            out.append(str(item))
    return out


def extract_results(data) -> list[dict]:
    if isinstance(data, dict) and isinstance(data.get("data"), dict):  # GraphQL response
        jobs = ((data["data"].get("jobSearchV7") or {}).get("results") or {}).get("jobs")
        return [r for r in jobs if isinstance(r, dict)] if isinstance(jobs, list) else []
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
    if not company and isinstance(r.get("organisation"), dict):
        company = r["organisation"].get("name") or ""
    if not company and isinstance(r.get("advertiser"), dict):
        company = _first(r["advertiser"], "description", "name", default="")
    locations = _labels(_first(r, "locations", "location", default=[]))
    arrangement = _labels(_first(r, "workArrangements", "work_arrangements", "workArrangement", default=[]))
    teaser = str(_first(r, "teaser", "abstract", default="") or "")
    product = (r.get("cjs") or {}).get("product") or {}
    bullets = _labels(_first(r, "bulletPoints", "bullet_points", default=None) or product.get("bullets") or [])
    description = "\n".join(p for p in [teaser, *bullets] if p)
    work_types = _labels(_first(r, "workTypes", "work_types", default=None) or (r.get("cjs") or {}).get("workTypes") or [])
    categories = _labels(r.get("categories") or [])
    arrangement_text = " ".join(arrangement)
    remote = True if "remote" in arrangement_text.lower() or r.get("is_remote") else \
        infer_remote(" ".join(locations), str(title))
    return Job(
        source="jobstreet",
        external_id=str(ident),
        title=str(title),
        company=str(company or "Unknown"),
        url=r.get("url") if str(r.get("url") or "").startswith("http") else f"{base_url.rstrip('/')}/job/{ident}",
        location=", ".join(locations),
        remote=remote,
        description=description,
        posted_at=parse_dt(_first(r, "listingDate", "listing_date", "postedAt")
                           or (r.get("listedAt") or {}).get("dateTimeUtc")),
        extra={"work_types": work_types, "arrangement": arrangement, "categories": categories},
    )


def parse_detail_html(html: str) -> str:
    """Full job text from a job page. Tries the SEEK page block, then schema.org JSON-LD, then the page body."""
    soup = BeautifulSoup(html or "", "html.parser")
    node = soup.select_one("[data-automation='jobAdDetails']") or soup.select_one("[data-automation='jobDescription']")
    if node:
        return str(node)
    import json as _json
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = _json.loads(tag.string or "")
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "JobPosting" and item.get("description"):
                return str(item["description"])
    main = soup.find("main") or soup.find("article")
    text = main.get_text(" ", strip=True) if main else ""
    return str(main) if len(text) > 400 else ""


class JobStreetSource(Source):
    name = "jobstreet"
    needs_enrich = True

    def __init__(self, cfg: dict, session=None):
        self.cfg = cfg
        self.session = session or make_session()
        self.base = cfg.get("base_url", "https://ph.jobstreet.com").rstrip("/")
        self.visitor_id, self.session_id = str(uuid.uuid4()), str(uuid.uuid4())

    def _days(self, since) -> int:
        if since is None:
            return 1
        gap = math.ceil((utcnow() - since).total_seconds() / 86400)
        return max(1, min(int(self.cfg.get("max_catchup_days", 7)), gap))

    def listed_filter(self, since) -> str:
        """The site's 'posted within' filter. '1d' (Today) was copied from a real request; the longer
        values follow the same pattern and fall back to '1d' if the site rejects them."""
        if since is None:
            return self.cfg.get("listed_within", "1d")
        days = math.ceil((utcnow() - since).total_seconds() / 86400)
        for limit, value in ((1, "1d"), (3, "3d"), (7, "7d")):
            if days <= limit:
                return value if value == "1d" else self.cfg.get("catchup_listed", {}).get(value, value)
        return "7d"

    def build_params(self, q: dict, page: int = 1, listed: str | None = "1d") -> dict:
        """variables.params, in the shape the website itself sends (copied from a real request)."""
        locale = self.cfg.get("locale", "en-PH")
        params = {
            "responseConfig": {
                "results": ["jobs"], "representations": ["uiV1"], "page": page, "pageSize": 30,
                "enrichment": {"facets": None, "relatedSearchesCount": 12, "suggestions": []},
            },
            "searchContext": {"brand": "jobstreet", "channel": "web", "intent": "SEARCH",
                              "solVisitorId": self.visitor_id, "source": "FE_SERP"},
            "searchIntent": {
                "country": "PH", "locale": locale, "text": q.get("keywords", ""),
                "where": [q["where"]] if q.get("where") else [], "whereId": None,
                "distanceKms": None, "sort": self.cfg.get("sort"),
                "filter": {**{k: None for k in ("advertiserId", "categoryId", "categoryName", "indigenousRoleType",
                                                "newSince", "organisationId", "organisationName", "role",
                                                "salaryMax", "salaryMin", "tags", "workArrangementId", "workTypeId")},
                           "listedAt": listed,
                           "categoryId": str(q["category_id"]) if q.get("category_id") else None},
            },
            "sessionId": self.session_id,
        }
        return deep_merge(params, self.cfg.get("graphql_params") or {})

    def _search(self, q: dict, page: int = 1, listed: str | None = "1d") -> list[dict]:
        cfg = self.cfg
        body = {"operationName": "JobSearchV7Shadow", "query": GRAPHQL_QUERY,
                "variables": {"params": self.build_params(q, page, listed), "locale": cfg.get("locale", "en-PH")}}
        data = self._post(body)
        return extract_results(data)

    def _search_pages(self, q: dict, listed: str) -> list[dict]:
        pages = max(1, int(self.cfg.get("pages", 1)))
        try:
            return [r for page in range(1, pages + 1) for r in self._search(q, page, listed)]
        except RateLimited:
            raise
        except SourceError:
            if listed == "1d":
                raise
            log.info("JobStreet rejected listedAt=%s; retrying with 1d", listed)  # unverified wider window
            return [r for page in range(1, pages + 1) for r in self._search(q, page, "1d")]

    def fetch(self, since=None) -> list[Job]:
        delay = float(self.cfg.get("request_delay_seconds", 2))
        found: dict[str, Job] = {}
        failures: list[str] = []
        queries = self.cfg.get("queries", [])
        listed = self.listed_filter(since)
        for q in queries:
            try:
                raws = self._search_pages(q, listed)
            except RateLimited:
                log.warning("JobStreet rate-limited us; returning what we have")
                break
            except SourceError as exc:  # one bad query shouldn't lose the others
                failures.append(str(exc))
                continue
            for raw in raws:
                job = parse_result(raw, self.base)
                if job:
                    found.setdefault(job.external_id, job)
            time.sleep(delay)
        if failures and not found and len(failures) == len(queries):
            raise SourceError(failures[0])  # every query failed: surface the real reason
        return list(found.values())

    def _post(self, body: dict) -> dict:
        headers = {"Content-Type": "application/json", "Origin": self.base, "Referer": self.base + "/",
                   "seek-request-brand": "jobstreet", "seek-request-country": "PH", "x-seek-site": "chalice"}
        headers.update(self.cfg.get("headers") or {})
        try:
            resp = self.session.post(self.base + self.cfg.get("graphql_path", "/graphql"), json=body,
                                     headers=headers, timeout=25)
        except Exception as exc:
            raise SourceError(f"JobStreet request failed: {exc}") from exc
        if resp.status_code == 429:
            raise RateLimited("rate limited (429) by JobStreet")
        try:
            data = resp.json()
        except ValueError:
            data = None
        if isinstance(data, dict) and data.get("errors"):
            msgs = "; ".join(str(e.get("message", e))[:160] for e in data["errors"][:3])
            raise SourceError(f"JobStreet GraphQL error ({resp.status_code}): {msgs}")
        if resp.status_code >= 400 or data is None:
            raise SourceError(f"JobStreet returned {resp.status_code}")
        return data

    def fetch_detail(self, job_id: str) -> dict:
        body = {"operationName": "jobDetails", "query": DETAIL_QUERY, "variables": {
            "jobId": str(job_id), "jobDetailsViewedCorrelationId": str(uuid.uuid4()),
            "sessionId": self.session_id, "zone": self.cfg.get("zone", "asia-6")}}
        return extract_detail(self._post(body))

    def enrich(self, jobs: list[Job]) -> list[Job]:
        """Fetch full descriptions. If a detail page fails we keep the job with its search teaser."""
        cap = int(self.cfg.get("max_details_per_cycle", 30))
        delay = float(self.cfg.get("request_delay_seconds", 2))
        stop = False
        self.last_detail_error = ""
        for i, job in enumerate(jobs):
            if i >= cap or stop:
                break
            try:
                detail = self.fetch_detail(job.external_id)
            except RateLimited:
                log.warning("JobStreet rate-limited during details; the rest keep their teaser")
                self.last_detail_error = "rate limited (429) while loading job details"
                stop = True
                continue
            except SourceError as exc:
                log.warning("no detail for %s: %s", job.external_id, exc)
                self.last_detail_error = str(exc)
                continue
            full = detail_text(detail)
            if full:
                job.description = full
            else:
                self.last_detail_error = "the jobDetails request returned no description"
                log.warning("no description returned for %s", job.external_id)
            time.sleep(delay)
        return jobs
