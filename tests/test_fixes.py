import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import jobpulse.dashboard as dash
from jobpulse.config import DEFAULTS, deep_merge
from jobpulse.dashboard import create_app
from jobpulse.db import Database
from jobpulse.filters import evaluate
from jobpulse.models import Job, utcnow
from jobpulse.sources.base import Source
from jobpulse.sources.freehire import parse_result


def mk(title, location="", remote=None, desc="", **extra):
    return Job("t", "1", title, "Acme", "http://x", location, remote, desc, extra=extra)


# ---- remote jobs tied to a named place ------------------------------------------------

def test_remote_in_a_named_foreign_place_is_dropped(profile):
    assert not evaluate(mk("Fullstack Developer", "Katowice", True), profile).passed
    assert not evaluate(mk("Fullstack Developer", "Алматы", True), profile).passed
    assert not evaluate(mk("Web Developer", "Berlin, remote", True), profile).passed


def test_remote_still_passes_when_open_or_unspecified(profile):
    assert evaluate(mk("Web Developer", "Remote", True), profile).passed
    assert evaluate(mk("Web Developer", "", True), profile).passed
    assert evaluate(mk("Web Developer", "Remote - Philippines", True), profile).passed
    assert evaluate(mk("Web Developer", "Katowice", True, "We hire worldwide, any time zone."), profile).passed
    assert evaluate(mk("Web Developer", "Katowice", True, region="apac"), profile).passed


def test_named_place_rule_can_be_turned_off(profile):
    profile["locations"]["remote_requires_open_region"] = False
    assert evaluate(mk("Web Developer", "Brno", True), profile).passed


def test_freehire_keeps_region_for_the_filter():
    job = parse_result({"id": "1", "title": "Dev", "company": "A", "work_mode": "remote",
                        "location": "Katowice", "region": "apac"}, "https://x")
    assert job.extra["region"] == "apac"


# ---- refilter ---------------------------------------------------------------------------

def test_refilter_removes_stored_jobs_that_fail_current_rules(tmp_path, profile):
    db = Database(tmp_path / "r.db")
    now = utcnow()
    for i, loc in enumerate(["Makati", "Katowice"]):
        job = Job("fake", str(i), "Web Developer", f"Co{i}", "https://x", loc, True, "d", now)
        db.insert_job(job, passed=True, reason="", kw=60, matched=[], baseline=False, notes="", now=now)
    dropped = db.refilter(lambda j: evaluate(j, profile))
    assert [d[1] for d in dropped] == ["Web Developer"] and "remote role" in dropped[0][2]
    assert len(db.list_jobs("all")) == 1


# ---- dashboard: sort, run now ------------------------------------------------------------

@pytest.fixture
def app_parts(tmp_path, profile):
    cfg = deep_merge(DEFAULTS, {"db_path": str(tmp_path / "d.db"), "llm": {"enabled": False},
                                "alert": {"telegram": {"enabled": False}, "desktop": {"enabled": False}}})
    db = Database(cfg["db_path"])
    now = utcnow()
    for i, (age_min, kw) in enumerate([(10, 60), (600, 95), (60, 75)]):
        job = Job("fake", str(i), f"Dev {i}", f"Co{i}", "https://x", "Makati", None, "d", now - timedelta(minutes=age_min))
        db.insert_job(job, passed=True, reason="", kw=kw, matched=[], baseline=False, notes="", now=now)
    db.close()
    return cfg, profile


def test_sort_modes(app_parts):
    client = TestClient(create_app(*app_parts))
    titles = lambda s: [j["title"] for j in client.get(f"/api/jobs?sort={s}").json()["jobs"]]
    assert titles("fit") == ["Dev 1", "Dev 2", "Dev 0"]
    assert titles("newest") == ["Dev 0", "Dev 2", "Dev 1"]
    assert len(titles("best")) == 3
    assert client.get("/api/jobs?sort=nope").status_code == 400
    assert [j["title"] for j in client.get("/api/jobs?sort=fit&min_fit=70").json()["jobs"]] == ["Dev 1", "Dev 2"]


class FakeSource(Source):
    name = "fake2"

    def fetch(self, since=None):
        return [Job("fake2", "n1", "Junior Web Developer", "NewCo", "https://x/n1", "Makati", None,
                    "React and TypeScript", utcnow())]


