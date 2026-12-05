---
title: Master Resume (source of truth) — Rupert Daniel Garcia
purpose: A chatbot reads this file plus a job description and builds a tailored one-page resume. Wording is based on Rupert_Garcia_Master_Resume_Improved.tex.
last_updated: 2026-11-29
version: 2
---

# 0. FILE KEY

**Status:** `DONE` · `IN-PROGRESS` · `PLANNED` · `OPTIONAL` (real and finished, but low priority; see its note) · `PARKED`

**Bullet checkbox = permission to use.**
- `[x]` = built and verified. May appear on a resume.
- `[ ]` = planned or unverified. Must NEVER appear on a resume.
A bullet flips from `[ ]` to `[x]` only when Rupert has built it, tested it, and can explain it in an interview.

**Bullet levels:** `S` = short (one to two lines). `L` = long, with extra detail. If an `L` bullet is empty, use the `S` bullet.

**Role tags**

| Tag | Job titles it covers |
| --- | --- |
| `web-dev` | Web Developer, Junior Web Developer |
| `frontend` | Frontend Developer, Junior React Developer, UI Developer |
| `backend` | Backend Developer, Junior API Developer |
| `fullstack` | Full Stack Developer, Software Developer, Junior Software Engineer |
| `data-analyst` | Data Analyst, Junior Data Analyst, BI/Reporting Analyst |
| `associate-eng` | Associate Engineer, Associate Software Engineer, IoT/Embedded (junior), Application/Systems Engineer |
| `ai-automation` | AI/Automation Specialist, Junior AI Engineer |
| `qa-test` | QA Engineer, Test Automation Engineer (junior) |
| `security` | Security/SOC Analyst — **PARKED** |

---

# 1. DRAFT RULES FOR THE CHATBOT (not final until Rupert approves)

**A. Truthfulness**
1. Use only `[x]` bullets. Never use `[ ]` bullets or anything from a `PLANNED` or `IN-PROGRESS` entry.
2. Never invent or round up numbers, tools, dates, or outcomes. Numbers come only from the Metrics Ledger (Section 10).
3. List a skill only if it is in "Used in finished work" (Section 8). Skills under "listed, no evidence" are left off.
4. If the job asks for something this file does not have, do not add it. Report it as a gap.

**B. Selection**
5. Read the job title and description, then pick 1–2 role tags from Section 0.
6. Always include all Experience. Pick 3 projects (4 only if the page allows), ranked by tag match, then by keyword overlap, then by newest.
7. Use `OPTIONAL` projects only if fewer than 3 projects match, or the role is in fintech, trading, or algorithmic automation.
8. Use 2–4 bullets per job and 2–3 per project. Prefer `S` bullets; use an `L` bullet only for the best-matching one or two entries.
9. Skills: keep only evidenced ones, grouped and ordered the way the job posting words them. Match the posting's exact term only when it means the same thing (e.g. "REST APIs" for "RESTful services").
10. Certifications: leave out unless the role's tag matches the certification's tag.

**C. Format**
11. One page. Use only the template's macros and settings. Plain characters only (write "Binan", never "Biñan"). Bold only metrics and core technologies, at most 2 per bullet.
12. Output the resume body only. Never change the preamble.

**E. Wording (added after reviewing a sample tailored resume)**
- Copy bullets word for word. Allowed edits only: bold a metric or core technology, swap a term for the posting's equivalent when it means the same thing, or shorten a clause.
- Never add inflated words ("optimized", "architected", "scalable", "seamlessly", "proficient").
- Never turn one fact into a different one. Example: "migrated and trained 100+ employees" must not become "engineered database migrations".
- The Professional Summary may use only the degree, the internships, Metrics Ledger numbers, and skills from "Used in finished work".
- Add hyperlinks only when this file gives the link.

**D. Report back (after every resume)**
13. List: tags matched; job keywords covered; job keywords missing (gaps); what was cut and why; anything needing Rupert's confirmation.

**Rules for Rupert (keeping the file honest)**
- Mark a bullet `[x]` only when you can explain it from end to end.
- When a project's numbers exist (tests, accuracy, load time), add them to Section 10 and to the bullet.

