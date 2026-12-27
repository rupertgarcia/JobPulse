"""Command line: python -m jobpulse <run|watch|list|check|rescore|test-notify>"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import ROOT, load_config, load_env, load_profile
from .db import Database
from .llm_score import OllamaScorer
from .models import parse_dt, utcnow
from .notify import Notifier
from .pipeline import run_cycle, run_llm_stage
from .ranking import age_hours, fmt_age, rank_score
from .sources import build_sources


def setup_logging(cfg: dict, verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    handlers: list[logging.Handler] = []
    if sys.stderr is not None:  # pythonw.exe (used by the scheduled task) has no console
        handlers.append(logging.StreamHandler())
    log_path = Path(cfg["db_path"]).parent / "jobpulse.log" if cfg["db_path"] != ":memory:" else None
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"))
    logging.basicConfig(level=level, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def make_scorer(cfg: dict, args) -> OllamaScorer | None:
    if getattr(args, "no_llm", False) or not cfg["llm"].get("enabled", True):
        return None
    return OllamaScorer.from_config(cfg)


def cmd_run(args, cfg, profile) -> int:
    db = Database(cfg["db_path"])
    stats = run_cycle(cfg, profile, db, build_sources(cfg, ROOT), make_scorer(cfg, args),
                      Notifier(cfg), dry_run=args.dry_run, no_baseline=args.no_baseline)
    print(stats.summary())
    return 0


def cmd_watch(args, cfg, profile) -> int:
    db = Database(cfg["db_path"])
    notifier, scorer = Notifier(cfg), make_scorer(cfg, args)
    interval = int(cfg["poll_minutes"]) * 60
    print(f"Job Pulse watching every {cfg['poll_minutes']} min. Ctrl+C to stop.")
    try:
        while True:
            started = time.monotonic()
            stats = run_cycle(cfg, profile, db, build_sources(cfg, ROOT), scorer, notifier,
                              dry_run=args.dry_run, no_baseline=args.no_baseline)
            print(f"[{time.strftime('%H:%M:%S')}] {stats.summary()}")
            time.sleep(max(30, interval - (time.monotonic() - started)))
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


def cmd_list(args, cfg, profile) -> int:
    db = Database(cfg["db_path"])
    now = utcnow()
    rows = db.top(args.limit * 3)
    window = float(cfg["freshness_hours"])
    ranked = []
    for r in rows:
        age = age_hours(parse_dt(r["posted_at"]), parse_dt(r["first_seen_at"]), now)
        ranked.append((rank_score(r["final_score"] or r["kw_score"] or 0, age, window), age, r))
    ranked.sort(key=lambda t: t[0], reverse=True)
    if not ranked:
        print("No matches stored yet. Run: python -m jobpulse run")
        return 0
    print(f"{'rank':>4} {'fit':>4} {'age':>7}  {'title':<42} {'company':<22} source")
    for rank, age, r in ranked[: args.limit]:
        fit = r["final_score"] if r["final_score"] is not None else r["kw_score"]
        print(f"{rank:>4} {fit:>4} {fmt_age(age):>7}  {r['title'][:41]:<42} {r['company'][:21]:<22} {r['source']}")
        print(f"{'':>20}{r['url']}")
    print(f"\n{db.counts()}")
    return 0


def cmd_rescore(args, cfg, profile) -> int:
    scorer = make_scorer(cfg, args)
    if scorer is None:
        print("LLM scoring is disabled in config.yaml")
        return 1
    db = Database(cfg["db_path"])
    n = run_llm_stage(db, profile, cfg, scorer, utcnow(), any_age=True, include_baseline=True, limit=args.limit)
    print(f"LLM-scored {n} stored job(s). Use `python -m jobpulse list` to see the new ranking.")
    return 0


def cmd_check(args, cfg, profile) -> int:
    print(f"database: {cfg['db_path']}")
    print(f"profile: {len(profile['target_titles'])} target titles, "
          f"{len(profile['skills']['strong'])} strong skills, "
          f"{len(profile['locations']['onsite_hybrid_areas'])} areas")
    print("alerts: " + Notifier(cfg).status())
    if cfg["llm"].get("enabled", True):
        ok, msg = OllamaScorer.from_config(cfg).health()
        print(("llm: OK - " if ok else "llm: PROBLEM - ") + msg)
    else:
        print("llm: disabled")
    sources = build_sources(cfg, ROOT)
    print(f"sources: {len(sources)} configured")
    if args.sources:
        for src in sources:
            try:
                jobs = src.fetch()
                print(f"  {src.name}: {len(jobs)} job(s) fetched")
                if jobs and getattr(src, "needs_enrich", False):  # does the job page give us the full text?
                    sample = jobs[0]
                    before = len(sample.description or "")
                    src.enrich([sample])
                    after = len(sample.description or "")
                    problem = getattr(src, "last_detail_error", "")
                    print(f"    full job text: {'OK' if after > before and not problem else 'NOT AVAILABLE'} "
                          f"({before} -> {after} chars)" + (f" - {problem}" if problem else ""))
            except Exception as exc:
                print(f"  {src.name}: FAILED - {exc}")
    else:
        print("  (add --sources to test-fetch each one)")
    return 0


def cmd_dashboard(args, cfg, profile) -> int:
    import threading
    import webbrowser

    import uvicorn

    from .dashboard import create_app

    url = f"http://127.0.0.1:{args.port}"
    print(f"Job Pulse dashboard at {url}  (Ctrl+C to stop)")
    if not args.no_open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(cfg, profile), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


def cmd_resume(args, cfg, profile) -> int:
    from .resume import ResumeError, generate_from_config, lint_master
    from .resume_master import MasterError, parse_master

    try:
        if args.lint:
            path = Path(cfg["resume"]["master_path"])
            master = parse_master((path if path.is_absolute() else ROOT / path).read_text(encoding="utf-8"))
            for line in lint_master(master) or ["Nothing to flag."]:
                print("-", line)
            return 0
        if args.job is not None:
            db = Database(cfg["db_path"])
            row = db.conn.execute("SELECT title, company, description FROM jobs WHERE id = ?", (args.job,)).fetchone()
            if row is None:
                print(f"No job with id {args.job}. IDs are shown by the dashboard and `list`.")
                return 1
            title, company, description = row["title"], row["company"], row["description"] or ""
        elif args.file:
            title, company = args.title or "", args.company or ""
            if not title:
                print("--title is required with --file")
                return 1
            description = Path(args.file).read_text(encoding="utf-8")
        else:
            print("Give --job ID, or --file jd.txt --title ..., or --lint")
            return 1
        res = generate_from_config(cfg, title, company, description, compile_pdf=False if args.no_compile else None)
    except (ResumeError, MasterError, OSError) as exc:
        print(f"Could not build the resume: {exc}")
        return 1
    print(f"Tags: {', '.join(res.plan.tags)} | bullets: {res.plan.total_bullets} | pages: "
          f"{res.pages if res.pages is not None else 'not verified'}")
    for f in (res.pdf, res.tex_path, res.notes_path):
        if f:
            print("  ", f)
    if res.compile_error:
        print("Compile problem:", res.compile_error)
    gaps = [c for c, _ in res.plan.gaps[:8]]
    if gaps:
        print("Listing keywords your master can't back up:", ", ".join(gaps))
    print("Read the _notes.md file before sending the resume.")
    return 0


def cmd_refilter(args, cfg, profile) -> int:
    from .filters import evaluate
    db = Database(cfg["db_path"])
    dropped = db.refilter(lambda job: evaluate(job, profile))
    for _id, title, reason in dropped[:40]:
        print(f"  dropped: {title[:50]} ({reason})")
    print(f"Re-checked stored jobs against the current filters: {len(dropped)} removed from your lists.")
    return 0


def cmd_reenrich(args, cfg, profile) -> int:
    """Give stored JobStreet jobs their full text, then re-score them (they were saved with a short teaser)."""
    from .filters import evaluate
    from .keyword_score import keyword_score
    from .pipeline import job_from_row

    src = next((s for s in build_sources(cfg, ROOT) if s.name == "jobstreet"), None)
    if src is None:
        print("JobStreet is not enabled in config.yaml")
        return 1
    db = Database(cfg["db_path"])
    rows = db.reenrich_candidates("jobstreet", args.limit)
    done = dropped = skipped = fails_in_a_row = 0
    for row in rows:
        job = job_from_row(row)
        src.enrich([job])
        if len(job.description or "") <= len(row["description"] or ""):
            skipped += 1  # often a job that was taken down; leave it as it is and carry on
            fails_in_a_row += 1
            err = getattr(src, "last_detail_error", "")
            if "rate limited" in err or fails_in_a_row >= 4:
                print("Stopping:", err or "several jobs in a row returned no text")
                break
            continue
        fails_in_a_row = 0
        res = evaluate(job, profile)
        kw = keyword_score(job, profile) if res.passed else None
        db.apply_enrichment(row["id"], job.description, passed=res.passed, reason=res.reason,
                            kw=kw.score if kw else 0, matched=kw.matched if kw else [])
        done += 1
        dropped += int(not res.passed)
    print(f"Loaded full text for {done} stored JobStreet job(s); {dropped} now fail your filters; "
          f"{skipped} had no text to load. "
          f"Next: python -m jobpulse rescore --limit 100")
    return 0


def cmd_report(args, cfg, profile) -> int:
    from .report import build_report
    print(build_report(Database(cfg["db_path"]), args.days))
    return 0


def cmd_test_notify(args, cfg, profile) -> int:
    row = {"title": "Junior Full Stack Developer (test)", "company": "Job Pulse",
           "location": "Makati, Metro Manila", "final_score": 88, "kw_score": 75, "llm_score": 92,
           "llm_reason": "Test alert: React/TypeScript stack matches, entry-level friendly.",
           "llm_gaps": "[]", "url": "https://example.com/job/1", "posted_at": None,
           "first_seen_at": utcnow().isoformat()}
    notifier = Notifier(cfg)
    print(notifier.status())
    notifier.send(row)
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles: don't crash on emoji
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="jobpulse", description="Job Pulse: local job finder")
    parser.add_argument("--config", help="path to config.yaml")
    parser.add_argument("--profile", help="path to profile.yaml")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    for name, helptext in (("run", "run one cycle"), ("watch", "run a cycle every poll_minutes")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("--dry-run", action="store_true", help="print alerts instead of sending/marking them")
        p.add_argument("--no-llm", action="store_true", help="skip Ollama scoring")
        p.add_argument("--no-baseline", action="store_true",
                       help="treat the very first run as live (alerts on fresh jobs) instead of silent")
    p = sub.add_parser("list", help="show ranked matches")
    p.add_argument("--limit", type=int, default=15)
    p = sub.add_parser("rescore", help="LLM-score stored jobs that have no LLM score yet")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--no-llm", action="store_true")
    p = sub.add_parser("check", help="verify config, Ollama, Telegram and sources")
    p.add_argument("--sources", action="store_true", help="also fetch from every source")
    sub.add_parser("test-notify", help="send a sample alert to every channel")
    p = sub.add_parser("reenrich", help="load full text for stored JobStreet jobs and re-score them")
    p.add_argument("--limit", type=int, default=60)
    p = sub.add_parser("report", help="why jobs are kept or rejected, per source")
    p.add_argument("--days", type=int, default=7)
    sub.add_parser("refilter", help="re-apply the current filters to jobs already stored")
    p = sub.add_parser("resume", help="build a tailored one-page resume from your master file")
    p.add_argument("--job", type=int, help="job id from the dashboard")
    p.add_argument("--file", help="text file holding a job description")
    p.add_argument("--title", help="job title (with --file)")
    p.add_argument("--company", help="company (with --file)")
    p.add_argument("--no-compile", action="store_true", help="write the .tex only")
    p.add_argument("--lint", action="store_true", help="check the master file for problems")
    p = sub.add_parser("dashboard", help="open the local web dashboard")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-open", action="store_true", help="don't open the browser automatically")

    args = parser.parse_args(argv)
    load_env()
    cfg, profile = load_config(args.config), load_profile(args.profile)
    setup_logging(cfg, args.verbose)
    handlers = {"run": cmd_run, "watch": cmd_watch, "list": cmd_list, "rescore": cmd_rescore,
                "check": cmd_check, "test-notify": cmd_test_notify, "dashboard": cmd_dashboard,
                "resume": cmd_resume, "refilter": cmd_refilter, "report": cmd_report, "reenrich": cmd_reenrich}
    return handlers[args.command](args, cfg, profile)


if __name__ == "__main__":
    raise SystemExit(main())
