"""Tailored one-page resume from master_resume.md + resume_template.tex, following the rules in
the master file. The rules are mechanical (tag match, keyword overlap, newest, bullet budget,
"only [x] bullets, only evidenced skills, only ledger numbers"), so code applies them exactly and
every bullet is copied word for word. No language model is involved, which is what keeps the
output from inventing anything.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .guard import sanitize
from .resume_master import (Bullet, Entry, Master, Template, parse_master, parse_template,
                            split_top_level)

log = logging.getLogger("jobpulse.resume")

BANNED_WORDS = ("optimized", "architected", "scalable", "seamlessly", "proficient")
MAX_BULLETS = 13
MAX_BULLETS_WITH_CERTS = 11


class ResumeError(Exception):
    """The resume could not be built safely."""


# ---- text helpers -----------------------------------------------------------------------

_ASCII_MAP = {"\u2013": "-", "\u2014": "--", "\u2018": "'", "\u2019": "'", "\u201c": '"',
              "\u201d": '"', "\u00a0": " ", "\u2026": "...", "\u2022": "-", "\u00b7": "-"}
_TEX_ESC = {"&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
            "~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "\\": r"\textbackslash{}"}


def to_ascii(s: str) -> str:
    for k, v in _ASCII_MAP.items():
        s = s.replace(k, v)
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def tex_escape(s: str) -> str:
    return "".join(_TEX_ESC.get(c, c) for c in s)


def unescape_tex(s: str) -> str:
    s = re.sub(r"\\textbf\{([^{}]*)\}", r"\1", s)
    for ch, esc in _TEX_ESC.items():
        s = s.replace(esc, ch)
    return s


def fmt_dates(s: str) -> str:
    return to_ascii(s.replace("\u2013", "--").replace("\u2014", "--"))


def article(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


# ---- keyword vocabulary -----------------------------------------------------------------

ALIASES: dict[str, list[str]] = {
    "react": ["reactjs", "react.js"], "node.js": ["nodejs", "node js"], "next.js": ["nextjs"],
    "vue": ["vue.js", "vuejs"], "javascript": ["ecmascript"], "tailwind css": ["tailwind", "tailwindcss"],
    "postgresql": ["postgres"], "ci/cd": ["cicd", "ci cd"], "scikit-learn": ["sklearn", "scikit learn"],
    ".net": ["dotnet", "asp.net"], "html5": ["html"], "css3": ["css"], "power bi": ["powerbi"],
    "rest apis": ["rest api", "restful", "restful api", "restful apis", "restful services"],
    "software testing": ["unit testing", "automated testing", "test automation"],
}
_REV: dict[str, str] = {}
for _c, _forms in ALIASES.items():
    _REV[_c] = _c
    for _f in _forms:
        _REV[_f] = _c

COMMON_TECH = [t.strip() for t in """javascript, typescript, python, java, c#, c++, php, ruby, rust, kotlin, swift, sql, nosql,
html5, css3, react, angular, vue, svelte, next.js, nuxt, node.js, express, nestjs, django, flask, fastapi, spring,
laravel, .net, tailwind css, bootstrap, sass, redux, graphql, rest apis, postgresql, mysql, mongodb, redis, sqlite,
firebase, supabase, docker, kubernetes, aws, azure, gcp, ci/cd, jenkins, git, github, gitlab, linux, nginx, terraform,
ansible, jest, cypress, selenium, playwright, pytest, software testing, agile, scrum, jira, figma, wordpress, shopify,
woocommerce, power bi, tableau, excel, pandas, numpy, scikit-learn, tensorflow, pytorch, machine learning, llm,
openai, langchain, rag, etl, airflow, spark, kafka, rabbitmq, celery, websocket, mqtt, raspberry pi, arduino,
embedded, firmware, iot, rs-485, vercel, netlify, hostinger, oauth, jwt, rbac, microservices, ai, automation, nfc,
erp, dashboard, analytics""".replace("\n", " ").split(",") if t.strip()]
_STOP = {"go", "r", "c"}


def canon(term: str) -> str:
    t = " ".join(term.lower().split())
    return _REV.get(t, t)


def expand_skill(skill: str) -> list[str]:
    """'PostgreSQL (Supabase)' -> ['postgresql', 'supabase']."""
    base = re.sub(r"\s*\(.*?\)", "", skill).strip()
    return [canon(t) for t in [base, *re.findall(r"\((.*?)\)", skill)] if t.strip()]


class Vocab:
    def __init__(self, terms):
        forms: dict[str, set[str]] = {}
        for t in terms:
            t = " ".join(t.lower().split())
            if len(t) < 2 or t in _STOP:
                continue
            c = canon(t)
            forms.setdefault(c, set()).update({t, c, *ALIASES.get(c, [])})
        self.patterns = {
            c: re.compile(r"(?<![a-z0-9+#])(?:" + "|".join(re.escape(f) for f in sorted(fs, key=len, reverse=True))
                          + r")(?![a-z0-9+#])", re.I)
            for c, fs in forms.items()
        }

    def hits(self, text: str) -> Counter:
        """Count terms, letting the longest match win ("Tailwind CSS" is not also "CSS")."""
        found = []
        for c, p in self.patterns.items():
            for m in p.finditer(text or ""):
                found.append((m.end() - m.start(), m.start(), m.end(), c))
        found.sort(key=lambda t: (-t[0], t[1]))
        taken: list[tuple[int, int]] = []
        out: Counter = Counter()
        for _n, a, b, c in found:
            if any(a < y and x < b for x, y in taken):
                continue
            taken.append((a, b))
            out[c] += 1
        return out

    def span(self, text: str, c: str):
        p = self.patterns.get(c)
        m = p.search(text) if p else None
        return m.span() if m else None


def make_vocab(master: Master) -> Vocab:
    terms = list(COMMON_TECH)
    for s in master.skills + master.unevidenced:
        terms.extend(expand_skill(s))
    for e in master.experience + master.projects:
        if e.built:
            terms.extend(e.keywords)
            for s in e.stack:
                terms.extend(expand_skill(s))
    return Vocab(terms)


# ---- role tags ---------------------------------------------------------------------------

TAG_KEYWORDS = {
    "web-dev": ["web developer", "website", "wordpress", "php", "html", "css", "cms", "shopify", "responsive", "hosting"],
    "frontend": ["frontend", "front-end", "react", "vue", "angular", "typescript", "tailwind", "next.js", "ui developer"],
    "backend": ["backend", "back-end", "api", "rest", "fastapi", "django", "flask", "node.js", "database", "microservices", "sql"],
    "fullstack": ["full stack", "full-stack", "fullstack", "software developer", "software engineer"],
    "data-analyst": ["data analyst", "analytics", "power bi", "tableau", "excel", "dashboard", "reporting", "pandas", "data analysis"],
    "associate-eng": ["associate engineer", "associate software engineer", "iot", "embedded", "firmware", "hardware",
                      "systems engineer", "application engineer", "erp", "raspberry pi", "sensor", "nfc"],
    "ai-automation": ["machine learning", "llm", "automation", "rag", "openai", "prompt", "nlp", "ai engineer",
                      "generative ai", "scikit-learn", "artificial intelligence"],
    "qa-test": ["qa", "quality assurance", "test automation", "selenium", "cypress", "tester", "test engineer"],
    "security": ["security", "soc analyst", "penetration", "siem", "cybersecurity", "infosec", "vulnerability"],
}
FINTECH = re.compile(r"\b(fintech|trading|algorithmic|forex|metatrader|mt5|quant|brokerage|crypto)\b", re.I)
HARDWARE = re.compile(r"\b(iot|embedded|firmware|hardware|erp|nfc|sensors?|raspberry pi)\b", re.I)


def _kw_pattern(kw: str) -> re.Pattern:
    return re.compile(r"(?<![a-z0-9])" + re.escape(kw).replace(r"\ ", r"[\s-]+") + r"(?![a-z0-9])", re.I)


def detect_tags(master: Master, title: str, description: str) -> tuple[list[str], list[str]]:
    """Return (tags to use, notes). The master marks some tags PARKED; those are never used."""
    scores: Counter = Counter()
    norm_title = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    for tag, titles in master.tag_titles.items():
        for t in titles:
            nt = re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
            if nt and nt in norm_title:
                scores[tag] += 6
    for tag, kws in TAG_KEYWORDS.items():
        for kw in kws:
            p = _kw_pattern(kw)
            if p.search(title):
                scores[tag] += 3
            scores[tag] += min(3, len(p.findall(description or "")))
    notes: list[str] = []
    ranked = [(t, s) for t, s in scores.most_common() if s > 0]
    best_overall = ranked[0][0] if ranked else None
    if best_overall in master.parked_tags:
        notes.append(f"The listing looks like a '{best_overall}' role. Your master marks that tag PARKED, "
                     "so it was not used; the next best tags were chosen.")
    ranked = [(t, s) for t, s in ranked if t not in master.parked_tags]
    if not ranked:
        return ["fullstack"], notes + ["No role tag matched the listing; defaulted to 'fullstack'."]
    tags = [ranked[0][0]]
    if len(ranked) > 1 and ranked[1][1] >= 4 and ranked[1][1] >= 0.6 * ranked[0][1]:
        tags.append(ranked[1][0])
    return tags, notes


# ---- selection ---------------------------------------------------------------------------

@dataclass
class Pick:
    entry: Entry
    bullets: list[Bullet]


@dataclass
class Plan:
    title: str
    company: str
    tags: list[str]
    tag_notes: list[str]
    jd: Counter
    projects: list[Pick]
    experience: list[Pick]
    experience_first: bool
    certs: list
    budget: int
    min_total: int
    cut: list[str] = field(default_factory=list)
    covered: list[str] = field(default_factory=list)
    gaps: list[tuple[str, str]] = field(default_factory=list)
    confirm: list[str] = field(default_factory=list)

    @property
    def total_bullets(self) -> int:
        return sum(len(p.bullets) for p in self.projects + self.experience)


def _bullet_score(vocab: Vocab, jd: Counter, text: str) -> float:
    return sum(1 + 0.25 * min(jd[c], 3) for c in vocab.hits(text) if c in jd)


def _entry_text(e: Entry) -> str:
    return " ".join([e.name, e.descriptor, *e.stack, *e.keywords, *[b.text for b in e.usable_bullets]])


def select(master: Master, vocab: Vocab, title: str, description: str, *, budget: int | None,
           max_projects: int) -> Plan:
    jd = Counter(vocab.hits(description))
    for _ in range(3):  # a term in the job title counts triple
        jd.update(vocab.hits(title))
    tags, tag_notes = detect_tags(master, title, description)
    tagset = set(tags)

    certs = [c for c in master.certs if c.tag in tagset]
    if budget is None:
        budget = MAX_BULLETS_WITH_CERTS if certs else MAX_BULLETS

    cut: list[str] = []

    # projects: rank by tag match, then keyword overlap, then newest (master rule 6)
    def key(e: Entry):
        overlap = len(set(vocab.hits(_entry_text(e))) & set(jd))
        return (-len(set(e.tags) & tagset), -overlap, -e.newest_year)

    pool = [e for e in master.projects if e.built and not e.optional and len(e.usable_bullets) >= 2]
    optional = [e for e in master.projects if e.built and e.optional and len(e.usable_bullets) >= 2]
    n_match = sum(1 for e in pool if set(e.tags) & tagset)
    fintech = bool(FINTECH.search(f"{title} {description}"))
    use_optional = n_match < max_projects or fintech
    candidates = sorted(pool + (optional if use_optional else []), key=key)
    if fintech:  # a trading/fintech listing puts the optional project first
        candidates.sort(key=lambda e: (not e.optional, *key(e)))
    chosen_entries = candidates[:max_projects]
    for e in candidates[max_projects:]:
        cut.append(f"{e.id} {e.name}: ranked below the {len(chosen_entries)} chosen projects "
                   f"(tag match {len(set(e.tags) & tagset)}, newest {e.newest_year or 'n/a'}).")
    for e in optional:
        if e not in candidates:
            cut.append(f"{e.id} {e.name}: OPTIONAL, and {n_match} other projects already match this role.")

    exp_entries = sorted([e for e in master.experience if e.built and e.usable_bullets], key=lambda e: -e.newest_year)

    def tagbonus(e: Entry) -> float:
        return 0.5 * len(set(e.tags) & tagset)

    units = [(e, 4, 1 if len(e.usable_bullets) < 2 else 2) for e in exp_entries] + \
            [(e, 3, 2) for e in chosen_entries]                      # (entry, max bullets, min bullets)
    scored: dict[str, list[tuple[float, int, Bullet]]] = {}
    for e, _mx, _mn in units:
        scored[e.id] = sorted(
            [(_bullet_score(vocab, jd, b.text) + tagbonus(e) - 0.001 * i, i, b) for i, b in enumerate(e.usable_bullets)],
            key=lambda t: -t[0])
    chosen: dict[str, list[tuple[float, int, Bullet]]] = {}
    extras: list[tuple[float, str, int, Bullet, int]] = []
    min_total = 0
    for e, mx, mn in units:
        mn = min(mn, len(scored[e.id]))
        chosen[e.id] = scored[e.id][:mn]
        min_total += mn
        for s, i, b in scored[e.id][mn:mx]:
            extras.append((s, e.id, i, b, mx))
    effective = max(budget, min_total)
    total = min_total
    for s, eid, i, b, mx in sorted(extras, key=lambda t: -t[0]):
        if total >= effective:
            break
        if len(chosen[eid]) < mx:
            chosen[eid].append((s, i, b))
            total += 1

    def to_pick(e: Entry) -> Pick:
        keep = sorted(chosen[e.id], key=lambda t: t[1])  # master order reads best
        kept_ids = {b.id for _, _, b in keep}
        for b in e.usable_bullets:
            if b.id not in kept_ids:
                cut.append(f"{e.id} {b.id}: over the {effective}-bullet limit, lower match to the listing.")
        return Pick(e, [b for _, _, b in keep])

    exp_picks = [to_pick(e) for e in exp_entries]
    prj_picks = [to_pick(e) for e in chosen_entries]

    exp_first = False
    if "associate-eng" in tagset and HARDWARE.search(f"{title} {description}"):
        def avg(picks: list[Pick]) -> float:
            bs = [b for p in picks for b in p.bullets]
            return sum(_bullet_score(vocab, jd, b.text) for b in bs) / max(1, len(bs))
        exp_first = avg(exp_picks) >= avg(prj_picks)

    # keyword coverage and gaps
    evidence = {c for s in master.skills for c in expand_skill(s)}
    on_page = Counter()
    for p in exp_picks + prj_picks:
        on_page.update(vocab.hits(" ".join([*p.entry.stack, *p.entry.keywords, *[b.text for b in p.bullets]])))
    unevid = {c for s in master.unevidenced for c in expand_skill(s)}
    in_master = Counter()
    for e in master.experience + master.projects:
        if e.built:
            in_master.update(vocab.hits(_entry_text(e)))
    covered, gaps = [], []
    for c, _n in jd.most_common():
        if c in evidence or c in on_page:
            covered.append(c)
        elif c in unevid:
            gaps.append((c, "listed in your master but has no evidence yet, so it was left off (rule 3)"))
        elif c in in_master:
            gaps.append((c, "in your master, but the entry holding it was not used on this resume"))
        else:
            gaps.append((c, "not in your master"))

    confirm: list[str] = []
    for p in exp_picks + prj_picks:
        for note in p.entry.confirm:
            confirm.append(f"{p.entry.id}: {note}")
        if p.entry in chosen_entries and not p.entry.link:
            confirm.append(f"{p.entry.id} has no link in the master, so its name is plain text.")
        if p.entry in chosen_entries and not p.entry.newest_year:
            confirm.append(f"{p.entry.id} has no date in the master, so its year is left blank.")
        for b in p.bullets:
            bad = [w for w in BANNED_WORDS if re.search(rf"\b{w}\b", b.text, re.I)]
            if bad:
                confirm.append(f"{p.entry.id} {b.id} contains '{bad[0]}', which your Rule E lists as an inflated word. "
                               "It is printed word for word because the rules say to copy bullets exactly; "
                               "reword it in the master if you want it gone.")
    return Plan(title, "", tags, tag_notes, jd, prj_picks, exp_picks, exp_first, certs, effective, min_total,
                cut, covered, gaps, confirm)


# ---- rendering --------------------------------------------------------------------------

_CATEGORIES = {
    "Languages": ["javascript", "typescript", "python", "c#", "php", "sql", "html5", "css3"],
    "Frontend": ["react", "vite", "next.js", "tailwind css", "bootstrap"],
    "Backend & Databases": ["fastapi", "rest apis", "postgresql", "mysql", "sqlalchemy", "rbac", "row-level security"],
    "Data & ML": ["pandas", "regex", "data preprocessing", "scikit-learn", "random forest", "streamlit"],
    "Tools & Hardware": ["git", "github", "playwright", "vercel", "figma", "hostinger", "raspberry pi", "rs-485 sensor"],
}
_CAT_OF = {canon(t): cat for cat, ts in _CATEGORIES.items() for t in ts}
_DEFAULT_CAT = "Tools & Hardware"


def render_skills(master: Master, jd: Counter) -> tuple[str, list[str]]:
    cats: dict[str, list[tuple[float, int, str]]] = {c: [] for c in _CATEGORIES}
    for i, skill in enumerate(master.skills):
        terms = expand_skill(skill)
        base = terms[0] if terms else canon(skill)
        weight = max((jd.get(t, 0) for t in terms), default=0)
        cats[_CAT_OF.get(base, _DEFAULT_CAT)].append((-weight, i, skill))
    order = sorted(cats, key=lambda c: (-sum(1 for w, _i, _s in cats[c] if w < 0), list(_CATEGORIES).index(c)))
    lines, used = [], []
    for cat in order:
        items = [to_ascii(s) for _w, _i, s in sorted(cats[cat])]
        if items:
            used.extend(items)
            lines.append(r"\textbf{" + tex_escape(cat) + ":} " + ", ".join(tex_escape(s) for s in items))
    return " \\\\\n    ".join(lines), used


def _overlap(span, spans) -> bool:
    return any(span[0] < b and a < span[1] for a, b in spans)


def render_bullet(text: str, vocab: Vocab, jd: Counter, bold_ok: set[str], ledger: set[str]) -> str:
    text = to_ascii(text)
    spans: list[tuple[int, int]] = []
    for m in re.finditer(r"\d[\d,]*\+?", text):  # a ledger number first
        if m.group(0).rstrip("+").replace(",", "") in ledger:
            spans.append(m.span())
            break
    for c in sorted((c for c in jd if c in bold_ok), key=lambda c: -jd[c]):
        if len(spans) >= 2:
            break
        sp = vocab.span(text, c)
        if sp and not _overlap(sp, spans):
            spans.append(sp)
    if not spans:  # nothing matched the listing: bold the first core technology in the bullet
        found = [(sp[0], sp) for c in bold_ok if (sp := vocab.span(text, c))]
        if found:
            spans.append(min(found)[1])
    spans.sort()
    out, pos = [], 0
    for a, b in spans:
        out.append(tex_escape(text[pos:a]))
        out.append(r"\textbf{" + tex_escape(text[a:b]) + "}")
        pos = b
    out.append(tex_escape(text[pos:]))
    return "".join(out)


def _stack_line(e: Entry, vocab: Vocab, jd: Counter) -> str:
    matched = [s for s in e.stack if set(vocab.hits(s)) & set(jd)]
    rest = [s for s in e.stack if s not in matched]
    shown = matched[:5] if len(matched) >= 3 else (matched + rest)[:4]
    return ", ".join(tex_escape(to_ascii(s)) for s in shown)


def _items(bullets: list[str]) -> str:
    return "\n".join(f"      \\resumeItem{{{b}}}" for b in bullets)


def make_summary(master: Master, plan: Plan, vocab: Vocab, jd: Counter) -> str:
    title = re.sub(r"\s*[\(\[].*?[\)\]]", "", to_ascii(plan.title)).strip(" -,/")
    deg = f"(BS, {master.grad_year})" if master.grad_year else "(BS)"
    first = f"Computer Engineering graduate {deg}"
    first += f" seeking {article(title)} {title} role." if title else " seeking an entry-level software role."
    roles = []
    for p in plan.experience:
        role = re.sub(r"\s*\bIntern\b", "", p.entry.name).strip()
        roles.append(f"{article(role)} {role} at {p.entry.company}")
    second = ""
    if roles:
        second = "Interned as " + (roles[0] if len(roles) == 1 else ", ".join(roles[:-1]) + " and " + roles[-1])
    evidenced = {c for s in master.skills for c in expand_skill(s)}
    skills = []
    for c, _n in jd.most_common():
        if c in evidenced:
            for s in master.skills:
                if c in expand_skill(s) and s not in skills:
                    skills.append(s)
                    break
    if len(skills) < 3:
        for p in plan.projects:
            for s in p.entry.stack:
                if any(c in evidenced for c in expand_skill(s)) and s not in skills:
                    skills.append(s)
    skills = skills[:6]
    third = ""
    if skills:
        third = "Projects built with " + (skills[0] if len(skills) == 1 else ", ".join(skills[:-1]) + " and " + skills[-1])
    return " ".join(x.rstrip(".") + "." for x in (first, second, third) if x)


def _replace_list(block: str, new_inner: str) -> str:
    pat = re.compile(r"\\resumeSubHeadingListStart.*?\\resumeSubHeadingListEnd", re.S)
    if not pat.search(block):
        raise ResumeError("template block has no \\resumeSubHeadingListStart ... End pair")
    return pat.sub(lambda _m: "\\resumeSubHeadingListStart\n\n" + new_inner + "\\resumeSubHeadingListEnd", block, count=1)


def render(master: Master, tpl: Template, plan: Plan, vocab: Vocab) -> tuple[str, str, list[str]]:
    jd = plan.jd
    evidence = {c for s in master.skills for c in expand_skill(s)}
    bold_ok = evidence | {canon(t) for t in COMMON_TECH if t not in {"api", "ai", "automation", "dashboard", "analytics"}}
    bold_ok &= set(vocab.patterns)

    summary = make_summary(master, plan, vocab, jd)
    summary_tex = tex_escape(summary)
    skills_inner, skills_used = render_skills(master, jd)

    # Experience
    exp_parts = []
    for p in plan.experience:
        e = p.entry
        bl = [render_bullet(b.text, vocab, jd, bold_ok, master.ledger) for b in p.bullets]
        exp_parts.append(
            f"  \\resumeSubheading\n    {{{tex_escape(to_ascii(e.name))}}}{{{tex_escape(fmt_dates(e.dates))}}}\n"
            f"    {{{tex_escape(to_ascii(e.company))}}}{{{tex_escape(to_ascii(e.location))}}}\n"
            f"    \\resumeItemListStart\n{_items(bl)}\n    \\resumeItemListEnd\n")
    # Projects
    prj_parts = []
    for p in plan.projects:
        e = p.entry
        name = tex_escape(to_ascii(e.name))
        head = (f"\\href{{{e.link.replace('%', r'\%').replace('#', r'\#')}}}{{{name}}}" if e.link else name)
        if e.descriptor:
            head += " -- " + tex_escape(to_ascii(e.descriptor))
        bl = [render_bullet(b.text, vocab, jd, bold_ok, master.ledger) for b in p.bullets]
        prj_parts.append(
            f"  \\resumeProjectHeading\n    {{{head}}}{{{tex_escape(fmt_dates(e.dates))}}}\n"
            f"    {{{_stack_line(e, vocab, jd)}}}\n    \\resumeItemListStart\n{_items(bl)}\n    \\resumeItemListEnd\n")

    sblock = tpl.blocks.get("PROFESSIONAL SUMMARY", "%----------PROFESSIONAL SUMMARY----------\n\\section{Professional Summary}\n\\small{\nX\n}\n\\vspace{-3pt}\n")
    sblock = re.sub(r"(\\small\{\n).*?(\n\}\n)", lambda m: m.group(1) + summary_tex + m.group(2), sblock, count=1, flags=re.S)
    kblock = tpl.blocks.get("TECHNICAL SKILLS", "")
    if not kblock:
        raise ResumeError("template has no TECHNICAL SKILLS block")
    kblock = re.sub(r"(\\small\{\\item\{\n).*?(\n\s*\}\})", lambda m: m.group(1) + "    " + skills_inner + m.group(2),
                    kblock, count=1, flags=re.S)
    pblock = _replace_list(tpl.blocks["PROJECTS"], "\n".join(prj_parts) + "\n")
    eblock = _replace_list(tpl.blocks["EXPERIENCE"], "\n".join(exp_parts) + "\n")

    parts = [tpl.preamble.rstrip("\n"), "", tpl.blocks["HEADING"].rstrip("\n"), "", sblock.rstrip("\n"), "",
             kblock.rstrip("\n"), ""]
    parts += [eblock.rstrip("\n"), "", pblock.rstrip("\n")] if plan.experience_first else \
             [pblock.rstrip("\n"), "", eblock.rstrip("\n")]
    parts += ["", tpl.blocks["EDUCATION"].rstrip("\n"), ""]
    if plan.certs:
        cert_lines = "".join(f"  \\resumeCert{{{tex_escape(to_ascii(c.title))}}}{{{tex_escape(to_ascii(c.issuer))}}}"
                             f"{{{tex_escape(to_ascii(c.year))}}}\n" for c in plan.certs[:3])
        parts += [_replace_list(tpl.blocks.get("CERTIFICATIONS", "%----------CERTIFICATIONS----------\n\\section{Certifications}\n\\resumeSubHeadingListStart\n\\resumeSubHeadingListEnd\n"),
                                cert_lines).rstrip("\n"), ""]
    parts += [tpl.blocks["END"].rstrip("\n"), ""]
    tex = "\n".join(parts)
    return tex, summary, skills_used


# ---- validation -------------------------------------------------------------------------

def validate(tex: str, master: Master, tpl: Template, plan: Plan, summary: str, skills_used: list[str]) -> list[str]:
    problems: list[str] = []
    if re.search(r"^\s*%%>", tex, re.M):
        problems.append("template instruction lines (%%>) are still present")
    if "[FILL" in tex:
        problems.append("a [FILL] placeholder reached the resume")
    if any(ord(c) > 127 for c in tex):
        problems.append("non-ASCII characters in the output")
    if not tex.startswith(tpl.preamble.rstrip("\n")):
        problems.append("the locked preamble was changed")
    if tpl.blocks["HEADING"].strip() not in tex or tpl.blocks["EDUCATION"].strip() not in tex:
        problems.append("a fixed block (heading or education) was changed")
    if plan.total_bullets > plan.budget:
        problems.append(f"{plan.total_bullets} bullets exceeds the budget of {plan.budget}")
    for p in plan.experience + plan.projects:
        if not p.entry.built:
            problems.append(f"{p.entry.id} is not a finished entry")
        for b in p.bullets:
            if not b.usable:
                problems.append(f"{p.entry.id} {b.id} is not marked [x]")
            rendered = [unescape_tex(m) for m in re.findall(r"\\resumeItem\{(.*)\}$", tex, re.M)]
            if to_ascii(b.text) not in rendered:
                problems.append(f"{p.entry.id} {b.id} is not copied word for word")
    evidence_names = set(master.skills)
    for s in skills_used:
        if s not in {to_ascii(x) for x in evidence_names}:
            problems.append(f"skill '{s}' is not in 'Used in finished work'")
    for term in master.unevidenced:
        if re.search(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", ", ".join(skills_used) + " " + summary, re.I):
            problems.append(f"'{term}' has no evidence in the master but appears in the skills or summary")
    for w in BANNED_WORDS:
        if re.search(rf"\b{w}\b", summary + " " + ", ".join(skills_used), re.I):
            problems.append(f"banned word '{w}' in generated text")
    allowed = set(master.ledger) | {master.grad_year}
    for n in re.findall(r"(?<![A-Za-z0-9\-])\d+(?:,\d{3})*", summary):  # standalone numbers, not CSS3 / RS-485
        if n.replace(",", "") not in allowed:
            problems.append(f"number '{n}' in the summary is not in the Metrics Ledger")
    return problems


def lint_master(master: Master) -> list[str]:
    out = []
    for e in master.experience + master.projects:
        for b in e.usable_bullets:
            for w in BANNED_WORDS:
                if re.search(rf"\b{w}\b", b.text, re.I):
                    out.append(f"{e.id} {b.id}: contains '{w}' (your Rule E lists it as an inflated word)")
        if not e.built and e.usable_bullets:
            out.append(f"{e.id}: has [x] bullets but its status is not DONE")
    for e in master.projects:
        if e.built and not e.link:
            out.append(f"{e.id} {e.name}: no link, so its name prints as plain text")
    if not master.certs:
        out.append("No complete certifications (Fortinet entries still have [FILL] placeholders).")
    return out


# ---- notes ------------------------------------------------------------------------------

def make_notes(plan: Plan, built_pages: int | None, compiled_with: str, problems: list[str]) -> str:
    L = [f"# Match Notes: {plan.title}" + (f" @ {plan.company}" if plan.company else ""), "",
         f"Generated {date.today().isoformat()}. {plan.total_bullets} bullets (limit {plan.budget}).", ""]
    L += ["## Role tags matched", ", ".join(plan.tags), *[f"- {n}" for n in plan.tag_notes], ""]
    L += ["## Used", "Projects: " + (", ".join(f"{p.entry.id} {p.entry.name}" for p in plan.projects) or "none"),
          "Experience: " + ", ".join(p.entry.id for p in plan.experience),
          "Order: " + ("Experience before Projects (hardware-oriented listing)." if plan.experience_first
                       else "Projects before Experience."), ""]
    L += ["## Listing keywords covered", ", ".join(plan.covered) or "none detected", ""]
    L += ["## Listing keywords NOT covered (gaps)"]
    L += [f"- {c}: {why}" for c, why in plan.gaps[:25]] or ["- none"]
    L += ["", "## Cut and why"] + ([f"- {c}" for c in plan.cut] or ["- nothing was cut"])
    L += ["- Bullets marked [ ] and PLANNED/IN-PROGRESS entries are never used."]
    L += ["", "## Please confirm"] + ([f"- {c}" for c in plan.confirm] or ["- nothing"])
    L += ["", "## Checks"]
    L += [f"- FAILED: {p}" for p in problems] or ["- all rule checks passed (word-for-word bullets, [x] only, evidenced skills, ledger numbers, budget)"]
    if built_pages is None:
        L += ["- Page count NOT verified (no LaTeX compiler ran). Paste the .tex into Overleaf, or install MiKTeX, and check it is one page."]
    else:
        L += [f"- Compiled with {compiled_with}: {built_pages} page(s)" + ("" if built_pages == 1 else "  <-- over one page")]
    return "\n".join(L) + "\n"


# ---- compile ----------------------------------------------------------------------------

@dataclass
class CompileResult:
    pdf: Path | None
    pages: int | None
    error: str = ""
    compiler: str = ""


def _is_miktex(exe: str) -> bool:
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=20, errors="replace")
        return "miktex" in (out.stdout + out.stderr).lower()
    except (OSError, subprocess.SubprocessError):
        return False


def compile_tex(tex_path: Path, timeout: int = 150) -> CompileResult:
    exe = shutil.which("pdflatex")
    if not exe:
        return CompileResult(None, None, "pdflatex not found", "")
    cmd = [exe, "-interaction=nonstopmode", "-halt-on-error", f"-output-directory={tex_path.parent}"]
    if _is_miktex(exe):
        cmd.append("--enable-installer")  # let MiKTeX fetch a missing package instead of waiting for a prompt
    cmd.append(tex_path.name)
    try:
        proc = subprocess.run(cmd, cwd=tex_path.parent, capture_output=True, text=True, timeout=timeout, errors="replace")
    except subprocess.TimeoutExpired:
        return CompileResult(None, None, "pdflatex timed out (a missing package may be waiting to install)", "pdflatex")
    finally:
        for ext in (".aux", ".log", ".out"):
            tex_path.with_suffix(ext).unlink(missing_ok=True)
    pdf = tex_path.with_suffix(".pdf")
    # pdflatex wraps its console lines, so rejoin them before looking for "(N pages"
    m = re.search(r"Output written on .*?\((\d+) pages?", proc.stdout.replace("\n", ""))
    if proc.returncode != 0 or not pdf.exists():
        bang = next((l for l in proc.stdout.splitlines() if l.startswith("!")), "pdflatex failed")
        return CompileResult(None, None, bang[:200], "pdflatex")
    return CompileResult(pdf, int(m.group(1)) if m else None, "", "pdflatex")


# ---- public API -------------------------------------------------------------------------

@dataclass
class Result:
    tex: str
    notes: str
    plan: Plan
    pages: int | None
    pdf: Path | None
    tex_path: Path | None
    notes_path: Path | None
    problems: list[str]
    compile_error: str = ""


def slug(s: str, n: int = 36) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", to_ascii(s)).strip("-")[:n] or "job"


def build(master: Master, tpl: Template, title: str, description: str, *, company: str = "",
          budget: int | None = None, max_projects: int = 3):
    vocab = make_vocab(master)
    clean_desc, _flags = sanitize(description or "", max_chars=20000)
    plan = select(master, vocab, title, clean_desc, budget=budget, max_projects=max_projects)
    plan.company = to_ascii(company)
    tex, summary, skills_used = render(master, tpl, plan, vocab)
    problems = validate(tex, master, tpl, plan, summary, skills_used)
    return tex, plan, problems


def generate(master_text: str, template_text: str, *, title: str, company: str = "", description: str = "",
             out_dir: Path | None = None, compile_pdf: bool = True, max_projects: int = 3) -> Result:
    master, tpl = parse_master(master_text), parse_template(template_text)
    base = f"Resume_{slug(company) + '_' if company else ''}{slug(title)}"
    budget: int | None = None
    pages, comp = None, CompileResult(None, None)
    tex_path: Path | None = out_dir / f"{base}.tex" if out_dir else None
    while True:
        tex, plan, problems = build(master, tpl, title, description, company=company, budget=budget,
                                    max_projects=max_projects)
        if problems:
            raise ResumeError("the resume failed its own rule checks: " + "; ".join(problems))
        if not compile_pdf or tex_path is None:
            break
        out_dir.mkdir(parents=True, exist_ok=True)
        tex_path.write_text(tex, encoding="utf-8")
        comp = compile_tex(tex_path)
        pages = comp.pages
        if comp.error or pages is None or pages <= 1 or plan.total_bullets <= plan.min_total:
            break
        budget = plan.total_bullets - 1  # over one page: drop the lowest-ranked bullet and retry
    notes = make_notes(plan, pages, comp.compiler, problems)
    if comp.error:
        notes += f"- Compile problem: {comp.error}\n"
    notes_path = None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        tex_path.write_text(tex, encoding="utf-8")
        notes_path = out_dir / f"{base}_notes.md"
        notes_path.write_text(notes, encoding="utf-8")
    return Result(tex, notes, plan, pages, comp.pdf, tex_path, notes_path, problems, comp.error)


def generate_from_config(cfg: dict, title: str, company: str, description: str, *,
                         compile_pdf: bool | None = None) -> Result:
    """Read the master and template named in config.yaml and build a resume into data/resumes."""
    from .config import ROOT

    rc = cfg["resume"]

    def path(key: str) -> Path:
        p = Path(rc[key])
        return p if p.is_absolute() else ROOT / p

    for key in ("master_path", "template_path"):
        if not path(key).exists():
            raise ResumeError(f"{path(key)} not found. Check resume.{key} in config.yaml.")
    return generate(
        path("master_path").read_text(encoding="utf-8"), path("template_path").read_text(encoding="utf-8"),
        title=title, company=company, description=description, out_dir=path("output_dir"),
        compile_pdf=rc.get("compile", True) if compile_pdf is None else compile_pdf,
        max_projects=int(rc.get("max_projects", 3)))