**Defaults used in `resume_template.tex` (change if you disagree):** Professional Summary on; 3 projects; intern titles without "(On-the-Job Training)"; Certifications section optional, placed last. **Still open:** where the Fortinet certs go when a role is security or IT.

---

# 2. CONTACT

- Name: Rupert Daniel Garcia
- Location: Binan City, Laguna, Philippines
- Phone: +63 991-402-7167
- Email: rupert.garcia.dev@gmail.com
- LinkedIn: https://www.linkedin.com/in/rupert-daniel-garcia-bb1674132
- GitHub: https://github.com/rupertgarcia
- Portfolio: [FILL: add once SM-1 is live]

---

# 3. ROLE PROFILES

| Tag | Screens for | Current evidence | Gaps |
| --- | --- | --- | --- |
| `web-dev` | HTML/CSS/JS, responsive design, hosting and deployment, PHP/CMS (common locally) | CTP Red site; Gruppo repair-request platform (PHP/Bootstrap) | performance and accessibility numbers; public portfolio |
| `frontend` | React, TypeScript, state, API consumption, testing, accessibility | CTP Red; Sentifi Lite; Dialysis; STRATA dashboard | automated frontend tests; Lighthouse numbers |
| `backend` | REST APIs, SQL, auth, Docker, testing, CI/CD, cloud | Sentifi Lite (FastAPI, SQLAlchemy, MySQL); Dialysis (RBAC, RLS) | Docker, CI/CD, tests, Node.js service |
| `fullstack` | frontend + backend + database + deployment | Sentifi Lite; Dialysis; STRATA | tests and CI/CD around the full stack |
| `data-analyst` | SQL, Excel, Python/Pandas, BI tool, dashboards, statistics | STRATA data prep; Sentifi Lite analytics queries | BI tool, Excel, statistics, a findings write-up |
| `associate-eng` | engineering fundamentals, hardware-software integration, C/Python, troubleshooting, documentation | Gruppo NFC rollout + C# utility; STRATA (Raspberry Pi, RS-485 sensor) | embedded C, Linux/networking, documentation samples |
| `ai-automation` | LLM APIs, RAG, evaluation, automation, Python scripting | JobPulse (local LLM scoring, scheduled automation); STRATA ML model; Sentifi Lite scraper | LedgerLens AI once built; evaluation work |
| `qa-test` | test automation, bug reports, CI | none yet | RelayOps end-to-end tests once built; SM-7 |

---

# 4. EDUCATION

### EDU-1 · Polytechnic University of the Philippines – Binan Campus
- Bachelor of Science in Computer Engineering · Binan City, Laguna
- Graduated: September 2026
- Relevant coursework line (optional): [FILL]

---

# 5. EXPERIENCE

### EXP-1 · Web Developer Intern — CTP Red
- **Status:** DONE · **Dates:** July 2025 – September 2025 · **Location:** Filinvest City, Alabang, Muntinlupa City
- **Tags:** `web-dev` `frontend`
- **Stack:** React, TypeScript, Figma, Hostinger
- **Bullets**
  - [x] S1: Developed a responsive company website using React and TypeScript, translating Figma designs into interfaces for rental listings and company information; deployed the site through Hostinger.
  - [ ] L1: [FILL: pages built, number of listings, devices tested, Lighthouse score]
- **[CONFIRM]:** Did you create the Figma designs yourself? If yes, "Designed in Figma and built with React and TypeScript" is stronger and just as accurate.
- **Keywords:** React, TypeScript, Figma, responsive design, Hostinger, deployment

### EXP-2 · Software Developer Intern — Gruppo EMS, Inc.
- **Status:** DONE · **Dates:** July 2024 – September 2024 · **Location:** Laguna Technopark, Binan, Laguna
- **Tags:** `associate-eng` `backend` `web-dev` `fullstack`
- **Stack:** C#, Visual Studio, PHP, Bootstrap, NFC hardware
- **Bullets**
  - [x] S1: Supported rollout of an NFC employee ID system across EMS and Creotec, covering more than 5,000 day- and night-shift personnel.
  - [x] S2: Migrated and trained 100+ employees during the pilot phase, then transitioned system operations to Human Resources for wider deployment.
  - [x] S3: Built an NFC reader/writer utility using C# and Visual Studio to support employee ID card operations.
  - [x] S4: Developed a PHP- and Bootstrap-based digital repair-request platform that replaced paper logging and centralized more than 450 monthly service requests.
  - [ ] L: [FILL: database used, card reader model, how the handover to HR worked]
