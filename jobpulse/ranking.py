from __future__ import annotations

from datetime import datetime


def age_hours(posted_at: datetime | None, first_seen_at: datetime | None, now: datetime) -> float:
    ref = posted_at or first_seen_at
    if ref is None:
        return 0.0
    return max(0.0, (now - ref).total_seconds() / 3600)


def fmt_age(hours: float) -> str:
    if hours < 1:
        return f"{max(1, int(hours * 60))} min"
    if hours < 48:
        return f"{hours:.0f} h"
    return f"{hours / 24:.0f} d"


def combine(kw: int | None, llm: int | None, llm_weight: float = 0.7) -> int:
    """Blend keyword and LLM scores; fall back to whichever exists."""
    if llm is None:
        return int(kw or 0)
    if kw is None:
        return int(llm)
    return round(llm_weight * llm + (1 - llm_weight) * kw)


def freshness_bonus(age_h: float, window_h: float, max_bonus: int = 15) -> int:
    """Newer postings rank higher: a good match from 20 minutes ago beats the same match from yesterday."""
    if window_h <= 0 or age_h >= window_h:
        return 0
    return round(max_bonus * (1 - age_h / window_h))


def rank_score(final: int, age_h: float, window_h: float) -> int:
    return final + freshness_bonus(age_h, window_h)