def test_run_now_really_runs_a_cycle(app_parts, monkeypatch):
    monkeypatch.setattr(dash, "build_sources", lambda cfg, root: [FakeSource()])
    client = TestClient(create_app(*app_parts))
    assert client.post("/api/run", json={}).json()["started"] is True
    for _ in range(50):
        s = client.get("/api/stats").json()
        if not s["running"]:
            break
        time.sleep(0.1)
    assert s["running"] is False and s["last_run"] and "failed" not in s["last_run"]["summary"]
    assert any(x["source"] == "fake2" and x["ok"] for x in s["sources"])
    assert "NewCo" in {j["company"] for j in client.get("/api/jobs?status=all").json()["jobs"]}


# ---- JobStreet GraphQL (sample copied from a real response) -------------------------------

import json
from pathlib import Path

from jobpulse.sources.base import SourceError
from jobpulse.sources.jobstreet import JobStreetSource, extract_results as js_extract, parse_result as js_parse

SAMPLE = json.loads((Path(__file__).parent / "data" / "jobstreet_graphql_sample.json").read_text(encoding="utf-8"))


def test_jobstreet_graphql_job_is_parsed():
    raws = js_extract(SAMPLE)
    assert len(raws) == 1
    job = js_parse(raws[0], "https://ph.jobstreet.com")
    assert job.title == "IT Fresh Grads" and job.company == "Emerson Electric"
    assert job.location == "Mandaluyong City, Metro Manila"
    assert job.url == "https://ph.jobstreet.com/job/96312892"       # the API gave url: null
    assert job.posted_at is not None and job.posted_at.isoformat().startswith("2026-12-05T01:49")
    assert "Hybrid" in job.extra["arrangement"] and job.extra["work_types"] == ["Full time"]
    assert "HMO and dental plan" in job.description and job.remote is None


class FakeResp:
    def __init__(self, status, payload):
        self.status_code, self._p = status, payload

    def json(self):
        if self._p is None:
            raise ValueError("no json")
        return self._p


class FakeSession:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers))
        return self.resp


def _src(resp, **cfg):
    base = {"base_url": "https://ph.jobstreet.com", "request_delay_seconds": 0,
            "queries": [{"keywords": "web developer", "where": "Metro Manila"}]}
    return JobStreetSource({**base, **cfg}, session=FakeSession(resp))


def test_jobstreet_fetch_posts_graphql_and_parses():
    src = _src(FakeResp(200, SAMPLE), graphql_params={"responseConfig": {"pageSize": 10}})
    jobs = src.fetch()
    assert [j.external_id for j in jobs] == ["96312892"]
    url, body, headers = src.session.calls[0]
    assert url == "https://ph.jobstreet.com/graphql" and body["operationName"] == "JobSearchV7Shadow"
    params = body["variables"]["params"]
    assert params["searchIntent"]["text"] == "web developer" and params["searchIntent"]["where"] == ["Metro Manila"]
    assert params["responseConfig"]["pageSize"] == 10 and params["responseConfig"]["page"] == 1   # override merged in
    assert params["searchContext"]["source"] == "FE_SERP" and params["searchContext"]["brand"] == "jobstreet"
    assert params["searchIntent"]["filter"]["listedAt"] == "1d"    # posted-today filter, as the site sends it
    assert set(body["variables"]) == {"params", "locale"}         # only variables the trimmed query declares
    assert "jobSearchV7(params: $params)" in body["query"] and headers["Origin"] == "https://ph.jobstreet.com"


def test_jobstreet_graphql_errors_are_reported_clearly():
    err = {"errors": [{"message": 'Variable "$params" got invalid value; Field "sortMode" is not defined'}]}
    with pytest.raises(SourceError) as e:
        _src(FakeResp(400, err)).fetch()
    assert "sortMode" in str(e.value)
    with pytest.raises(SourceError):
        _src(FakeResp(403, None)).fetch()


