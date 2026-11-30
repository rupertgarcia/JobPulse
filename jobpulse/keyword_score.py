"""Fast 0-100 keyword score: title match + skill overlap + entry-level signals."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from .filters import fold, required_years
from .models import Job, norm_title

ALIASES: dict[str, list[str]] = {
    "react": ["react", "reactjs", "react.js"],
    "node.js": ["node.js", "nodejs", "node js"],
    "javascript": ["javascript", "ecmascript"],
    "typescript": ["typescript"],
    "next.js": ["next.js", "nextjs"],
    "tailwind css": ["tailwind", "tailwindcss", "tailwind css"],
    "rest api": ["rest api", "rest apis", "restful"],
    "postgresql": ["postgresql", "postgres"],
    "html": ["html", "html5"],
    "css": ["css", "css3"],
    ".net": [".net", "dotnet", "asp.net"],
}

_ENTRY_CUES = re.compile(
    r"(?<![a-z0-9])(fresh(?:ly)? graduates?|entry[- ]level|junior|jr\.?|trainee|"
    r"no experience (?:required|needed)|0\s*[-–]\s*[12]\s*years?)(?![a-z0-9])"
)


@lru_cache(maxsize=512)
def _term_re(term: str) -> re.Pattern:
    return re.compile(r"(?<![a-z0-9+#])" + re.escape(term) + r"(?![a-z0-9+#])")


def _has_skill(text: str, skill: str) -> bool:
    terms = ALIASES.get(skill.lower(), [skill.lower()])
    return any(_term_re(t).search(text) for t in terms)


@dataclass
class KeywordResult:
    score: int
    matched: list[str]


def keyword_score(job: Job, profile: dict) -> KeywordResult:
    title_n = norm_title(job.title)
    text = fold(f"{job.title}\n{job.description}")
    skills = profile.get("skills", {})

    # Title: exact target match beats a partial one.
    title_pts = 0
    for target in (norm_title(t) for t in profile.get("target_titles", [])):
        if title_n == target:
            title_pts = 30
            break
        if re.search(rf"(?<![a-z0-9]){re.escape(target)}(?![a-z0-9])", title_n):
            title_pts = max(title_pts, 22)

    # Skills: strong = 3 points, familiar = 1; 18 points of evidence earns the full 50.
    matched: list[str] = []
    raw = 0
    for skill in skills.get("strong", []):
        if _has_skill(text, skill):
            matched.append(skill)
            raw += 3
    for skill in skills.get("familiar", []):
        if _has_skill(text, skill):
            matched.append(skill)
            raw += 1
    skill_pts = round(min(raw, 18) / 18 * 50)

    entry_pts = 10 if _ENTRY_CUES.search(text) else 0
    years = required_years(job.description)
    years_pts = 5 if years is None or years <= 1 else 0

    return KeywordResult(min(100, title_pts + skill_pts + entry_pts + years_pts), matched)