- **Verified facts:** 5,000+ personnel; 100+ employees migrated and trained (pilot); 450+ monthly requests; system ownership moved to HR.
- **Do not claim:** faster processing or better tracking accuracy (no measured result).
- **Keywords:** NFC, C#, PHP, Bootstrap, employee ID system, migration, user training, handover

---

# 6. PROJECTS — BUILT

### PRJ-1 · Sentifi Lite
- **Status:** DONE · **Dates:** 2026 · **Tags:** `fullstack` `backend` `frontend` `data-analyst`
- **Stack:** React (Vite), FastAPI, MySQL, SQLAlchemy, Playwright, Bootstrap
- **Links:** https://github.com/rupertgarcia/sentifi-lite
- **Bullets**
  - [x] S1: Built a full-stack content-tagging platform using React (Vite) and FastAPI, with MySQL and SQLAlchemy managing projects, scraped posts, and nested comment threads.
  - [x] S2: Developed an asynchronous Playwright scraper to expand lazy-loaded comment threads, extract text-only comments and nested replies, and prevent duplicate imports using SHA-256 hashes of source URLs.
  - [x] S3: Implemented a recursive comment-tree tagging interface with four labels (Positive, Negative, Neutral, Troll), optimistic UI updates, and server-side progress counters derived from source data.
  - [x] S4: Built per-project analytics for label distribution, completion tracking, and post-level breakdowns using aggregate SQL queries.
- **Verified facts:** single-user, locally hosted tool; four labels.
- **Do not claim:** production use, multiple users, or sentiment-model accuracy.
- **Keywords:** FastAPI, React, Vite, MySQL, SQLAlchemy, Playwright, web scraping, async, SQL aggregation

### PRJ-2 · STRATA — IoT Soil Diagnostic and Crop Recommendation System
- **Status:** DONE · **Dates:** 2025 – 2026 · **Tags:** `associate-eng` `data-analyst` `ai-automation` `fullstack`
- **Stack:** Next.js, Python, Raspberry Pi, RS-485 soil sensor, Scikit-learn
- **Links:** https://github.com/rupertgarcia/STRATA_PROGRAMS
- **Bullets**
  - [x] S1: Integrated a Raspberry Pi with a seven-parameter RS-485 soil sensor to collect moisture, temperature, electrical conductivity, pH, nitrogen, phosphorus, and potassium measurements for crop recommendations.
  - [x] S2: Prepared model-training data from team-collected and publicly sourced datasets, applying missing-value imputation before training a Scikit-learn RandomForestClassifier.
  - [x] S3: Developed a role-secured Next.js dashboard for sensor-data visualization, crop recommendations, and soil-remediation guidance, incorporating user-selected soil type into the prediction workflow.
  - [ ] L: [FILL: dataset size, number of crop classes, accuracy or F1 score]
- **Do not claim:** any accuracy figure unless Rupert supplies the real number.
- **Keywords:** IoT, Raspberry Pi, RS-485, Scikit-learn, Random Forest, imputation, Next.js

### PRJ-3 · Patient-Dialysis Records System
- **Status:** DONE · **Dates:** 2026 · **Tags:** `fullstack` `backend` `frontend`
- **Stack:** React, TypeScript, Supabase (PostgreSQL), Tailwind CSS, Vercel
- **Links:** https://github.com/rupertgarcia/Patient-Dialysis-Records-System
- **Bullets**
  - [x] S1: Developed a patient-records management application using React, TypeScript, and Supabase (PostgreSQL), with deployment on Vercel.
  - [x] S2: Designed relational database schemas and implemented role-based access control (RBAC) and row-level security (RLS) to restrict access to patient records.
  - [x] S3: Integrated REST APIs and asynchronous data fetching to support patient-record retrieval and administrative workflows.
  - [ ] L: [FILL: tables, user roles, features, test coverage]
- **Keywords:** React, TypeScript, Supabase, PostgreSQL, RBAC, row-level security, REST APIs, Vercel

