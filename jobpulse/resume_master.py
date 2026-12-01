"""Parsers for the user's own master_resume.md and resume_template.tex formats.

The master file is the source of truth: only bullets marked [x] are usable, skills must be in
"Used in finished work", and numbers must be in the Metrics Ledger. This module only reads it;
resume.py applies the rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CODE = re.compile(r"`([^`]+)`")
FIELD = re.compile(r"\*\*([^*]+?):\*\*")
BULLET = re.compile(r"^\s+- \[( |x|X)\]\s+([A-Za-z][A-Za-z0-9]*):\s*(.*\S)\s*$")


class MasterError(ValueError):
    """The master or template file isn't in the expected shape."""


@dataclass
class Bullet:
    id: str
    text: str
    usable: bool  # marked [x] and not a [FILL ...] placeholder


@dataclass
class Entry:
    id: str
    name: str                       # project name, or job title for experience
    company: str = ""
    descriptor: str = ""
    status: str = ""
    dates: str = ""
    location: str = ""
    tags: list[str] = field(default_factory=list)
    stack: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    link: str = ""
    optional: bool = False
    confirm: list[str] = field(default_factory=list)
    bullets: list[Bullet] = field(default_factory=list)

    @property
    def built(self) -> bool:
        return re.search(r"\bDONE\b", self.status.upper()) is not None

    @property
    def usable_bullets(self) -> list[Bullet]:
        return [b for b in self.bullets if b.usable]

    @property
    def newest_year(self) -> int:
        years = [int(y) for y in re.findall(r"20\d\d", self.dates)]
        return max(years) if years else 0


@dataclass
class Cert:
    id: str
    title: str
    issuer: str
    year: str
    tag: str


@dataclass
class Master:
    tag_titles: dict[str, list[str]]
    parked_tags: set[str]
    experience: list[Entry]
    projects: list[Entry]
    skills: list[str]               # "Used in finished work", display names
    unevidenced: list[str]          # "Listed ... NO evidence"
    certs: list[Cert]               # earned, fully filled in
    ledger: set[str]                # numbers allowed as facts, digits only ("5000")
    grad_year: str = ""


def split_top_level(s: str) -> list[str]:
    """Split on commas that are not inside parentheses."""
    parts, depth, cur = [], 0, []
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur).strip())
    return [p for p in parts if p]


def _sections(text: str) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    cur: int | None = None
    for line in text.splitlines():
        m = re.match(r"^# (\d+)\.\s", line)
        if m:
            cur = int(m.group(1))
            out[cur] = []
        elif cur is not None:
            out[cur].append(line)
    return out


def _table_rows(lines: list[str]) -> list[list[str]]:
    rows = []
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r"[-: ]*", c) for c in cells):
            continue
        rows.append(cells)
    return rows


def _parse_entries(lines: list[str], kind: str) -> list[Entry]:
    entries: list[Entry] = []
    cur: Entry | None = None
    in_bullets = False
    for line in lines:
        h = re.match(rf"^### ({kind}-\d+) · (.+)$", line)
        if h:
            title = h.group(2).strip()
            optional = "`OPTIONAL`" in title
            title = re.sub(r"\s*—\s*`[^`]+`\s*$", "", title)
            if kind == "EXP":
                role, _, company = title.partition(" — ")
                cur = Entry(h.group(1), role.strip(), company=company.strip())
            else:
                name, _, desc = title.partition(" — ")
                cur = Entry(h.group(1), name.strip(), descriptor=desc.strip())
            cur.optional = optional
            entries.append(cur)
            in_bullets = False
            continue
        if cur is None:
            continue
        if re.match(r"^- \*\*Bullets\*\*", line):
            in_bullets = True
            continue
        if in_bullets:
            b = BULLET.match(line)
            if b:
                text = b.group(3)
                cur.bullets.append(Bullet(b.group(2), text, b.group(1).lower() == "x" and "[FILL" not in text))
                continue
            if not line.startswith("- **"):
                continue
            in_bullets = False
        if not line.startswith("- **"):
            continue
        ms = list(FIELD.finditer(line))
        for i, m in enumerate(ms):
            key = m.group(1).strip().lower()
            end = ms[i + 1].start() if i + 1 < len(ms) else len(line)
            val = line[m.end():end].strip().rstrip("·").strip()
            if key == "status":
                cur.status = val
            elif key == "dates":
                cur.dates = val
            elif key == "location":
                cur.location = val
            elif key == "tags":
                cur.tags = CODE.findall(val)
            elif key == "stack":
                cur.stack = split_top_level(val)
            elif key == "keywords":
                cur.keywords = split_top_level(val)
            elif key == "links":
                cur.link = val if val.startswith("http") else ""
            elif key == "[confirm]":
                cur.confirm.append(val)
    return entries


