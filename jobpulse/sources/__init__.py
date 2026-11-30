from __future__ import annotations

from pathlib import Path

from .ats import load_ats_sources
from .base import Source
from .freehire import FreehireSource
from .indeed import IndeedSource
from .jobstreet import JobStreetSource
from .linkedin import LinkedInSource


def build_sources(cfg: dict, root: Path) -> list[Source]:
    sources: list[Source] = []
    conf = cfg.get("sources", {})
    if conf.get("ats", {}).get("enabled"):
        sources += load_ats_sources(root / conf["ats"].get("companies_file", "companies.yaml"))
    if conf.get("freehire", {}).get("enabled"):
        sources.append(FreehireSource(conf["freehire"]))
    if conf.get("linkedin", {}).get("enabled"):
        sources.append(LinkedInSource(conf["linkedin"]))
    if conf.get("jobstreet", {}).get("enabled"):
        sources.append(JobStreetSource(conf["jobstreet"]))
    if conf.get("indeed", {}).get("enabled"):
        sources.append(IndeedSource(conf["indeed"]))
    return sources
