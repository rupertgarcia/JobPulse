from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

DEFAULTS: dict = {
    "poll_minutes": 30,
    "db_path": "data/jobpulse.db",
    "freshness_hours": 6,
    "alert_threshold": 70,
    "max_alerts_per_cycle": 5,
    "min_keyword_score": 35,
    "llm": {
        "enabled": True,
        "host": "http://localhost:11434",
        "model": "qwen2.5:3b",
        "timeout_seconds": 120,
        "max_jobs_per_cycle": 8,
        "max_description_chars": 3500,
        "llm_weight": 0.7,
    },
    "notify": {"telegram": True, "desktop": True},
    "resume": {
        "master_path": "resume/master_resume.md",
        "template_path": "resume/resume_template.tex",
        "output_dir": "data/resumes",
        "compile": True,          # needs pdflatex (MiKTeX/TeX Live); otherwise only the .tex is written
        "max_projects": 3,
    },
    "sources": {
        "ats": {"enabled": True, "companies_file": "companies.yaml"},
        "freehire": {
            "enabled": True,
            "base_url": "https://freehire.me",
            "limit": 25,
            "job_age_days": 3,
            "request_delay_seconds": 1,
            "searches": [{"country": "PH"}],
        },
        "linkedin": {
            "enabled": True,
            "window_minutes": 90,
            "max_catchup_hours": 24,
            "max_details_per_cycle": 40,
            "request_delay_seconds": 2,
            "experience_levels": "2,3",
            "queries": [{"keywords": "software developer", "location": "Philippines"}],
        },
        "jobstreet": {
            "enabled": True,
            "base_url": "https://ph.jobstreet.com",
            "graphql_path": "/graphql",
            "graphql_params": {},
            "site_key": "PH-Main",
            "locale": "en-PH",
            "page_size": 32,
            "max_catchup_days": 7,
            "max_details_per_cycle": 30,
            "request_delay_seconds": 2,
            "queries": [{"keywords": "software developer", "where": "Philippines"}],
        },
        "indeed": {
            "enabled": False,
            "base_url": "https://ph.indeed.com",
            "headless": True,
            "max_catchup_days": 3,
            "request_delay_seconds": 4,
            "queries": [{"keywords": "software developer", "location": "Philippines"}],
        },
    },
}

PROFILE_DEFAULTS: dict = {
    "experience_level": "entry",
    "max_years_required": 2,
    "target_titles": [],
    "exclude_title_words": [],
    "skills": {"strong": [], "familiar": []},
    "projects": [],
    "certifications": [],
    "locations": {"remote": True, "remote_ok_words": [], "onsite_hybrid_areas": []},
}


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (over or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_env(path: Path | None = None) -> None:
    """Load KEY=VALUE lines from .env into os.environ (existing variables win)."""
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _read_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def load_config(path: str | Path | None = None) -> dict:
    cfg = deep_merge(DEFAULTS, _read_yaml(Path(path) if path else ROOT / "config.yaml"))
    db_path = Path(cfg["db_path"])
    if not db_path.is_absolute() and str(db_path) != ":memory:":
        cfg["db_path"] = str(ROOT / db_path)
    return cfg


def load_profile(path: str | Path | None = None) -> dict:
    return deep_merge(PROFILE_DEFAULTS, _read_yaml(Path(path) if path else ROOT / "profile.yaml"))