def parse_master(text: str) -> Master:
    sec = _sections(text)
    for needed in (0, 5, 6, 8, 10):
        if needed not in sec:
            raise MasterError(f"master_resume.md has no section '# {needed}.'; is this the right file?")

    tag_titles: dict[str, list[str]] = {}
    parked: set[str] = set()
    for cells in _table_rows(sec[0]):
        tags = CODE.findall(cells[0]) if cells else []
        if len(cells) >= 2 and tags:
            raw = cells[1]
            if "PARKED" in raw.upper():
                parked.add(tags[0])
            raw = re.sub(r"—.*$", "", raw).replace("**", "")
            tag_titles[tags[0]] = split_top_level(raw)

    skills: list[str] = []
    unevidenced: list[str] = []
    mode = ""
    for line in sec[8]:
        if line.startswith("### "):
            mode = "ok" if "Used in finished work" in line else "no" if "NO evidence" in line else ""
            continue
        if mode and line.startswith("|"):
            for cells in _table_rows([line]):
                if cells and cells[0].lower() != "skill":
                    (skills if mode == "ok" else unevidenced).extend(split_top_level(cells[0]))

    certs: list[Cert] = []
    for line in sec.get(9, []):
        m = re.match(r"^- \*\*(CERT-\d+)\*\* · (.+)$", line)
        if not m:
            continue
        parts = [p.strip() for p in m.group(2).split(" · ")]
        if len(parts) < 4 or any("[FILL" in p for p in parts):
            continue  # unfinished entry: never print placeholders
        tag = (CODE.findall(parts[3]) or [""])[0]
        certs.append(Cert(m.group(1), parts[0], parts[1], parts[2], tag))

    ledger: set[str] = set()
    for cells in _table_rows(sec[10]):
        if cells and cells[0].lower() != "number":
            ledger.update(n.replace(",", "") for n in re.findall(r"\d[\d,]*", cells[0]))

    grad = ""
    for line in sec.get(4, []):
        m = re.search(r"Graduated:\s*\w+\s+(\d{4})", line)
        if m:
            grad = m.group(1)

    return Master(
        tag_titles=tag_titles, parked_tags=parked,
        experience=_parse_entries(sec[5], "EXP"), projects=_parse_entries(sec[6], "PRJ"),
        skills=skills, unevidenced=unevidenced, certs=certs, ledger=ledger, grad_year=grad,
    )


# ---- template ---------------------------------------------------------------------------

MARK = re.compile(r"^%-{6,}(.+?)-{6,}\s*$", re.M)


@dataclass
class Template:
    preamble: str               # everything before the first section marker, incl. \begin{document}
    blocks: dict[str, str]      # section key -> verbatim block text (marker line included)


def parse_template(text: str) -> Template:
    clean = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("%%>"))
    marks = list(MARK.finditer(clean))
    if not marks:
        raise MasterError("resume_template.tex has no '%----------SECTION----------' markers")
    preamble = clean[:marks[0].start()].strip("\n") + "\n"
    blocks: dict[str, str] = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(clean)
        key = re.sub(r"\s*\(.*$", "", m.group(1)).strip().upper()
        blocks[key] = clean[m.start():end].rstrip("\n") + "\n"
    for needed in ("HEADING", "EDUCATION", "END"):
        if needed not in blocks:
            raise MasterError(f"resume_template.tex is missing the {needed} block")
    if "\\begin{document}" not in preamble:
        raise MasterError("resume_template.tex preamble must end with \\begin{document}")
    for macro in ("resumeItem", "resumeSubheading", "resumeProjectHeading", "resumeCert",
                  "resumeSubHeadingListStart", "resumeItemListStart"):
        if macro not in preamble:
            raise MasterError(f"resume_template.tex does not define \\{macro}")
    return Template(preamble, blocks)
