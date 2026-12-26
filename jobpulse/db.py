from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from .models import Job, parse_dt, to_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT UNIQUE NOT NULL,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    title TEXT, company TEXT, location TEXT, remote INTEGER, url TEXT, description TEXT,
    posted_at TEXT,
    first_seen_at TEXT NOT NULL,
    passed INTEGER NOT NULL,
    filter_reason TEXT,
    notes TEXT,
    kw_score INTEGER,
    matched TEXT,
    llm_score INTEGER, llm_verdict TEXT, llm_reason TEXT, llm_gaps TEXT,
    llm_attempts INTEGER NOT NULL DEFAULT 0,
    final_score INTEGER,
    baseline INTEGER NOT NULL DEFAULT 0,
    alerted_at TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    UNIQUE (source, external_id)
);
CREATE INDEX IF NOT EXISTS idx_jobs_alert ON jobs (passed, baseline, alerted_at, final_score);
CREATE TABLE IF NOT EXISTS source_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    ran_at TEXT NOT NULL,
    ok INTEGER NOT NULL,
    n_jobs INTEGER NOT NULL DEFAULT 0,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_source ON source_runs (source, ok, ran_at);
"""

_EFFECTIVE_TIME = "COALESCE(posted_at, first_seen_at)"


def _cutoff(now: datetime, hours: float) -> str:
    return to_iso(now - timedelta(hours=hours))  # type: ignore[return-value]


class Database:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), timeout=30)  # wait, don't fail, if another process is writing
        self.conn.row_factory = sqlite3.Row
        if str(path) != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---- ingestion -------------------------------------------------------------

    def seen(self, job: Job) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM jobs WHERE (source = ? AND external_id = ?) OR fingerprint = ? LIMIT 1",
            (job.source, job.external_id, job.fingerprint()),
        ).fetchone()
        return row is not None

    def insert_job(
        self, job: Job, *, passed: bool, reason: str, kw: int, matched: list[str],
        baseline: bool, notes: str, now: datetime,
    ) -> int | None:
        try:
            cur = self.conn.execute(
                """INSERT INTO jobs (fingerprint, source, external_id, title, company, location,
                       remote, url, description, posted_at, first_seen_at, passed, filter_reason,
                       notes, kw_score, matched, final_score, baseline)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    job.fingerprint(), job.source, job.external_id, job.title, job.company,
                    job.location, None if job.remote is None else int(job.remote), job.url,
                    job.description, to_iso(job.posted_at), to_iso(now), int(passed), reason,
                    notes, kw, json.dumps(matched), kw if passed else None, int(baseline),
                ),
            )
            self.conn.commit()
            return cur.lastrowid
        except sqlite3.IntegrityError:
            return None

    def record_run(self, source: str, ok: bool, n_jobs: int, error: str | None, now: datetime) -> None:
        self.conn.execute(
            "INSERT INTO source_runs (source, ran_at, ok, n_jobs, error) VALUES (?,?,?,?,?)",
            (source, to_iso(now), int(ok), n_jobs, error),
        )
        self.conn.commit()

    def last_success(self, source: str) -> datetime | None:
        row = self.conn.execute(
            "SELECT MAX(ran_at) AS t FROM source_runs WHERE source = ? AND ok = 1", (source,)
        ).fetchone()
        return parse_dt(row["t"]) if row and row["t"] else None

    # ---- LLM stage -------------------------------------------------------------

    def llm_candidates(
        self, now: datetime, fresh_hours: float, min_kw: int, limit: int,
        *, any_age: bool = False, include_baseline: bool = False,
    ) -> list[sqlite3.Row]:
        sql = ["SELECT * FROM jobs WHERE passed = 1 AND llm_score IS NULL AND llm_attempts < 2",
               "AND status = 'new' AND kw_score >= ?"]
        args: list = [min_kw]
        if not include_baseline:
            sql.append("AND baseline = 0")
        if not any_age:
            sql.append(f"AND {_EFFECTIVE_TIME} >= ?")
            args.append(_cutoff(now, fresh_hours))
        sql.append("ORDER BY kw_score DESC, first_seen_at DESC LIMIT ?")
        args.append(limit)
        return self.conn.execute(" ".join(sql), args).fetchall()

    def update_llm(self, job_id: int, score: int, verdict: str, reason: str,
                   gaps: list[str], final: int) -> None:
        self.conn.execute(
            """UPDATE jobs SET llm_score = ?, llm_verdict = ?, llm_reason = ?, llm_gaps = ?,
                   llm_attempts = llm_attempts + 1, final_score = ? WHERE id = ?""",
            (score, verdict, reason, json.dumps(gaps), final, job_id),
        )
        self.conn.commit()

    def bump_llm_attempt(self, job_id: int) -> None:
        self.conn.execute("UPDATE jobs SET llm_attempts = llm_attempts + 1 WHERE id = ?", (job_id,))
        self.conn.commit()

    # ---- alerts ----------------------------------------------------------------

    def alert_candidates(self, now: datetime, fresh_hours: float, threshold: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            f"""SELECT * FROM jobs WHERE passed = 1 AND baseline = 0 AND alerted_at IS NULL
                    AND status = 'new' AND final_score >= ? AND {_EFFECTIVE_TIME} >= ?
                ORDER BY final_score DESC, first_seen_at DESC""",
            (threshold, _cutoff(now, fresh_hours)),
        ).fetchall()

    def mark_alerted(self, job_id: int, now: datetime) -> None:
        self.conn.execute("UPDATE jobs SET alerted_at = ? WHERE id = ?", (to_iso(now), job_id))
        self.conn.commit()

    def set_status(self, job_id: int, status: str) -> None:
        self.conn.execute("UPDATE jobs SET status = ? WHERE id = ?", (status, job_id))
        self.conn.commit()

    # ---- reporting -------------------------------------------------------------

    def top(self, limit: int = 20) -> list[sqlite3.Row]:
        return self.conn.execute(
            """SELECT * FROM jobs WHERE passed = 1 AND status = 'new'
               ORDER BY COALESCE(final_score, kw_score) DESC, first_seen_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()

    def reenrich_candidates(self, source: str, limit: int, max_len: int = 700) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM jobs WHERE source = ? AND passed = 1 AND status = 'new' AND LENGTH(COALESCE(description,'')) < ? "
            "ORDER BY first_seen_at DESC LIMIT ?", (source, max_len, limit)).fetchall()

    def apply_enrichment(self, job_id: int, description: str, *, passed: bool, reason: str, kw: int, matched: list[str]) -> None:
        """Store a fuller description and the re-computed score; clear the model score so `rescore` redoes it."""
        self.conn.execute(
            """UPDATE jobs SET description = ?, passed = ?, filter_reason = ?, kw_score = ?, matched = ?,
                      final_score = ?, llm_score = NULL, llm_verdict = NULL, llm_reason = NULL, llm_gaps = NULL,
                      llm_attempts = 0 WHERE id = ?""",
            (description, int(passed), reason, kw, json.dumps(matched), kw if passed else None, job_id))
        self.conn.commit()

    def refilter(self, evaluate_fn) -> list[tuple[int, str, str]]:
        """Re-run the hard filters over stored jobs; mark newly failing ones as not passed."""
        from .pipeline import job_from_row
        dropped = []
        for row in self.conn.execute("SELECT * FROM jobs WHERE passed = 1").fetchall():
            res = evaluate_fn(job_from_row(row))
            if not res.passed:
                self.conn.execute("UPDATE jobs SET passed = 0, filter_reason = ? WHERE id = ?", (res.reason, row["id"]))
                dropped.append((row["id"], row["title"], res.reason))
        self.conn.commit()
        return dropped

    def list_jobs(self, status: str = "new", limit: int = 500) -> list[sqlite3.Row]:
        """Jobs that passed the hard filters, newest first. status='all' returns every status."""
        sql = "SELECT * FROM jobs WHERE passed = 1"
        args: list = []
        if status != "all":
            sql += " AND status = ?"
            args.append(status)
        sql += f" ORDER BY {_EFFECTIVE_TIME} DESC LIMIT ?"
        args.append(limit)
        return self.conn.execute(sql, args).fetchall()

    def source_status(self) -> list[dict]:
        """Latest run per source, so the dashboard can show which feeds are healthy."""
        rows = self.conn.execute(
            """SELECT r.source, r.ran_at, r.ok, r.n_jobs, r.error FROM source_runs r
               JOIN (SELECT source, MAX(id) AS mid FROM source_runs GROUP BY source) m ON r.id = m.mid
               ORDER BY r.source"""
        ).fetchall()
        return [dict(r) for r in rows]

    def counts(self) -> dict[str, int]:
        row = self.conn.execute(
            """SELECT COUNT(*) AS total, COALESCE(SUM(passed), 0) AS passed,
                      COALESCE(SUM(alerted_at IS NOT NULL), 0) AS alerted,
                      COALESCE(SUM(llm_score IS NOT NULL), 0) AS llm_scored
               FROM jobs"""
        ).fetchone()
        return dict(row)
