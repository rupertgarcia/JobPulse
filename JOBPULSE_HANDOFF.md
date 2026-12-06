# Job Pulse: handoff notes

Paste this whole file into a new chatbot as context. It covers who the project is for, what was built, how it works, what went wrong and how it was fixed, and what is still open. Written 2026-12-06.

## 1. Who and why

- **User:** Rupert Garcia, Computer Engineering graduate (BS, PUP Biñan, graduated September 2026), Philippines. Looking for an entry-level software role.
- **Stack he knows:** React, TypeScript, JavaScript, Node.js (listed but no finished-work evidence yet), Tailwind CSS, Supabase/PostgreSQL, MySQL, PHP, C#, Python, FastAPI. Internships at CTP Red and Gruppo EMS, Inc.
- **Goal:** a free job finder that runs on his own laptop (no Claude plan, no paid API). It polls job sources about every 30 minutes, keeps only jobs he has a good chance at, scores fit, and alerts him early (Telegram, desktop notification, local dashboard) so he can be an early applicant.
- **Later addition:** build a tailored one-page LaTeX resume per job from his own `master_resume.md` and `resume_template.tex`, following the rules written inside those files.
- **Hardware and OS:** Windows laptop, 16 GB RAM, GTX 1650 Ti 4 GB. Project folder: `D:\PROJECTS\Current_Projects\JobPulse`.
- **Roles he wants:** full stack, frontend, backend, associate/software engineer, data analyst, AI/automation.
- **Locations:** Metro Manila, near Biñan (Laguna), remote Philippines.
- **Runs only while he is using the laptop,** so the scheduler must catch up after sleep or shutdown.

## 2. Project history (in order)

1. He shared the GitHub repo `ai-job-search-dev/ai-job-search` and asked how it works and whether a free local version is possible. It needs Claude; a local version using Ollama is possible.
2. Claude asked scoping questions. His answers: sources = company ATS feeds, remote boards, JobStreet/Indeed PH, LinkedIn; scoring = hybrid (keywords then local LLM); alerts = Telegram + dashboard + desktop; language = Python; uptime = only when laptop is in use.
3. **Stages 1 and 2** built: project skeleton, config, SQLite storage, sources, filters, keyword scoring, pipeline, tests.
4. **Stages 3 and 4** built: Ollama scoring, Telegram and desktop alerts, Windows Task Scheduler scripts, FastAPI dashboard.
5. He installed the scheduled task (success output pasted), confirmed "it's now running", and posted a dashboard screenshot.
6. He asked how it works (laptop sleep catch-up, how the resume gets made, how fit is determined, when Telegram fires, whether it can watch company career sites).
7. He attached `master_resume_v2.md` and `resume_template.tex`; Claude built the deterministic resume generator (no LLM writes resume text).
8. Rewrote the JobPulse project entry in his master resume. The old entry described a Pandas/PostgreSQL/Streamlit analytics project that does not exist.
9. He reported dashboard problems (filters, design, Run now, best-fit view). Fixed (see section 5).
10. He asked whether Indeed and JobStreet were being searched. JobStreet was failing; Indeed is off. He supplied the real JobStreet GraphQL request from his browser's Network tab and Claude rewrote the source around it.
11. He asked how companies.yaml works and where to edit search conditions (section 4).

## 3. How Job Pulse works

### Run it
`python -m jobpulse <command>` from the project folder with the venv active.

| Command | Purpose |
|---|---|
| `run [--dry-run] [--no-llm] [--no-baseline]` | one full cycle |
| `watch` | repeat every `poll_minutes` in a visible window |
| `list [--limit N]` | ranked matches in the terminal |
| `rescore` | run Ollama on stored jobs that lack a model score |
| `refilter` | re-apply current filters to stored jobs, hiding ones that now fail |
| `resume --job ID` / `--file jd.txt --title ... --company ...` / `--lint` / `--no-compile` | build a tailored resume or lint the master file |
| `dashboard [--port 8765] [--no-open]` | local web dashboard at http://127.0.0.1:8765 |
| `check [--sources]` | health check; `--sources` also fetches from every source |
| `test-notify` | send a sample alert |

