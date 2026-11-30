# Job Pulse

A free, local job finder. Every ~30 minutes it checks job sources, drops jobs that don't suit you,
scores the rest against your profile (keywords first, then a local LLM via Ollama), and alerts you
on Telegram and your desktop when a fresh, good-fit job appears, so you can apply early.
A local dashboard lists everything ranked by fit and freshness.

No Claude plan or paid API needed. Everything runs on your laptop.

## Setup (Windows, about 15 minutes)

### 1. Python environment

```powershell
cd job-pulse
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Local model (Ollama)

```powershell
winget install Ollama.Ollama      # or download from https://ollama.com
ollama pull qwen2.5:3b            # ~2 GB, fits your 4 GB GPU
```

Ollama starts with Windows and runs in the tray. `qwen2.5:7b` judges better but is slower on 4 GB VRAM;
change `llm.model` in `config.yaml` to switch.

### 3. Telegram alerts

1. In Telegram, message **@BotFather**, send `/newbot`, follow the prompts, copy the **token**.
2. Open your new bot and send it any message (e.g. "hi").
3. Visit `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser and find `"chat":{"id":123456789,...}`.
4. Copy `.env.example` to `.env` and fill in:
   ```
   TELEGRAM_BOT_TOKEN=123456:ABC...
   TELEGRAM_CHAT_ID=123456789
   ```

Never share or commit `.env`.

### 4. Make it yours

- **`profile.yaml`** (most important): your real skills, target titles, excluded words, locations, and project
  descriptions. The LLM may only credit what's listed here, so don't add skills you couldn't defend in an interview.
- **`companies.yaml`**: career boards to watch (Greenhouse/Lever/Ashby/Workable slugs). More boards = earlier
  alerts. Add companies that hire in the Philippines or remote-first.
- **`config.yaml`**: thresholds, model, search queries, which sources and alert channels are on.

### 5. Verify everything

```powershell
python -m jobpulse check --sources   # tests Ollama, Telegram config, and fetches from every source
python -m jobpulse test-notify       # sends a sample alert to Telegram + desktop
python -m jobpulse run --dry-run     # one full cycle, prints what it would alert, marks nothing
```

**Do this before relying on it.** The fetchers were written without access to the live sites, so one may need
adjusting. A failing source never stops the others; send me the error line and I'll fix it.

### 6. Run it automatically every 30 minutes

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1
```

This registers a Task Scheduler job that runs hidden, every 30 minutes and at logon. If the laptop was asleep or
off, it runs as soon as you're back and each source looks back over the gap, so you still catch what you missed.
Options: `-IntervalMinutes 20`, `-Python <path to pythonw.exe>`.

- Test it now: `Start-ScheduledTask -TaskName JobPulse`, then read `data\jobpulse.log`.
- Remove it: `powershell -ExecutionPolicy Bypass -File scripts\uninstall_task.ps1`.
- Prefer a visible window instead? `python -m jobpulse watch` does the same loop while the window stays open.

### 7. Dashboard

```powershell
python -m jobpulse dashboard         # opens http://127.0.0.1:8765
```

Or double-click `scripts\dashboard.bat` (put a shortcut on your desktop). Rank = fit + a bonus for fresh postings.
Mark jobs **Save / Applied / Dismiss**, filter by fit and age, and use **Run now** for an immediate cycle. The
source bar shows which feeds are healthy (hover a red dot for the error). It listens on your laptop only.

## Commands

```
python -m jobpulse run [--dry-run] [--no-llm] [--no-baseline]   one cycle
python -m jobpulse watch                                          a cycle every poll_minutes
python -m jobpulse list [--limit N]                               ranked matches in the terminal
python -m jobpulse rescore                                        LLM-score stored jobs lacking a model score
python -m jobpulse dashboard [--port 8765] [--no-open]
python -m jobpulse check [--sources]                              health check
python -m jobpulse test-notify
```

**The first run for each source is silent.** It stores what's already posted as a baseline so you aren't flooded with
old jobs. Alerts start with the next cycle. `--no-baseline` skips this. Adding a new company later baselines just that one.

## Sources

| Source | Needs | Reliability |
|---|---|---|
| Company boards (Greenhouse/Lever/Ashby/Workable) | nothing | Best: public JSON, often earliest |
| freehire | nothing | Good, but query param names are unverified |
| LinkedIn public listings | nothing | Works, rate-limits; low volume; against LinkedIn's terms |
| JobStreet PH | nothing | Unverified endpoint (see config.yaml for how to fix) |
| Indeed PH | `pip install playwright` + `playwright install chromium`, set `enabled: true` | Weakest: Indeed often shows a bot check, and it then skips that cycle |

## How a cycle works

1. Fetch from every source. A failing source is logged and skipped, never fatal.
2. Dedupe (same company + title across sources counts once).
3. Sanitize the posting (hidden text, invisible characters, instruction-like lines removed).
4. Hard filters: target title, no senior/excluded words, years of experience, location/remote rules.
5. Keyword score (0-100) from title match, skill overlap and entry-level signals.
6. Jobs at or above `min_keyword_score` and still fresh go to the local LLM (max `llm.max_jobs_per_cycle`).
7. Final fit = 0.7 x LLM + 0.3 x keyword. If Ollama is down, the keyword score is used alone.
8. Alert if fit >= `alert_threshold` and the job is within `freshness_hours`.

## Troubleshooting

- **No alerts at all:** the first run is a silent baseline. Run again, or check `python -m jobpulse list`.
- **"Ollama not reachable":** start Ollama from the Start menu; confirm with `ollama list`.
- **Scoring is slow:** the first request loads the model (10-20 s). Lower `llm.max_jobs_per_cycle` or use a smaller model.
- **A source keeps failing:** `data\jobpulse.log` has the details; the dashboard source bar shows which one.
- **Too many / too few alerts:** adjust `alert_threshold` (default 70) and `min_keyword_score` in `config.yaml`.
- **Task didn't run:** open Task Scheduler > JobPulse > History, or run it manually and read the log.

## Caveats

- Scrapers can't be guaranteed: sites change, and LinkedIn, Indeed and JobStreet forbid automated access in their
  terms. Keep volume low and use it for yourself only. Company boards and freehire are the dependable core.
- A 3B model is a rough judge. Treat scores as a shortlist, not a verdict.
- Job postings are untrusted text. They're sanitized before the model sees them, but still read a posting before applying.

## Tests

```powershell
pytest
```
