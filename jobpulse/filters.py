"""Cheap, deterministic hard filters. A job that fails here never reaches the LLM."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .models import Job, norm_title


@dataclass
class FilterResult:
    passed: bool
    reason: str = ""


def fold(s: str | None) -> str:
    """Lowercase and strip accents (Biñan -> binan)."""
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


BLOCKED_REGIONS = [
    "us", "usa", "united states", "north america", "canada", "uk", "united kingdom",
    "europe", "emea", "eu", "latam", "latin america", "australia", "new zealand",
    "india", "germany", "france", "spain", "poland", "brazil", "mexico", "ireland",
    "netherlands", "israel", "south africa", "nigeria", "kenya", "argentina", "colombia",
    "japan", "tokyo", "russia", "moscow", "ukraine", "kyiv", "kazakhstan", "almaty", "belarus", "turkey",
    "china", "beijing", "shanghai", "korea", "seoul", "taiwan", "hong kong", "singapore", "malaysia",
    "thailand", "vietnam", "indonesia", "uae", "dubai", "saudi arabia", "egypt", "pakistan", "bangladesh",
    "italy", "portugal", "romania", "czech", "czechia", "hungary", "serbia", "bulgaria", "lithuania", "latvia",
    "estonia", "greece", "sweden", "norway", "denmark", "finland", "switzerland", "austria", "belgium",
    "chile", "peru", "costa rica", "uruguay", "croatia", "slovakia", "slovenia", "cyprus", "malta",
]
_BLOCKED_RE = re.compile(r"\b(" + "|".join(re.escape(r) for r in BLOCKED_REGIONS) + r")\b")
_REMOTE_RE = re.compile(r"\b(remote|work from home|wfh|anywhere)\b")
_REGION_WORDS = r"(?:us|usa|united states|uk|united kingdom|canada|europe|eu|european union)"
_DESC_RESTRICT = re.compile(
    rf"\b(?:authorized|eligible|permitted|legally entitled) to work in (?:the )?{_REGION_WORDS}\b"
    rf"|\bmust (?:be )?(?:located|based|reside|residing|living) in (?:the )?{_REGION_WORDS}\b"
    rf"|\b(?:us|united states) (?:citizens?|residents?|work authorization)\b"
    rf"|\b(?:us|united states)[- ]based (?:only|candidates)\b"
    rf"|\b(?:us|usa) only\b"
)
_YEARS = re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*\d{1,2}\s*)?(?:years?|yrs?)\b", re.I)
_BAD_SENIORITY = ("senior", "staff", "principal", "lead", "director", "executive", "manager")


def required_years(text: str) -> int | None:
    """First 'N years ... experience' requirement in the text, if any."""
    for m in _YEARS.finditer(text or ""):
        window = text[max(0, m.start() - 60): m.end() + 80].lower()
        if "experience" in window:
            return int(m.group(1))
    return None


def _contains_phrase(haystack: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9+#]){re.escape(phrase)}(?![a-z0-9+#])", haystack) is not None


def title_check(job: Job, profile: dict) -> FilterResult:
    title = norm_title(job.title)
    for word in profile.get("exclude_title_words", []):
        if _contains_phrase(title, norm_title(word)):
            return FilterResult(False, f"excluded title word: {word}")
    targets = [norm_title(t) for t in profile.get("target_titles", [])]
    if targets and not any(_contains_phrase(title, t) for t in targets):
        return FilterResult(False, "title not in target roles")
    return FilterResult(True)


_NON_LATIN = re.compile(r"[\u0400-\u04FF\u0590-\u06FF\u0900-\u0DFF\u0E00-\u0E7F\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF]")
_LETTER = re.compile(r"[^\W\d_]")


def mostly_non_latin(text: str, limit: float = 0.25) -> bool:
    """True if a big share of the letters are Cyrillic, Japanese, Chinese, Korean, Arabic, Thai..."""
    sample = (text or "")[:1500]
    letters = _LETTER.findall(sample)
    return len(letters) >= 20 and len(_NON_LATIN.findall(sample)) / len(letters) > limit


def is_remote(job: Job) -> bool:
    if job.remote is True:
        return True
    return bool(_REMOTE_RE.search(fold(f"{job.location} {job.title}")))


_OPEN_REGION = re.compile(
    r"\b(worldwide|world wide|anywhere in the world|work from anywhere|any time ?zone|any country|apac|"
    r"asia|southeast asia|philippines|filipino|global remote|globally distributed)\b")
_LOC_FILLER = re.compile(r"\b(remote|hybrid|work from home|wfh|anywhere|fully|100|onsite|on site)\b|[^\w]+")


def _named_place(location: str) -> str:
    """What is left of a location once 'Remote' and punctuation are removed ('' = no place named)."""
    return " ".join(_LOC_FILLER.sub(" ", fold(location)).split())


def location_check(job: Job, profile: dict) -> FilterResult:
    loc_cfg = profile.get("locations", {})
    ok_words = [fold(w) for w in loc_cfg.get("remote_ok_words", [])]
    areas = [fold(a) for a in loc_cfg.get("onsite_hybrid_areas", [])]

    if is_remote(job) and loc_cfg.get("remote", True):
        text = fold(f"{job.location} {job.title} {job.extra.get('country', '')}").replace("u.s.", "us")
        country = str(job.extra.get("country", "")).strip().lower()
        if (country and country not in ("ph", "phl", "philippines", "global", "worldwide", "remote", "none")
                and not any(w in text for w in ok_words) and "philippines" not in fold(job.description)[:3000]):
            return FilterResult(False, f"remote role in another country ({job.extra.get('country')})")
        if _BLOCKED_RE.search(text) and not any(w in text for w in ok_words):
            return FilterResult(False, "remote role restricted to other regions")
        desc = fold(job.description).replace("u.s.", "us")
        if _DESC_RESTRICT.search(desc) and "philippines" not in desc:
            return FilterResult(False, "posting requires work authorization outside the Philippines")
        # "Remote" attached to a named city or country (Almaty, Katowice...) usually means hiring there only.
        # Keep it only if the listing says it is open to the Philippines, Asia or the whole world.
        place = _named_place(job.location)
        if (place and loc_cfg.get("remote_requires_open_region", True)
                and not any(w in text for w in ok_words)
                and not any(area in text for area in areas)
                and not _OPEN_REGION.search(fold(str(job.extra.get("region", ""))))
                and not _OPEN_REGION.search(desc[:3000])):
            return FilterResult(False, f"remote role tied to {job.location.strip()[:40]}")
        return FilterResult(True)

    loc = fold(job.location)
    if not loc.strip():
        return FilterResult(True)  # unknown location: let scoring/LLM judge
    if any(area in loc for area in areas):
        return FilterResult(True)
    return FilterResult(False, "location outside target areas")


def language_check(job: Job, profile: dict | None = None) -> FilterResult:
    if mostly_non_latin(f"{job.title}\n{job.description}") or mostly_non_latin(job.location, 0.5):
        return FilterResult(False, "posting is not in English")
    return FilterResult(True)


def evaluate(job: Job, profile: dict) -> FilterResult:
    for check in (language_check, title_check):
        result = check(job, profile)
        if not result.passed:
            return result

    sen = fold(str(job.extra.get("seniority", "")))
    if any(bad in sen for bad in _BAD_SENIORITY):
        return FilterResult(False, f"seniority: {job.extra.get('seniority')}")

    years = required_years(job.description)
    max_years = int(profile.get("max_years_required", 2))
    if years is not None and years > max_years:
        return FilterResult(False, f"requires {years}+ years (max {max_years})")

    return location_check(job, profile)
