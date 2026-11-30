from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_dt(value: Any) -> datetime | None:
    """Parse ISO strings, date strings and epoch seconds/milliseconds into aware UTC."""
    if value is None or value == "" or value == 0:
        return None
    try:
        if isinstance(value, (int, float)):
            seconds = value / 1000 if value > 1e11 else value
            return datetime.fromtimestamp(seconds, tz=timezone.utc)
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def norm_title(s: str) -> str:
    """Lowercase, strip punctuation, and unify front end / full stack / back end spellings."""
    t = re.sub(r"[^a-z0-9+#]+", " ", (s or "").lower())
    t = " ".join(t.split())
    for a, b in (("front end", "frontend"), ("full stack", "fullstack"), ("back end", "backend")):
        t = t.replace(a, b)
    return t


def _slug(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split())


@dataclass
class Job:
    source: str
    external_id: str
    title: str
    company: str
    url: str
    location: str = ""
    remote: bool | None = None
    description: str = ""
    posted_at: datetime | None = None
    extra: dict = field(default_factory=dict)

    def fingerprint(self) -> str:
        """Same company + title = same job, even when two sources list it."""
        key = f"{_slug(self.company)}|{norm_title(self.title)}"
        return hashlib.sha1(key.encode("utf-8")).hexdigest()