### PRJ-4 · JobPulse — Local Job Finder and Fit Scorer
- **Status:** DONE · **Dates:** 2026 · **Tags:** `backend` `ai-automation` `fullstack`
- **Stack:** Python, SQLite, FastAPI, Ollama (local LLM), Telegram Bot API, Windows Task Scheduler, pytest
- **Links:** [FILL]
- **Bullets**
  - [x] S1: Built a Python job-monitoring tool that polls company career-board APIs (Greenhouse, Lever, Ashby, Workable) and job aggregators every 30 minutes, removing duplicate listings across sources and storing results in SQLite.
  - [x] S2: Implemented two-stage fit scoring: rule-based filters and keyword scoring, then a local Ollama LLM that returns structured JSON ratings against a skills profile, with a sanitizer that strips hidden text and prompt-injection lines from postings.
  - [x] S3: Added Telegram and desktop alerts for fresh, high-fit listings, running unattended through Windows Task Scheduler with catch-up after the laptop sleeps.
  - [x] S4: Built a local FastAPI dashboard to rank, filter, and track listings, with per-job tailored one-page resume generation, and covered the pipeline with pytest tests.
  - [ ] L: [FILL: key finding or result, e.g. how many alerts led to applications]
- **Verified facts:** single-user, runs locally on a Windows laptop, no paid APIs; scoring is a shortlist aid, not a verdict; some sources (JobStreet, Indeed) are unreliable or off.
- **Do not claim:** analytics or trend analysis of the job market, Pandas, PostgreSQL or Streamlit (not used), listing counts, scoring accuracy, multi-user or hosted use, or that every listed site works.
- **Keywords:** Python, SQLite, FastAPI, Ollama, LLM scoring, job aggregation, deduplication, Telegram alerts, Task Scheduler, pytest, prompt-injection sanitizing

### PRJ-5 · XAUUSD Algorithmic Trading System (MetaTrader5) — `OPTIONAL`
- **Status:** Module A `DONE` (scalper, live account) · Module B `IN-PROGRESS` (trend engine) · **Tags:** `backend` `data-analyst`
- **Stack:** Python, MetaTrader5 library, CSV/JSON logging
- **Use only for:** fintech, trading, algorithmic, or Python-automation roles; or as a third or fourth project when nothing else matches.
- **Bullets**
  - [x] S1: Built a master-slave algorithmic trading bot in Python using the MetaTrader5 library, with a trend filter (M15 200-EMA) controlling an M1 scalping strategy (RSI + EMA pullback).
  - [x] S2: Added a circuit breaker, single-instance lock file, and persistent CSV/JSON state so the bot stays reliable across restarts.
  - [ ] Module B (trend engine): no bullets until it runs, logs, and has a documented backtest or forward test.
- **Verified facts:** circuit breaker pauses the scalper 30 min after 3 losses in 15 min; fixed a duplicate-trade bug and a lost-state bug; live results are mixed (about 38% win rate against a 1:2 reward-to-risk setup).
- **Do not claim:** profitability or returns.

---

# 7. PROJECTS — PLANNED (all bullets `[ ]` until built and tested)

### PLN-1 · RelayOps — Real-Time Service Operations Platform
- **Status:** PLANNED · **Est. size:** 4–6 weeks · **Tags:** `fullstack` `backend` `qa-test`
- **Stack:** Next.js, TypeScript, NestJS, PostgreSQL, WebSockets, Redis, BullMQ
- **Target bullets** (rewrite each to match what is actually built)
  - [ ] T1: Developed a multi-tenant service operations platform using Next.js, TypeScript, NestJS, and PostgreSQL to manage customer requests, technician assignments, and repair workflows.
  - [ ] T2: Implemented real-time work-order synchronization using WebSockets, with concurrency controls to prevent conflicting updates.
  - [ ] T3: Designed an automated SLA monitoring system using Redis and BullMQ for background processing, deadline escalation, and notification retries.
  - [ ] T4: Implemented role-based access control, workflow validation, audit logging, and automated end-to-end testing.
- **Milestones** (each unlocks its bullet): [ ] core CRUD + multi-tenancy (T1) · [ ] WebSockets + conflict handling (T2) · [ ] SLA queue (T3) · [ ] RBAC, audit log, e2e tests, Docker, CI (T4)
- **Metrics to capture:** number of e2e tests; concurrent clients tested; SLA escalation delay; tenants and roles supported.
- **Closes skill gaps:** Node.js, Docker, CI/CD, software testing, schema migrations.

