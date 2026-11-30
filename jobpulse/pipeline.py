"""One Job Pulse cycle: fetch -> dedupe -> filter -> keyword score -> LLM score -> alert."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime

from .db import Database
from .filters import FilterResult, evaluate, title_check
from .guard import sanitize
from .keyword_score import KeywordResult, keyword_score
from .models import Job, parse_dt, utcnow
from .ranking import combine
from .sources.base import Source

log = logging.getLogger("jobpulse.pipeline")


@dataclass
class CycleStats:
    fetched: int = 0
    new: int = 0
    passed: int = 0
    llm_scored: int = 0
    alerted: int = 0
    baseline_sources: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)

    def summary(self) -> str:
        lines = [
            f"fetched {self.fetched} | new {self.new} | passed filters {self.passed} | "
            f"LLM-scored {self.llm_scored} | alerts {self.alerted}"
        ]
        if self.baseline_sources:
            lines.append(f"first run (stored silently, no alerts): {len(self.baseline_sources)} source(s)")
        for name, err in self.errors.items():
            lines.append(f"  ! {name}: {err}")
        return "\n".join(lines)


def job_from_row(row) -> Job:
    return Job(
        source=row["source"], external_id=row["external_id"], title=row["title"] or "",
        company=row["company"] or "", url=row["url"] or "", location=row["location"] or "",
        remote=None if row["remote"] is None else bool(row["remote"]),
        description=row["description"] or "", posted_at=parse_dt(row["posted_at"]),
    )


def _store(db: Database, profile: dict, job: Job, *, baseline: bool, now: datetime) -> tuple[bool, bool]:
    """Sanitize, filter, score and insert one job. Returns (inserted, passed)."""
    job.description, flags = sanitize(job.description, max_chars=20000)
    if flags:
        log.info("posting %r: %s", job.title, ", ".join(flags))
    result = evaluate(job, profile)
    kw = keyword_score(job, profile) if result.passed else KeywordResult(0, [])
    rid = db.insert_job(job, passed=result.passed, reason=result.reason, kw=kw.score,
                        matched=kw.matched, baseline=baseline, notes=",".join(flags), now=now)
    return rid is not None, result.passed and rid is not None


def ingest_source(db: Database, profile: dict, source: Source, jobs: list[Job], *,
                  baseline: bool, now: datetime, stats: CycleStats) -> None:
    fresh, seen_fps = [], set()
    for job in jobs:
        fp = job.fingerprint()
        if fp in seen_fps or db.seen(job):
            continue
        seen_fps.add(fp)
        fresh.append(job)

    if source.needs_enrich and fresh:
        keep: list[Job] = []
        for job in fresh:
            check: FilterResult = title_check(job, profile)
            if check.passed:
                keep.append(job)
            else:  # cheap title rejection: don't spend a detail request on it
                inserted, _ = _store(db, profile, job, baseline=baseline, now=now)
                stats.new += int(inserted)
        fresh = source.enrich(keep)

    for job in fresh:
        inserted, passed = _store(db, profile, job, baseline=baseline, now=now)
        stats.new += int(inserted)
        stats.passed += int(passed)


def run_llm_stage(db: Database, profile: dict, cfg: dict, scorer, now: datetime, *,
                  any_age: bool = False, include_baseline: bool = False,
                  limit: int | None = None) -> int:
    ok, message = scorer.health()
    if not ok:
        log.warning(message)
        return 0
    llm_cfg = cfg["llm"]
    rows = db.llm_candidates(
        now, cfg["freshness_hours"], cfg["min_keyword_score"],
        limit or int(llm_cfg.get("max_jobs_per_cycle", 8)),
        any_age=any_age, include_baseline=include_baseline,
    )
    scored = 0
    for row in rows:
        result = scorer.score(profile, job_from_row(row))
        if result is None:
            db.bump_llm_attempt(row["id"])
            continue
        final = combine(row["kw_score"], result.score, float(llm_cfg.get("llm_weight", 0.7)))
        db.update_llm(row["id"], result.score, result.verdict, result.reason,
                      result.gaps + [f"red flag: {r}" for r in result.red_flags], final)
        scored += 1
    return scored


def run_alert_stage(db: Database, cfg: dict, notifier, now: datetime, *, dry_run: bool = False) -> int:
    rows = db.alert_candidates(now, cfg["freshness_hours"], cfg["alert_threshold"])
    cap = int(cfg["max_alerts_per_cycle"])
    sent = 0
    for row in rows[:cap]:
        if dry_run:
            print(f"[dry-run] would alert: {row['title']} @ {row['company']} ({row['final_score']}/100)")
            continue
        notifier.send(row, now)
        db.mark_alerted(row["id"], now)
        sent += 1
    if len(rows) > cap and not dry_run:
        notifier.send_text(f"+{len(rows) - cap} more matches waiting. Run: python -m jobpulse list")
    return sent


def run_cycle(cfg: dict, profile: dict, db: Database, sources: list[Source], scorer, notifier, *,
              now: datetime | None = None, dry_run: bool = False, no_baseline: bool = False) -> CycleStats:
    now = now or utcnow()
    stats = CycleStats()

    for source in sources:
        since = db.last_success(source.name)
        baseline = since is None and not no_baseline
        try:
            jobs = source.fetch(since=since)
        except Exception as exc:  # one broken source must never stop the cycle
            short = str(exc).replace("\n", " ")[:160]
            stats.errors[source.name] = short
            db.record_run(source.name, False, 0, short, now)
            log.warning("source %s failed: %s", source.name, short)
            continue
        stats.fetched += len(jobs)
        if baseline:
            stats.baseline_sources.append(source.name)
        ingest_source(db, profile, source, jobs, baseline=baseline, now=now, stats=stats)
        db.record_run(source.name, True, len(jobs), None, now)

    if scorer is not None and cfg["llm"].get("enabled", True):
        stats.llm_scored = run_llm_stage(db, profile, cfg, scorer, now)

    stats.alerted = run_alert_stage(db, cfg, notifier, now, dry_run=dry_run)
    return stats