The scheduled task (`scripts/install_task.ps1`) runs hidden via `pythonw` at logon and every 30 minutes, with StartWhenAvailable and no overlapping runs. Tests: `pytest` (93 pass).

### One cycle
1. Fetch from every source. A failing source is logged and skipped, never fatal. Each source tracks its last success so it can look back over a gap after the laptop slept.
2. Dedupe: the same company plus normalized title counts once across sources.
3. The first run for each source is a silent **baseline** (stores existing jobs, no alerts). Adding a new company later baselines only that one.
4. Sanitize the posting (`guard.py`): remove hidden text, invisible characters and prompt-injection-like lines.
5. Hard filters (`filters.py`): title must match `target_titles`; no `exclude_title_words`; required years not above `max_years_required`; location rules (onsite only in listed areas; remote allowed unless tied to another region).
6. Keyword score 0-100: title match up to 30, skill overlap up to 50, entry-level cue +10, years requirement ≤1 or absent +5.
7. Jobs with keyword score at or above `min_keyword_score` (35) and still fresh go to the local Ollama model (default `qwen2.5:3b`, JSON-schema output), max 8 per cycle.
8. Final fit = 0.7 × LLM + 0.3 × keyword. If Ollama is down, the keyword score is used alone.
9. Alert if fit ≥ `alert_threshold` (70) and the job is within `freshness_hours` (6), max 5 alerts per cycle.

### Sources
| Source | Notes |
|---|---|
| ATS company boards (Greenhouse, Lever, Ashby, Workable) | public JSON; slugs listed in `companies.yaml` (currently only `gitlab`) |
| freehire (freehire.me API) | main source today; query parameter names unverified |
| LinkedIn guest endpoints | low volume; against LinkedIn terms; personal use |
| JobStreet PH | GraphQL; see section 5 |
| Indeed PH | optional Playwright; off by default; bot checks likely |

### Files
- `config.yaml`: thresholds, model, schedules, search queries per source, alert channels. `profile.yaml`: target titles, excluded words, skills (strong/familiar), locations, projects. `companies.yaml`: ATS slugs. `.env`: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (never share).
- Code in `jobpulse/`: `__main__.py`, `config.py`, `models.py`, `db.py` (SQLite), `guard.py`, `filters.py`, `keyword_score.py`, `ranking.py`, `llm_score.py`, `notify.py`, `pipeline.py`, `dashboard.py` + `static/index.html`, `resume.py`, `resume_master.py`, `sources/` (`base`, `ats`, `freehire`, `linkedin`, `jobstreet`, `indeed`).
- Data: `data/` (SQLite DB, `jobpulse.log`, `data/resumes/` output).

### Dashboard
FastAPI bound to 127.0.0.1 only. Tabs: New / Saved / Applied / Dismissed / All. Filters: search box, Fit (Any, 40+, 55+, 70+, 80+), Posted within (6h to 30d), Sort (Best match, Highest fit, Newest). Buttons: Open, Save, Applied, Dismiss, Resume, Run now. Source health dots. Security: text rendered with `textContent` only (never HTML), POSTs require a JSON body (blocks cross-site forms), file downloads validated by name.

