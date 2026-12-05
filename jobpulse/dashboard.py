"""Local web dashboard (FastAPI). Binds to 127.0.0.1 only; POSTs need a JSON body, which
makes browsers send a CORS preflight, so other websites can't trigger actions on it."""

from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse

from .config import ROOT
from .db import Database
from .llm_score import OllamaScorer
from .models import parse_dt, utcnow
from .notify import Notifier
from .pipeline import run_cycle
from .resume import ResumeError, generate_from_config
from .resume_master import MasterError
from .ranking import age_hours, fmt_age, rank_score
from .sources import build_sources

log = logging.getLogger("jobpulse.dashboard")

STATUSES = ("new", "saved", "applied", "dismissed")
PAGE = Path(__file__).parent / "static" / "index.html"


def row_to_dict(row, now, window_h: float) -> dict:
    age = age_hours(parse_dt(row["posted_at"]), parse_dt(row["first_seen_at"]), now)
    fit = row["final_score"] if row["final_score"] is not None else row["kw_score"]
    fit = int(fit or 0)
    return {
        "id": row["id"],
        "title": row["title"],
        "company": row["company"],
        "location": row["location"] or "",
        "remote": None if row["remote"] is None else bool(row["remote"]),
        "url": row["url"] or "",
        "source": row["source"],
        "fit": fit,
        "kw_score": row["kw_score"],
        "llm_score": row["llm_score"],
        "reason": row["llm_reason"] or "",
        "matched": json.loads(row["matched"]) if row["matched"] else [],
        "gaps": json.loads(row["llm_gaps"]) if row["llm_gaps"] else [],
        "flagged": bool(row["notes"]),
        "age_hours": round(age, 2),
        "age_label": fmt_age(age),
        "posted_at": row["posted_at"],
        "first_seen_at": row["first_seen_at"],
        "status": row["status"],
        "alerted": row["alerted_at"] is not None,
        "baseline": bool(row["baseline"]),
        "rank": rank_score(fit, age, window_h),
    }


def create_app(cfg: dict, profile: dict) -> FastAPI:
    app = FastAPI(title="Job Pulse", docs_url=None, redoc_url=None)
    state = {"running": False, "last": None, "lock": threading.Lock()}

    def open_db() -> Database:
        return Database(cfg["db_path"])  # one connection per request: sqlite objects aren't thread-safe

    @app.get("/", response_class=HTMLResponse)
    def index():
        return PAGE.read_text(encoding="utf-8")

    @app.get("/api/jobs")
    def jobs(status: str = Query("new"), min_fit: int = Query(0, ge=0, le=100),
             max_age_hours: float = Query(168, gt=0), q: str = Query("", max_length=100),
             sort: str = Query("best")):
        if sort not in ("best", "fit", "newest"):
            raise HTTPException(400, "bad sort")
        if status != "all" and status not in STATUSES:
            raise HTTPException(400, "bad status")
        db = open_db()
        try:
            now, window = utcnow(), float(cfg["freshness_hours"])
            items = [row_to_dict(r, now, window) for r in db.list_jobs(status, limit=2000)]
        finally:
            db.close()
        needle = q.strip().lower()
        items = [
            i for i in items
            if i["fit"] >= min_fit and i["age_hours"] <= max_age_hours
            and (not needle or needle in f"{i['title']} {i['company']} {i['location']}".lower())
        ]
        if sort == "fit":
            items.sort(key=lambda i: (i["fit"], -i["age_hours"]), reverse=True)
        elif sort == "newest":
            items.sort(key=lambda i: i["age_hours"])
        else:
            items.sort(key=lambda i: (i["rank"], -i["age_hours"]), reverse=True)
        return {"jobs": items, "threshold": cfg["alert_threshold"], "freshness_hours": window}

    @app.get("/api/stats")
    def stats():
        db = open_db()
        try:
            counts = db.counts()
            per_status = {
                r["status"]: r["n"] for r in db.conn.execute(
                    "SELECT status, COUNT(*) AS n FROM jobs WHERE passed = 1 GROUP BY status")
            }
            sources = db.source_status()
        finally:
            db.close()
        return {"counts": counts, "status": per_status, "sources": sources,
                "running": state["running"], "last_run": state["last"]}

    @app.post("/api/jobs/{job_id}/status")
    def set_status(job_id: int, body: dict = Body(...)):
        status = body.get("status")
        if status not in STATUSES:
            raise HTTPException(400, "bad status")
        db = open_db()
        try:
            if db.conn.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone() is None:
                raise HTTPException(404, "no such job")
            db.set_status(job_id, status)
        finally:
            db.close()
        return {"ok": True, "id": job_id, "status": status}

    def resume_dir() -> Path:
        p = Path(cfg["resume"]["output_dir"])
        return p if p.is_absolute() else ROOT / p

    @app.post("/api/jobs/{job_id}/resume")
    def make_resume(job_id: int, body: dict = Body(default={})):
        db = open_db()
        try:
            row = db.conn.execute("SELECT title, company, description FROM jobs WHERE id = ?", (job_id,)).fetchone()
        finally:
            db.close()
        if row is None:
            raise HTTPException(404, "no such job")
        try:
            res = generate_from_config(cfg, row["title"], row["company"], row["description"] or "")
        except (ResumeError, MasterError, OSError) as exc:
            raise HTTPException(422, str(exc)[:300])
        return {"files": [f.name for f in (res.pdf, res.tex_path, res.notes_path) if f],
                "pages": res.pages, "tags": res.plan.tags, "gaps": [c for c, _ in res.plan.gaps][:8],
                "compile_error": res.compile_error}

    @app.get("/api/files/{name}")
    def get_file(name: str):
        media = {".pdf": "application/pdf", ".tex": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8"}
        path = resume_dir() / name
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,150}", name) or ".." in name or path.suffix not in media or not path.is_file():
            raise HTTPException(404, "not found")
        return FileResponse(path, media_type=media[path.suffix],
                            headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": f'inline; filename="{name}"'})

    def _worker() -> None:
        db = open_db()
        try:
            scorer = OllamaScorer.from_config(cfg) if cfg["llm"].get("enabled", True) else None
            result = run_cycle(cfg, profile, db, build_sources(cfg, ROOT), scorer, Notifier(cfg))
            state["last"] = {"at": utcnow().isoformat(timespec="seconds"), "summary": result.summary()}
        except Exception as exc:  # surface the failure instead of dying silently in a thread
            log.exception("manual run failed")
            state["last"] = {"at": utcnow().isoformat(timespec="seconds"), "summary": f"failed: {exc}"[:300]}
        finally:
            db.close()
            state["running"] = False

    @app.post("/api/run")
    def run_now(body: dict = Body(default={})):
        with state["lock"]:
            if state["running"]:
                return {"started": False, "reason": "a run is already in progress"}
            state["running"] = True
        threading.Thread(target=_worker, daemon=True).start()
        return {"started": True}

    return app
