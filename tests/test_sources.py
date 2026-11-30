from datetime import datetime, timezone

from jobpulse.sources.ats import parse_ashby, parse_greenhouse, parse_lever, parse_workable
from jobpulse.sources.freehire import extract_results, parse_result
from jobpulse.sources.linkedin import parse_detail_html, parse_relative, parse_search_html

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


def test_greenhouse():
    data = {"jobs": [{"id": 123, "title": "Junior Developer", "absolute_url": "http://g/1",
                      "location": {"name": "Remote - Philippines"}, "content": "&lt;p&gt;React&lt;/p&gt;",
                      "first_published": "2026-11-28T10:00:00-05:00"}]}
    job = parse_greenhouse(data, "acme", "Acme")[0]
    assert job.external_id == "123" and job.remote is True and job.company == "Acme"
    assert job.posted_at.tzinfo is not None and job.source == "greenhouse:acme"


def test_lever():
    data = [{"id": "abc", "text": "Frontend Developer", "hostedUrl": "http://l/1",
             "categories": {"location": "Manila"}, "descriptionPlain": "Build UIs",
             "lists": [{"text": "Requirements", "content": "<li>React</li>"}],
             "createdAt": 1795000000000, "workplaceType": "remote"}]
    job = parse_lever(data, "acme")[0]
    assert job.remote is True and "React" in job.description and job.posted_at.year >= 2026


def test_ashby_skips_unlisted():
    data = {"jobs": [{"id": "1", "title": "Dev", "jobUrl": "u", "isListed": False},
                     {"id": "2", "title": "Dev", "jobUrl": "u", "isRemote": True, "location": "Philippines",
                      "descriptionPlain": "x", "publishedAt": "2026-11-28T01:00:00.000+00:00"}]}
    jobs = parse_ashby(data, "acme")
    assert [j.external_id for j in jobs] == ["2"] and jobs[0].remote is True


def test_workable():
    data = {"name": "WorkCo", "jobs": [{"shortcode": "ABC", "title": "Web Developer", "url": "http://w/1",
                                        "city": "Makati", "country": "Philippines", "telecommuting": False,
                                        "description": "d", "published_on": "2026-11-27"}]}
    job = parse_workable(data, "workco")[0]
    assert job.company == "WorkCo" and "Makati" in job.location and job.remote is None


def test_parsers_tolerate_empty():
    assert parse_greenhouse({}, "x") == [] and parse_lever(None, "x") == []
    assert parse_ashby({}, "x") == [] and parse_workable({}, "x") == []


def test_freehire_parse():
    raw = {"id": "react-dev-acme-1", "title": "React Developer", "company": "Acme", "location": "Remote",
           "date": "2026-11-28T09:00:00Z", "description": "Build things", "seniority": "junior"}
    job = parse_result(raw, "https://freehire.me")
    assert job.url == "https://freehire.me/jobs/react-dev-acme-1" and job.remote is True
    assert job.extra["seniority"] == "junior"
    assert parse_result({"id": "x"}, "https://freehire.me") is None


def test_freehire_extract_results_shapes():
    assert extract_results({"results": [{"a": 1}]}) == [{"a": 1}]
    assert extract_results({"jobs": [{"a": 1}]}) == [{"a": 1}]
    assert extract_results([{"a": 1}, "junk"]) == [{"a": 1}]
    assert extract_results({"error": "x"}) == []


SEARCH_HTML = """
<ul><li><div class="base-card" data-entity-urn="urn:li:jobPosting:4001">
  <a class="base-card__full-link" href="https://ph.linkedin.com/jobs/view/dev-4001?x=1"></a>
  <h3 class="base-search-card__title">Junior Web Developer</h3>
  <h4 class="base-search-card__subtitle">Acme PH</h4>
  <span class="job-search-card__location">Makati, Metro Manila, Philippines</span>
  <time datetime="2026-11-28">25 minutes ago</time></div></li>
<li><div data-entity-urn="urn:li:jobPosting:4002"><h3 class="base-search-card__title">Data Analyst</h3>
  <span class="job-search-card__location">Remote</span></div></li></ul>"""


def test_linkedin_search_parse():
    jobs = parse_search_html(SEARCH_HTML, now=NOW)
    assert len(jobs) == 2
    first = jobs[0]
    assert first.external_id == "4001" and first.company == "Acme PH"
    assert first.url == "https://www.linkedin.com/jobs/view/4001"
    assert (NOW - first.posted_at).total_seconds() == 25 * 60
    assert jobs[1].remote is True and jobs[1].company == "Unknown"


def test_linkedin_relative_time():
    assert parse_relative("3 hours ago", NOW) == NOW.replace(hour=9)
    assert parse_relative("Just now", NOW) == NOW
    assert parse_relative("nonsense", NOW) is None


def test_linkedin_detail_parse():
    html = """<div class="show-more-less-html__markup"><p>Build React apps</p></div>
    <ul><li class="description__job-criteria-item"><h3>Seniority level</h3><span>Entry level</span></li>
    <li class="description__job-criteria-item"><h3>Employment type</h3><span>Full-time</span></li></ul>"""
    desc, extra = parse_detail_html(html)
    assert "React" in desc and extra == {"seniority": "Entry level", "employment_type": "Full-time"}
    assert parse_detail_html("") == ("", {})