### Resume generator
Deterministic, no LLM. Uses only `[x]` bullets from his master file, skills from "Used in finished work", numbers from the Metrics Ledger. Picks 1-2 role tags, ranks projects, fits 13 bullets (11 with certifications), self-validates, and writes `.tex`, `_notes.md` (keywords the master can't back up, what was cut) and a `.pdf` if `pdflatex` (MiKTeX: `winget install MiKTeX.MiKTeX`) is installed. Read the notes before sending any resume.

## 4. Editing the search and what it looks for
- **Where to search:** `config.yaml` → `sources.<name>.queries` (keywords + location). Add/remove lines.
- **What counts as a match:** `profile.yaml` → `target_titles`, `exclude_title_words`, `max_years_required`, `skills.strong/familiar`, `locations`.
- **Which companies:** `companies.yaml`, slug taken from the careers URL (`boards.greenhouse.io/<slug>`, `jobs.lever.co/<slug>`, `jobs.ashbyhq.com/<slug>`, `apply.workable.com/<slug>`).
- **Strictness:** `alert_threshold`, `freshness_hours`, `max_alerts_per_cycle`, `min_keyword_score`.
- Searching a keyword is wasted if the matching title is not in `target_titles`; change both together.

## 5. Problems and fixes

| Problem | Cause | Fix |
|---|---|---|
| Resume page-count check returned nothing | pdflatex log lines wrapped | strip newlines before matching |
| Summary validator flagged "3" in "CSS3" | digit regex too loose | standalone-number regex |
| Multi-word tech terms split | `\x20` in a term list | comma-separated list |
| "Tailwind CSS" also matched "css3" | overlapping matches | longest match wins |
| Doubled period in generated summary | sentence joiner | rstrip then add one period |
| Test failed on word "innerHTML" in a comment | test forbids the word | reword comment |
| Dashboard filters seemed dead; list stale | dashboard server was not running; handlers swallowed the fetch error | every handler wrapped; red banner "Can't reach Job Pulse" with Try again; stale list greyed |
| Foreign remote jobs (Almaty, Katowice) shown | remote check only blocked a fixed list of countries | remote job tied to a named place is dropped unless the listing says Philippines/Asia/APAC/worldwide (`remote_requires_open_region`, default true); freehire `region` field kept; `refilter` command cleans old rows |
| No "best fit" view | only min-fit filter | Sort dropdown (Best match / Highest fit / Newest) and segmented Fit buttons |
| Native dropdowns looked poor | default selects | segmented controls, styled select, dark-mode support |
| Run now looked broken | silent failure when server down | clear messages; verified end-to-end with a fake source (it worked) |
| Possible SQLite lock between scheduler and dashboard | default 5 s timeout | 30 s timeout plus WAL mode |
| Resume JobPulse entry was inaccurate | master described Pandas/PostgreSQL/Streamlit | rewritten as Python, SQLite, FastAPI, Ollama, Telegram, Task Scheduler, pytest; removed Streamlit/Pandas/PostgreSQL from its evidence; removed `data-analyst` tag from it |
| JobStreet red dot, 0 jobs | endpoint was a guess (`/api/jobsearch/v5/search`) | rewritten for the real `POST https://ph.jobstreet.com/graphql` (operation `JobSearchV7Shadow`) using a trimmed query and request shape copied from his browser capture; response parser tested on a real sample job |
| JobStreet returns only relevance order | `sort` is null in the captured request | unset; if needed, capture the request after choosing date sort and set `sort:` in config |
| JobStreet posted-date | captured filter `listedAt: "1d"` | used as default; wider catch-up values `3d`/`7d` are guesses and fall back to `1d` if rejected |

## 6. Current state (end of this conversation)
- Working: scheduler, Telegram alerts (configured through `.env`; confirm it still sends with `test-notify`), dashboard, freehire, LinkedIn, resume generator, filters, sort/fit controls.
- Rewritten but **not yet verified on his machine:** the JobStreet GraphQL source. Next step: `python -m jobpulse check --sources` and read the `jobstreet` line.
- Experimental, off by default: JobStreet `category_id: 6281` (ICT) query; Indeed.
- `companies.yaml` has only `gitlab`, so company boards add almost nothing until he adds Filipino/remote-first employers.
- Scores of ~77 on the dashboard may be keyword-only until Ollama scores them (`python -m jobpulse rescore`).

## 7. Open items and ideas
- Fix filter gaps: "mid-level" and "3 or more years"/"at least N years" are not caught by the years rule.
- The "hidden text" flag on LinkedIn postings is probably a false positive.
- Optional: a `find-company` helper and a generic careers-page reader; a fourth resume project if page space allows; surface JobStreet sort by date.
- Master resume file notes: `PRJ-4` and `PRJ-5` have no link; `PRJ-5` has no date; Fortinet certificates still `[FILL]`; Node.js, Docker, CI/CD, Agile, Software testing and schema migrations have no evidence so the generator leaves them off.
- Caveats: scrapers (LinkedIn, JobStreet, Indeed) can break and their terms forbid automation; use for personal use at low volume. A 3B model is a rough judge, so treat scores as a shortlist. Job postings are untrusted text.

## 8. Rules the user set for the assistant
- He wants only the **changed files** sent, not the whole project zip, after each update.
- He runs everything on Windows PowerShell, so give commands for it.
- Bullets on his resume must come from his own master file; nothing may be invented.