def test_jobstreet_category_filter_and_catchup_fallback():
    from datetime import timedelta
    src = _src(FakeResp(200, SAMPLE), queries=[{"category_id": 6281, "where": "Philippines"}])
    src.fetch()
    filt = src.session.calls[0][1]["variables"]["params"]["searchIntent"]["filter"]
    assert filt["categoryId"] == "6281" and src.session.calls[0][1]["variables"]["params"]["searchIntent"]["text"] == ""
    assert src.listed_filter(None) == "1d" and src.listed_filter(utcnow() - timedelta(hours=5)) == "1d"
    assert src.listed_filter(utcnow() - timedelta(days=2)) == "3d"

    class Flaky(FakeSession):  # the wider window is unverified: reject it, accept 1d
        def post(self, url, json=None, headers=None, timeout=None):
            self.calls.append((url, json, headers))
            if json["variables"]["params"]["searchIntent"]["filter"]["listedAt"] != "1d":
                return FakeResp(400, {"errors": [{"message": "bad listedAt"}]})
            return FakeResp(200, SAMPLE)

    src2 = JobStreetSource({"base_url": "https://ph.jobstreet.com", "request_delay_seconds": 0,
                            "queries": [{"keywords": "x"}]}, session=Flaky(None))
    assert len(src2.fetch(since=utcnow() - timedelta(days=2))) == 1


# ---- foreign / non-English postings and the report ----------------------------------------

def test_non_english_and_foreign_country_postings_are_dropped(profile):
    ru = mk("Fullstack разработчик", "Москва", True, "Мы ищем опытного разработчика для работы в нашей команде. " * 3)
    jp = mk("Webエンジニア", "東京", True, "私たちはウェブ開発のエンジニアを募集しています。経験者歓迎。" * 3)
    assert not evaluate(ru, profile).passed and not evaluate(jp, profile).passed
    assert "English" in evaluate(jp, profile).reason
    assert not evaluate(mk("Web Developer", "Tokyo, Japan", True, "Asia-Pacific team"), profile).passed
    assert not evaluate(mk("Web Developer", "", True, "Join us", country="JP"), profile).passed
    assert evaluate(mk("Web Developer", "Remote", True, "Open to Philippines applicants", country="JP"), profile).passed
    assert evaluate(mk("Web Developer", "Makati", True, "d", country="PH"), profile).passed


def test_freehire_keeps_country():
    job = parse_result({"id": "1", "title": "Dev", "company": "A", "work_mode": "remote", "country": "JP"}, "https://x")
    assert job.extra["country"] == "JP"


def test_report_summarises_sources_and_rejections(tmp_path, profile):
    from jobpulse.report import build_report
    db = Database(tmp_path / "rep.db")
    now = utcnow()
    jobs = [("freehire", "Web Developer", True, ""), ("freehire", "Sales Manager", False, "title not in target roles"),
            ("jobstreet", "Data Analyst", False, "location outside target areas")]
    for i, (src, title, ok, why) in enumerate(jobs):
        j = Job(src, str(i), title, f"Co{i}", "https://x.example/job", "Makati", None, "d", now - timedelta(hours=30))
        db.insert_job(j, passed=ok, reason=why, kw=60, matched=[], baseline=False, notes="", now=now)
    db.record_run("freehire", True, 3, None, now)
    text = build_report(db, 7)
    assert "freehire" in text and "title not in target roles" in text and "sales manager" in text
    assert "median 30.0h" in text and "Web Developer" in text
    assert "Nothing stored" in build_report(Database(tmp_path / "empty.db"), 7)


def test_job_page_parser_falls_back_to_json_ld_and_body():
    from jobpulse.sources.jobstreet import parse_detail_html
    ld = '<script type="application/ld+json">{"@type":"JobPosting","description":"<p>React and SQL needed</p>"}</script>'
    assert "React and SQL" in parse_detail_html(f"<html><head>{ld}</head><body></body></html>")
    body = "<html><body><main>" + "Build web apps with React. " * 30 + "</main></body></html>"
    assert "Build web apps" in parse_detail_html(body)
    assert parse_detail_html("<html><body><main>short</main></body></html>") == ""
    assert "jobAdDetails" in parse_detail_html('<div data-automation="jobAdDetails">x</div>')


# ---- JobStreet full descriptions through the jobDetails request (sample copied from a real response) ----

DETAIL = json.loads((Path(__file__).parent / "data" / "jobstreet_detail_sample.json").read_text(encoding="utf-8"))


class DetailSession(FakeSession):
    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers))
        if json["operationName"] == "jobDetails":
            return self.resp
        return FakeResp(200, SAMPLE)


