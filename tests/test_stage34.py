from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from jobpulse.config import DEFAULTS, deep_merge
from jobpulse.dashboard import create_app
from jobpulse.db import Database
from jobpulse.models import Job, utcnow
from jobpulse.sources.indeed import looks_blocked
from jobpulse.sources.indeed import parse_search_html as indeed_parse
from jobpulse.sources.jobstreet import extract_results, parse_detail_html, parse_result


# ---- JobStreet ---------------------------------------------------------------------

def test_jobstreet_camel_case():
    raw = {"id": "8001", "title": "Junior Web Developer", "companyName": "Acme PH",
           "locations": [{"label": "Makati, Metro Manila"}], "listingDate": "2026-11-30T03:00:00Z",
           "teaser": "Build React apps", "bulletPoints": ["Fresh grads welcome"],
           "workTypes": ["Full time"], "workArrangements": {"displayText": "Hybrid"}}
    job = parse_result(raw, "https://ph.jobstreet.com")
    assert job.url == "https://ph.jobstreet.com/job/8001" and job.company == "Acme PH"
    assert job.location == "Makati, Metro Manila" and "Fresh grads" in job.description
    assert job.posted_at is not None and job.remote is None


def test_jobstreet_snake_case_and_remote():
    raw = {"id": 9, "title": "Frontend Dev", "company_name": "Beta", "location": "Philippines",
           "listing_date": "2026-11-30T03:00:00Z", "work_arrangements": ["Remote"], "teaser": "x"}
    job = parse_result(raw, "https://ph.jobstreet.com/")
    assert job.remote is True and job.company == "Beta" and job.url.endswith("/job/9")


def test_jobstreet_advertiser_fallback_and_bad_rows():
    job = parse_result({"id": "1", "title": "Dev", "advertiser": {"description": "Gamma Inc"}}, "https://x")
    assert job.company == "Gamma Inc"
    assert parse_result({"id": "1"}, "https://x") is None
    assert extract_results({"data": [{"id": 1}, "junk"]}) == [{"id": 1}]
    assert extract_results({"error": "nope"}) == [] and extract_results(None) == []


def test_jobstreet_detail_html():
    html = "<div data-automation='jobAdDetails'><p>Requirements: React</p></div>"
    assert "React" in parse_detail_html(html) and parse_detail_html("<p>none</p>") == ""


# ---- Indeed --------------------------------------------------------------------------

INDEED_HTML = """
<div class="job_seen_beacon"><h2 class="jobTitle"><a data-jk="abc123"><span title="Junior Web Developer">Junior Web Developer</span></a></h2>
 <span data-testid="company-name">Acme PH</span><div data-testid="text-location">Taguig, Metro Manila</div>
 <ul><li>React and Node.js</li></ul><span data-testid="myJobsStateDate">Posted 3 days ago</span></div>
<div class="job_seen_beacon"><h2 class="jobTitle"><a data-jk="def456"><span title="Data Analyst">Data Analyst</span></a></h2>
 <span data-testid="company-name">Beta</span><div data-testid="text-location">Remote</div><span data-testid="myJobsStateDate">Just posted</span></div>
"""


def test_indeed_parse():
    jobs = indeed_parse(INDEED_HTML, "https://ph.indeed.com")
    assert [j.external_id for j in jobs] == ["abc123", "def456"]
    first, second = jobs
    assert first.url == "https://ph.indeed.com/viewjob?jk=abc123" and "React" in first.description
    assert first.posted_at is not None and second.posted_at is None and second.remote is True


def test_indeed_block_detection():
    assert looks_blocked("<title>Just a moment...</title><div id='cf-challenge'>")
    assert not looks_blocked(INDEED_HTML)
    assert not looks_blocked("<html>regular page</html>")


