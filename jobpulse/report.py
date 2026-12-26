"""`python -m jobpulse report`: where jobs come from, why they get rejected, and how old they really are."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import median
from urllib.parse import urlparse

from .models import parse_dt, utcnow


def _bucket(reason: str) -> str:
    reason = (reason or "(none)").strip()
    reason = re.sub(r"requires \d+\+ years.*", "requires more years than your limit", reason)
    reason = re.sub(r"^remote role tied to .*", "remote role tied to a named place", reason)
    reason = re.sub(r"^excluded title word: .*", "excluded title word", reason)
    reason = re.sub(r"^seniority: .*", "seniority label (senior/lead/...)", reason)
    return reason


def build_report(db, days: int = 7) -> str:
    now = utcnow()
    cutoff = (now - timedelta(days=days)).isoformat()
    rows = db.conn.execute("SELECT * FROM jobs WHERE first_seen_at >= ?", (cutoff,)).fetchall()
    out = [f"Job Pulse report: jobs first seen in the last {days} day(s)  ({len(rows)} stored)", ""]
    if not rows:
        return "\n".join(out + ["Nothing stored in that window. Run `python -m jobpulse run` first."])

    # 1) per source
    out.append("1. What each source gave you")
    out.append(f"   {'source':<22}{'seen':>6}{'kept':>6}{'kept %':>8}{'post-to-seen lag':>20}")
    by_src: dict[str, list] = defaultdict(list)
    for r in rows:
        by_src[r["source"].split(":")[0]].append(r)
    for src, items in sorted(by_src.items(), key=lambda kv: -len(kv[1])):
        kept = sum(1 for r in items if r["passed"])
        lags = []
        for r in items:
            p, s = parse_dt(r["posted_at"]), parse_dt(r["first_seen_at"])
            if p and s:
                lags.append((s - p).total_seconds() / 3600)
        lag = f"median {median(lags):.1f}h, max {max(lags):.0f}h" if lags else "no post dates"
        out.append(f"   {src:<22}{len(items):>6}{kept:>6}{100 * kept // len(items):>7}%{lag:>28}")
    out.append("   (lag = how long after its posted date Job Pulse first saw it. If a source's lag is near zero for")
    out.append("   every job, its 'posted' date is probably the day the aggregator indexed it, not the real post date.)")

    # 2) rejections
    out += ["", "2. Why jobs were rejected"]
    rej = [r for r in rows if not r["passed"]]
    reasons = Counter(_bucket(r["filter_reason"]) for r in rej)
    out.append(f"   {len(rej)} rejected, {len(rows) - len(rej)} kept")
    for reason, n in reasons.most_common(8):
        ex = [r["title"][:38] for r in rej if _bucket(r["filter_reason"]) == reason][:2]
        out.append(f"   {n:>5}  {reason}   e.g. {'; '.join(ex)}")
    missed = Counter(r["title"].strip().lower() for r in rej if r["filter_reason"] == "title not in target roles")
    if missed:
        out += ["", "   Most common titles rejected as 'not a target role' (add real fits to target_titles):"]
        out += [f"   {n:>5}  {t[:60]}" for t, n in missed.most_common(12)]

    # 3) kept jobs
    kept = [r for r in rows if r["passed"]]
    out += ["", "3. Kept jobs by fit (final score, or keyword score when Ollama hasn't reviewed it)"]
    bands = Counter()
    for r in kept:
        s = r["final_score"] if r["final_score"] is not None else (r["kw_score"] or 0)
        bands["70+" if s >= 70 else "55-69" if s >= 55 else "40-54" if s >= 40 else "under 40"] += 1
    out.append("   " + ",  ".join(f"{k}: {bands[k]}" for k in ("70+", "55-69", "40-54", "under 40")))
    out.append(f"   not yet reviewed by Ollama: {sum(1 for r in kept if r['llm_score'] is None)} of {len(kept)}")

    out += ["", "   Top kept jobs (check the location, the real posted date and where Apply leads):"]
    def fit(r): return r["final_score"] if r["final_score"] is not None else (r["kw_score"] or 0)
    for r in sorted(kept, key=fit, reverse=True)[:12]:
        host = urlparse(r["url"] or "").netloc.replace("www.", "")[:26]
        out.append(f"   {fit(r):>3}  {r['title'][:34]:<34} | {(r['location'] or '-')[:24]:<24} | posted {(r['posted_at'] or '?')[:10]} | {r['source'][:10]:<10} -> {host}")

    # 4) source health
    out += ["", "4. Source health (last 5 runs each)"]
    for (src,) in db.conn.execute("SELECT DISTINCT source FROM source_runs ORDER BY source").fetchall():
        runs = db.conn.execute("SELECT ok, n_jobs, error FROM source_runs WHERE source = ? ORDER BY id DESC LIMIT 5", (src,)).fetchall()
        line = " ".join(f"{r['n_jobs']}" if r["ok"] else "FAIL" for r in runs)
        err = next((r["error"] for r in runs if not r["ok"] and r["error"]), "")
        out.append(f"   {src:<22} {line}" + (f"   last error: {err[:90]}" if err else ""))
    return "\n".join(out)