def test_jobstreet_full_description_loads_through_graphql():
    src = JobStreetSource({"base_url": "https://ph.jobstreet.com", "request_delay_seconds": 0,
                           "queries": [{"keywords": "x"}]}, session=DetailSession(FakeResp(200, DETAIL)))
    job = src.fetch()[0]
    before = len(job.description)
    src.enrich([job])
    assert len(job.description) > before and "Fresh graduates are welcome" in job.description
    assert "Excellent Healthcare coverage" in job.description                 # advertiser highlight bullets kept
    call = [c for c in src.session.calls if c[1]["operationName"] == "jobDetails"][0]
    assert call[1]["variables"]["jobId"] == "96312892" and call[1]["variables"]["zone"] == "asia-6"
    assert "content2(zone: $zone)" in call[1]["query"] and src.last_detail_error == ""
    # a full description makes the keyword score real (SQL, entry-level wording now count)
    from jobpulse.keyword_score import keyword_score
    assert keyword_score(job, {"target_titles": ["programmer trainee", "it fresh grads"], "skills": {"strong": ["c#"]}}).score >= 10


def test_jobstreet_detail_failure_keeps_the_teaser_and_says_why():
    src = JobStreetSource({"base_url": "https://ph.jobstreet.com", "request_delay_seconds": 0, "queries": []},
                          session=FakeSession(FakeResp(403, None)))
    job = js_parse(js_extract(SAMPLE)[0], "https://ph.jobstreet.com")
    teaser = job.description
    src.enrich([job])
    assert job.description == teaser and "403" in src.last_detail_error


def test_reenrich_updates_stored_jobsteet_rows(tmp_path, profile, monkeypatch):
    import jobpulse.__main__ as cli
    cfg = deep_merge(DEFAULTS, {"db_path": str(tmp_path / "re.db")})
    db = Database(cfg["db_path"])
    now = utcnow()
    job = Job("jobstreet", "96477921", "Programmer Trainee", "Quadrant", "https://ph.jobstreet.com/job/96477921",
              "Makati City, Metro Manila", None, "short teaser", now)
    db.insert_job(job, passed=True, reason="", kw=35, matched=[], baseline=False, notes="", now=now)
    db.close()
    src = JobStreetSource({"base_url": "https://ph.jobstreet.com", "request_delay_seconds": 0, "queries": []},
                          session=FakeSession(FakeResp(200, DETAIL)))
    monkeypatch.setattr(cli, "build_sources", lambda c, root: [src])
    import argparse
    assert cli.cmd_reenrich(argparse.Namespace(limit=10), cfg, profile) == 0
    row = Database(cfg["db_path"]).conn.execute("SELECT * FROM jobs").fetchone()
    assert "Fresh graduates are welcome" in row["description"] and row["llm_score"] is None


def test_mid_level_titles_cities_and_latin_languages(profile):
    assert not evaluate(mk("Software Engineer II", "Makati", True, "d"), profile).passed
    assert not evaluate(mk("Mid-Level React Developer", "Remote", True, "d"), profile).passed
    assert evaluate(mk("Software Engineer I", "Makati", True, "d"), profile).passed
    assert not evaluate(mk("(Junior) Web Developer", "Datalogue Hamburg", True, "We build things."), profile).passed
    es = ("Buscamos un desarrollador full stack para nuestro equipo. Requisitos: experiencia con React y Node.js, "
          "trabajo en equipo y ganas de aprender. Ofrecemos un ambiente de trabajo flexible para el desarrollo de tu carrera.")
    de = ("Wir suchen einen Webentwickler für unser Team. Du bist verantwortlich für die Entwicklung von Webanwendungen "
          "und arbeitest mit dem Team an neuen Funktionen, die auch von unseren Kunden genutzt werden.")
    en = ("We are looking for a junior web developer to join our team. You will build features with React and work with "
          "the designers. The role is open to candidates in the Philippines and we offer a flexible schedule for you.")
    assert evaluate(mk("Full Stack Developer", "Remote", True, es), profile).reason == "posting is not in English"
    assert evaluate(mk("Web Developer", "Remote", True, de), profile).reason == "posting is not in English"
    assert evaluate(mk("Web Developer", "Remote", True, en + " Based in Philippines."), profile).passed