# ---- Dashboard ----------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, profile):
    cfg = deep_merge(DEFAULTS, {"db_path": str(tmp_path / "t.db"), "llm": {"enabled": False}})
    db = Database(cfg["db_path"])
    now = utcnow()

    def add(i, title, age_min, kw, llm=None, final=None, status="new", passed=True, url="https://x/%d"):
        job = Job("fake", str(i), title, f"Co{i}", url % i if "%d" in url else url, "Makati", None, "d",
                  now - timedelta(minutes=age_min))
        rid = db.insert_job(job, passed=passed, reason="", kw=kw, matched=["react"], baseline=False,
                            notes="", now=now)
        if llm is not None:
            db.update_llm(rid, llm, "strong", "Good fit", ["php"], final)
        if status != "new":
            db.set_status(rid, status)
        return rid

    add(1, "Junior Full Stack Developer", 10, 70, 90, 84)
    add(2, "Web Developer", 60 * 30, 50)
    add(3, "Frontend Developer", 30, 60, 70, 67, status="saved")
    add(4, "Filtered Out", 5, 0, passed=False)
    add(5, "<img src=x onerror=alert(1)> Dev", 20, 55, url="javascript:alert(1)")
    db.record_run("freehire", True, 4, None, now)
    db.record_run("linkedin", False, 0, "blocked", now)
    db.close()
    return TestClient(create_app(cfg, profile))


def test_jobs_ranked_by_fit_and_freshness(client):
    jobs = client.get("/api/jobs").json()["jobs"]
    titles = [j["title"] for j in jobs]
    assert titles[0] == "Junior Full Stack Developer"
    assert "Filtered Out" not in titles and "Frontend Developer" not in titles  # wrong status / filtered
    top = jobs[0]
    assert top["fit"] == 84 and top["llm_score"] == 90 and top["reason"] == "Good fit" and top["gaps"] == ["php"]
    assert top["age_label"].endswith("min") and top["matched"] == ["react"]


def test_filters(client):
    assert {j["title"] for j in client.get("/api/jobs?status=saved").json()["jobs"]} == {"Frontend Developer"}
    assert len(client.get("/api/jobs?status=all&max_age_hours=720").json()["jobs"]) == 4
    assert all(j["fit"] >= 80 for j in client.get("/api/jobs?min_fit=80").json()["jobs"])
    assert [j["title"] for j in client.get("/api/jobs?max_age_hours=1").json()["jobs"]][:1] == \
        ["Junior Full Stack Developer"]
    assert len(client.get("/api/jobs?q=nomatch").json()["jobs"]) == 0
    assert client.get("/api/jobs?status=bogus").status_code == 400


def test_status_change_and_validation(client):
    job_id = client.get("/api/jobs").json()["jobs"][0]["id"]
    assert client.post(f"/api/jobs/{job_id}/status", json={"status": "applied"}).status_code == 200
    assert client.get("/api/jobs?status=applied").json()["jobs"][0]["id"] == job_id
    assert client.post(f"/api/jobs/{job_id}/status", json={"status": "hacked"}).status_code == 400
    assert client.post("/api/jobs/9999/status", json={"status": "saved"}).status_code == 404


def test_post_requires_json_so_other_sites_cannot_trigger_it(client):
    # A cross-site <form> can only send form/text content types; those must be rejected.
    r = client.post("/api/jobs/1/status", content="status=applied",
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 422
    r = client.post("/api/run", content="x", headers={"Content-Type": "text/plain"})
    assert r.status_code in (400, 422)


def test_stats_and_source_health(client):
    s = client.get("/api/stats").json()
    assert s["status"]["new"] == 3 and s["status"]["saved"] == 1
    health = {x["source"]: x["ok"] for x in s["sources"]}
    assert health == {"freehire": 1, "linkedin": 0}


def test_page_served_and_renders_text_safely(client):
    page = client.get("/").text
    assert "Job Pulse" in page and "textContent" in page
    assert "innerHTML" not in page  # untrusted posting text must never be injected as HTML
    # hostile data passes through the API as plain strings, and the page only links http(s)
    titles = [j["title"] for j in client.get("/api/jobs?status=all").json()["jobs"]]
    assert any("onerror" in t for t in titles)
    assert "x.protocol === \"http:\"" in page
