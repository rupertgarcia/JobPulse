"""Alerts: Telegram (works on your phone), a Windows desktop notification, and the console."""

from __future__ import annotations

import html
import json
import logging
import os
import platform
import subprocess

import requests

from .models import parse_dt, utcnow
from .ranking import age_hours, fmt_age

log = logging.getLogger("jobpulse.notify")


def _row_age(row: dict, now) -> float:
    return age_hours(parse_dt(row.get("posted_at")), parse_dt(row.get("first_seen_at")), now)


def format_text(row: dict, now=None) -> str:
    """Plain-text alert used for the console and desktop notifications."""
    now = now or utcnow()
    where = row.get("location") or "location not stated"
    lines = [
        f"{row['title']} @ {row['company']}",
        f"{where} | posted {fmt_age(_row_age(row, now))} ago | fit {row.get('final_score')}/100",
    ]
    if row.get("llm_reason"):
        lines.append(row["llm_reason"])
    lines.append(row.get("url", ""))
    return "\n".join(lines)


def format_telegram(row: dict, now=None) -> str:
    now = now or utcnow()
    esc = html.escape
    where = row.get("location") or "location not stated"
    score_bits = f"kw {row.get('kw_score')}"
    if row.get("llm_score") is not None:
        score_bits = f"llm {row['llm_score']} · {score_bits}"
    parts = [
        f"🔥 <b>{esc(row['title'])}</b> — {esc(row['company'])}",
        f"📍 {esc(where)} · 🕒 posted {fmt_age(_row_age(row, now))} ago",
        f"Fit <b>{row.get('final_score')}/100</b> ({score_bits})",
    ]
    if row.get("llm_reason"):
        parts.append(f"<i>{esc(row['llm_reason'])}</i>")
    gaps = json.loads(row["llm_gaps"]) if row.get("llm_gaps") else []
    if gaps:
        parts.append("Gaps: " + esc(", ".join(gaps[:4])))
    if row.get("notes"):
        parts.append("⚠️ posting had hidden or instruction-like text (removed before scoring)")
    if row.get("url"):
        parts.append(f'<a href="{esc(row["url"], quote=True)}">Open posting</a>')
    return "\n".join(parts)


class Notifier:
    def __init__(self, cfg: dict | None = None):
        cfg = (cfg or {}).get("notify", {})
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        self.chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        self.use_telegram = bool(cfg.get("telegram", True) and self.token and self.chat_id)
        self.use_desktop = bool(cfg.get("desktop", True))

    # ---- channels --------------------------------------------------------------

    def telegram(self, html_text: str) -> bool:
        if not self.use_telegram:
            return False
        try:
            resp = requests.post(
                f"https://api.telegram.org/bot{self.token}/sendMessage",
                json={"chat_id": self.chat_id, "text": html_text, "parse_mode": "HTML",
                      "disable_web_page_preview": True},
                timeout=15,
            )
            ok = resp.ok and resp.json().get("ok", False)
            if not ok:
                log.warning("Telegram rejected the message: %s", resp.text[:200])
            return ok
        except (requests.RequestException, ValueError) as exc:
            log.warning("Telegram send failed: %s", exc)
            return False

    def desktop(self, title: str, body: str) -> bool:
        if not self.use_desktop:
            return False
        title, body = title[:60], body[:220]
        try:
            system = platform.system()
            if system == "Windows":
                esc = lambda s: s.replace("'", "''").replace("\n", " ")  # noqa: E731
                script = (
                    "Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
                    "$n = New-Object System.Windows.Forms.NotifyIcon; "
                    "$n.Icon = [System.Drawing.SystemIcons]::Information; "
                    f"$n.BalloonTipTitle = '{esc(title)}'; $n.BalloonTipText = '{esc(body)}'; "
                    "$n.Visible = $true; $n.ShowBalloonTip(10000); Start-Sleep -Seconds 11; $n.Dispose()"
                )
                subprocess.Popen(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                return True
            if system == "Darwin":
                subprocess.Popen(["osascript", "-e", f'display notification "{body}" with title "{title}"'])
                return True
            subprocess.Popen(["notify-send", title, body])
            return True
        except (OSError, ValueError) as exc:
            log.debug("desktop notification unavailable: %s", exc)
            return False

    # ---- high level ------------------------------------------------------------

    def send(self, row, now=None) -> bool:
        """Deliver one alert to every enabled channel. The console always gets it."""
        row = dict(row)
        now = now or utcnow()
        print("\n" + "=" * 70 + "\nNEW MATCH\n" + format_text(row, now) + "\n" + "=" * 70)
        self.telegram(format_telegram(row, now))
        self.desktop(f"Job Pulse {row.get('final_score')}/100", f"{row['title']} @ {row['company']}")
        return True

    def send_text(self, text: str) -> None:
        print(text)
        self.telegram(html.escape(text))
        self.desktop("Job Pulse", text)

    def status(self) -> str:
        parts = ["telegram: " + ("configured" if self.use_telegram else "not configured (set .env)"),
                 "desktop: " + ("on" if self.use_desktop else "off")]
        return ", ".join(parts)