### PLN-2 · LedgerLens AI — Intelligent Invoice Processing and Reconciliation
- **Status:** PLANNED · **Est. size:** 4–6 weeks · **Tags:** `ai-automation` `backend` `fullstack` `data-analyst`
- **Stack:** Python, FastAPI, PostgreSQL, OCR, Redis, Celery
- **Target bullets** (rewrite each to match what is actually built)
  - [ ] T1: Developed an AI-assisted document processing system using Python, FastAPI, PostgreSQL, and OCR to extract structured information from digital and scanned invoices.
  - [ ] T2: Implemented automated invoice-to-purchase-order reconciliation with validation rules, duplicate detection, and discrepancy identification.
  - [ ] T3: Designed an asynchronous processing pipeline using Redis and Celery, including job tracking, retry handling, and idempotent document processing.
  - [ ] T4: Built a human-in-the-loop document verification interface with extraction review, approval workflows, and operational analytics.
- **Milestones:** [ ] extraction (T1) · [ ] reconciliation rules (T2) · [ ] async pipeline (T3) · [ ] review UI + analytics (T4)
- **Metrics to capture:** invoices in the test set; field-extraction accuracy; reconciliation match rate; duplicates caught; processing time per document.

### Smaller projects (1–2 weeks each; fill the gaps the two big ones don't)
| ID | Project | Tags | Why |
| --- | --- | --- | --- |
| SM-1 | Portfolio website (Next.js, Tailwind, Vercel) | `web-dev` `frontend` | public link; Lighthouse and accessibility scores |
| SM-2 | SQL analytics project on a public dataset, with a Power BI or Tableau dashboard and a written finding | `data-analyst` | BI tool, SQL depth, insight writing |
| SM-3 | Excel + Python KPI report that regenerates from raw data | `data-analyst` | Excel, reporting automation |
| SM-4 | IoT sensor node with MQTT, a dashboard, and threshold alerts | `associate-eng` | MQTT, device-to-dashboard |
| SM-5 | Embedded C sensor driver (I2C/SPI) with a serial protocol | `associate-eng` | embedded C |
| SM-6 | Linux server lab: nginx, systemd, HTTPS, backup script, setup guide | `associate-eng` `backend` | Linux, networking, documentation |
| SM-7 | Add tests, Docker, and GitHub Actions CI to Dialysis or Sentifi Lite | `backend` `qa-test` | closes Docker, CI/CD, testing in about a week |

**Suggested order:** SM-7 first (fast, and reused in RelayOps) → SM-1 → RelayOps → SM-2 and SM-3 → LedgerLens AI → SM-4 to SM-6. A free certification fits between each.

Dropped from the earlier plan because RelayOps or LedgerLens now covers them: REST API with Docker/CI, real-time app, inventory manager, scheduled ETL, test automation suite. Optional later: RAG chatbot with an evaluation set.

---

# 8. SKILLS INVENTORY

### Used in finished work
| Skill | Evidence |
| --- | --- |
| JavaScript, TypeScript | EXP-1, PRJ-3 |
| Python | PRJ-1, PRJ-2, PRJ-4, PRJ-5 |
| C# | EXP-2 |
| PHP | EXP-2 |
| SQL, PostgreSQL (Supabase) | PRJ-3 |
| SQLite | PRJ-4 |
| MySQL, SQLAlchemy | PRJ-1 |
| React | EXP-1, PRJ-1, PRJ-3 |
| Vite | PRJ-1 |
| Next.js | PRJ-2 |
| Tailwind CSS | PRJ-3 |
| Bootstrap | EXP-2, PRJ-1 |
| FastAPI | PRJ-1, PRJ-4 |
| Playwright (web scraping) | PRJ-1 |
| REST APIs | PRJ-3 |
| RBAC, row-level security | PRJ-3 |
| Pandas, regex, data preprocessing | PRJ-2 |
| Scikit-learn, Random Forest | PRJ-2 |
| Ollama (local LLM scoring) | PRJ-4 |
| Telegram Bot API | PRJ-4 |
| Windows Task Scheduler | PRJ-4 |
| pytest | PRJ-4 |
| Raspberry Pi, RS-485 sensor | PRJ-2 |
| Figma, Hostinger | EXP-1 |
| Vercel | PRJ-3 |
| Git, GitHub | all |
| HTML5, CSS3 | EXP-1 |

