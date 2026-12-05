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
    assert evaluate(mk("Web Developer", "Katowice", True), profile).passed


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
    assert [d[1] for d in dropped] == ["Web Developer"] and "Katowice" in dropped[0][2]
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
