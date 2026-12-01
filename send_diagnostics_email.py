#!/usr/bin/env python3
"""
send_diagnostics_email.py — Zero-Cost Black-Box Diagnostics Email Notifier
Sends output/run_diagnostics.md + YouTube scheduled link via Gmail SMTP (SSL 465).
Uses Python stdlib only (no new dependencies). Skips cleanly if secrets are not set.

Required GitHub Secrets (optional — workflow still succeeds without them):
  - NOTIFY_EMAIL       (your Gmail address, e.g. sajidpro2010@gmail.com)
  - GMAIL_APP_PASSWORD (16-character Google App Password, NOT your regular password)
"""

import json
import os
import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path

OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "output"))
HISTORY_FILE = Path(os.getenv("HISTORY_FILE", "history.json"))
NOTIFY_EMAIL = os.getenv("NOTIFY_EMAIL", "").strip()
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "").strip()


def build_diagnostics_email() -> EmailMessage:
    gate_path = OUTPUT_DIR / "publication_gate.json"
    diag_path = OUTPUT_DIR / "run_diagnostics.md"

    gate = {}
    if gate_path.exists():
        try:
            gate = json.loads(gate_path.read_text(encoding="utf-8"))
        except Exception:
            gate = {}

    title = str(gate.get("title") or "FBE Brief Run")
    vfmt = str(gate.get("video_format") or "Video")
    approved = gate.get("final_approval")
    status_tag = "APPROVED" if approved is True else ("BLOCKED" if approved is False else "FAILED")

    yt_line = "YouTube Link: Not uploaded (blocked, private study, or skipped)."
    if HISTORY_FILE.exists():
        try:
            hist = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(hist, list) and hist:
                last = hist[-1]
                vid = str(last.get("youtube_video_id") or "").strip()
                pub = str(last.get("youtube_scheduled_publish_utc") or "").strip()
                if vid:
                    yt_line = f"YouTube Link: https://youtu.be/{vid}\nScheduled Public (UTC): {pub}"
        except Exception:
            pass

    diag_text = diag_path.read_text(encoding="utf-8") if diag_path.exists() else "No run_diagnostics.md generated (run failed before Gate stage)."
    run_url = ""
    repo = os.getenv("GITHUB_REPOSITORY", "")
    run_id = os.getenv("GITHUB_RUN_ID", "")
    if repo and run_id:
        run_url = f"\nGitHub Actions Run: https://github.com/{repo}/actions/runs/{run_id}\n"

    body = (
        f"FBE Brief Run Status: {status_tag}\n"
        f"Format: {vfmt}\n"
        f"Title: {title}\n"
        f"{yt_line}\n"
        f"{run_url}\n"
        f"--- BLACK-BOX DIAGNOSTICS ---\n"
        f"{diag_text}\n"
    )

    msg = EmailMessage()
    msg["Subject"] = f"[FBE Brief] {status_tag} ({vfmt}): {title[:55]}"
    msg["From"] = NOTIFY_EMAIL
    msg["To"] = NOTIFY_EMAIL
    msg.set_content(body)
    return msg


def main() -> int:
    if not (NOTIFY_EMAIL and GMAIL_APP_PASSWORD):
        print("[EMAIL] NOTIFY_EMAIL or GMAIL_APP_PASSWORD secret not set — skipping email notification.")
        return 0

    msg = build_diagnostics_email()
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
            smtp.login(NOTIFY_EMAIL, GMAIL_APP_PASSWORD.replace(" ", ""))
            smtp.send_message(msg)
        print(f"[EMAIL] Black-Box diagnostics email sent to {NOTIFY_EMAIL}.")
    except Exception as exc:
        print(f"[EMAIL] Warning: could not send diagnostics email ({exc}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