### Listed on the .tex master but NO evidence yet
| Skill | Status | Closed by |
| --- | --- | --- |
| Docker | `LISTED-NO-EVIDENCE` | SM-7, PLN-1 |
| CI/CD | `LISTED-NO-EVIDENCE` | SM-7, PLN-1 |
| Software testing | `LISTED-NO-EVIDENCE` (Playwright is used for scraping, not testing) | SM-7, PLN-1 |
| Node.js | `LISTED-NO-EVIDENCE` | PLN-1 (NestJS) |
| Schema migrations | `LISTED-NO-EVIDENCE` | PLN-1 |
| Agile | `LISTED-NO-EVIDENCE` | [FILL: any team or school project run in sprints] |

---

# 9. CERTIFICATIONS

### Earned
- **CERT-1** · [FILL: exact Fortinet title #1] · Fortinet · [FILL: year] · `security`
- **CERT-2** · [FILL: exact Fortinet title #2] · Fortinet · [FILL: year] · `security`
- **TRN-1** · Radenta Academy practical cybersecurity coursework (vulnerability assessment with Nessus and NIST SP 800-115, SOC alert analysis, incident response) · `security`

### Planned free courses (one every 3–5 days)
Hours are as listed on a third-party list (Jobscan, checked Nov 2026). Confirm the certificate is still free before starting. List one only after the certificate exists.

| ID | Course | Provider | Listed time | Tags |
| --- | --- | --- | --- | --- |
| C-01 | Python | Kaggle Learn | 5 hrs | `data-analyst` `ai-automation` |
| C-02 | Intro to Machine Learning | Kaggle Learn | 3 hrs | `data-analyst` `ai-automation` |
| C-03 | Intermediate Machine Learning | Kaggle Learn | 4 hrs | `ai-automation` |
| C-04 | Google Analytics Certification | Google Skillshop | 5 hrs | `data-analyst` `web-dev` |
| C-05 | Excel for Beginners | Great Learning | 6.75 hrs | `data-analyst` |
| C-06 | Introduction to IoT | Cisco Networking Academy | 6 hrs | `associate-eng` |
| C-07 | Cloud Computing Fundamentals | Google Cloud Skills Boost | 2 hrs | `backend` `fullstack` |
| C-08 | Getting Started with AWS Services Fundamentals | SkillUp | 4 hrs | `backend` `fullstack` |
| C-09 | MongoDB Basics | MongoDB University | 8.5 hrs | `backend` |
| C-10 | MATLAB Onramp | MathWorks | 2 hrs | `associate-eng` |
| C-11 | Python (Basic) Skills Certification Test | HackerRank | test | `backend` `data-analyst` |
| C-12 | Introduction to Front-End Development | SkillUp | 12 hrs | `frontend` `web-dev` |
| C-13 | AI Fundamentals / Foundations in Generative AI | IBM SkillsBuild | not listed | `ai-automation` |

Longer programs, not 3–5 days: freeCodeCamp certifications; Harvard CS50P.

---

# 10. METRICS LEDGER (only these numbers may appear as facts)

| Number | Meaning | Source |
| --- | --- | --- |
| 5,000+ | personnel covered by the NFC ID rollout | EXP-2 |
| 100+ | employees migrated and trained in the pilot | EXP-2 |
| 450+ per month | service requests centralized in the repair-request platform | EXP-2 |

**No numbers yet (add when real):** CTP Red site speed; STRATA accuracy and dataset size; Dialysis tables and roles; RelayOps and LedgerLens results.

---

# 11. TEMPLATES

### New project
```
### PRJ-N · Name
- **Status:** · **Dates:** · **Tags:**
- **Stack:**
- **Links:**
- **Bullets**
  - [ ] S1:
  - [ ] L1:
- **Verified facts:**
- **Do not claim:**
- **Keywords:**
```

### New certification
```
- **CERT-N** · Exact official title · Provider · Year · `tag` · credential link or ID
```
