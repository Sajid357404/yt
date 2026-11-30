#!/usr/bin/env python3
"""
Zero-Dependency YouTube Data API v3 Auto-Uploader (Scheduled +2 Hours)
Uses pure `requests` with OAuth 2.0 refresh token stored in GitHub Secrets:
  - YOUTUBE_CLIENT_ID
  - YOUTUBE_CLIENT_SECRET
  - YOUTUBE_REFRESH_TOKEN

Features:
  - Resumable upload to YouTube Data API v3 (`videos.insert`)
  - Parses title, description, tags, and category from output/youtube_upload_package.md
  - Schedules automatic public release 2 hours after upload (`privacyStatus: private` + `publishAt`)
  - Skips automatically for private `[STUDY_BOOK]` videos or when `AUTO_UPLOAD=false`
  - Writes the real YouTube `video_id` back into `history.json` for analytics tracking
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Optional

import requests

try:
    from reliability_guard import atomic_write_json, is_already_uploaded, log_event, request_with_retry, safe_load_json, update_system_health_report
    from youtube_analytics import collect_channel_analytics
    HAS_GUARD = True
except ImportError:
    HAS_GUARD = False

OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "output"))
HISTORY_FILE = Path(os.getenv("HISTORY_FILE", "history.json"))
AUTO_UPLOAD = os.getenv("AUTO_UPLOAD", "true").strip().lower() == "true"
CUSTOM_INPUT = os.getenv("CUSTOM_INPUT", "").strip()
SCHEDULE_DELAY_HOURS = float(os.getenv("SCHEDULE_DELAY_HOURS", "2"))

CLIENT_ID = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
REFRESH_TOKEN = os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip()

CATEGORY_IDS = {
    "education": "27",
    "howto & style": "26",
    "news & politics": "25",
    "science & technology": "28",
    "people & blogs": "22",
}


def parse_upload_package(md_path: Path) -> Dict[str, object]:
    text = md_path.read_text(encoding="utf-8")

    def section(letter: str) -> str:
        m = re.search(rf"## {letter}\.[^\n]*\n([\s\S]*?)(?=\n## [A-I]\.|$)", text)
        return m.group(1).strip() if m else ""

    title = section("A").splitlines()[0].strip()[:95] if section("A") else "Finance Explained Simply"
    raw_desc = section("B")
    # Strip Markdown bold/italic syntax since YouTube descriptions are plain text
    description = re.sub(r"\*\*(.+?)\*\*", r"\1", raw_desc)
    description = re.sub(r"\*(.+?)\*", r"\1", description).strip()[:4800]
    tags_raw = section("C")
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()][:15]
    cat_name = section("E").strip().lower()
    category_id = CATEGORY_IDS.get(cat_name, "27")

    return {
        "title": title,
        "description": description,
        "tags": tags,
        "category_id": category_id,
    }


def get_access_token() -> str:
    resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "refresh_token": REFRESH_TOKEN,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"OAuth token refresh failed ({resp.status_code}): {resp.text[:250]}")
    return resp.json()["access_token"]


def resumable_upload_video(access_token: str, video_path: Path, meta: Dict[str, object], publish_at_iso: str) -> str:
    file_size = video_path.stat().st_size
    body = {
        "snippet": {
            "title": meta["title"],
            "description": meta["description"],
            "tags": meta["tags"],
            "categoryId": meta["category_id"],
            "defaultLanguage": "en",
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_at_iso,
            "selfDeclaredMadeForKids": False,
        },
    }

    init_resp = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos",
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(file_size),
            "X-Upload-Content-Type": "video/mp4",
        },
        json=body,
        timeout=30,
    )
    if init_resp.status_code not in (200, 201):
        raise RuntimeError(f"YouTube upload init failed ({init_resp.status_code}): {init_resp.text[:300]}")

    upload_url = init_resp.headers.get("Location")
    if not upload_url:
        raise RuntimeError("YouTube resumable upload did not return a Location header.")

    print(f"[YT] Uploading {video_path.name} ({file_size / (1024 * 1024):.2f} MB) scheduled for {publish_at_iso}...")
    with open(video_path, "rb") as vf:
        up_resp = requests.put(
            upload_url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Length": str(file_size),
                "Content-Type": "video/mp4",
            },
            data=vf,
            timeout=600,
        )

    if up_resp.status_code not in (200, 201):
        raise RuntimeError(f"YouTube video upload failed ({up_resp.status_code}): {up_resp.text[:300]}")

    video_id = up_resp.json()["id"]
    print(f"[YT] SUCCESS! Scheduled on YouTube: https://youtu.be/{video_id} (goes public at {publish_at_iso})")
    return video_id


def update_history_video_id(video_id: str, publish_at_iso: str) -> None:
    for path in (HISTORY_FILE, OUTPUT_DIR / "history.json"):
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list) and data:
                data[-1].setdefault("analytics", {})
                data[-1]["analytics"]["video_id"] = video_id
                data[-1]["analytics"]["published_at_utc"] = publish_at_iso
                path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception as exc:
            print(f"[YT] Warning: could not update {path}: {exc}")




def post_pending_comments(token: str, history_path: Path = HISTORY_FILE) -> None:
    """
    Posts the saved first comment (`pinned_comment`) on any recent video whose
    +2h scheduled `youtube_scheduled_publish_utc` has already passed (video is now public).
    Requires `https://www.googleapis.com/auth/youtube.force-ssl` scope; skips gracefully otherwise.
    """
    if not history_path.exists():
        return
    try:
        history = json.loads(history_path.read_text(encoding="utf-8"))
        if not isinstance(history, list):
            return
    except Exception:
        return

    now_utc = datetime.now(timezone.utc)
    changed = False
    for entry in history[-15:]:
        vid = str(entry.get("youtube_video_id") or "").strip()
        comment_text = str(entry.get("pinned_comment") or "").strip()
        pub_str = str(entry.get("youtube_scheduled_publish_utc") or "").strip()
        if not vid or not comment_text or entry.get("comment_posted") or not pub_str:
            continue
        try:
            pub_dt = datetime.strptime(pub_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except Exception:
            continue
        # Wait at least 5 minutes after scheduled publish time so video is live & public
        if now_utc < pub_dt + timedelta(minutes=5):
            continue

        try:
            resp = requests.post(
                "https://www.googleapis.com/youtube/v3/commentThreads",
                params={"part": "snippet"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={
                    "snippet": {
                        "videoId": vid,
                        "topLevelComment": {"snippet": {"textOriginal": comment_text[:2000]}},
                    }
                },
                timeout=20,
            )
            if resp.status_code in (200, 201):
                entry["comment_posted"] = True
                changed = True
                print(f"[YT] Auto-comment posted on https://youtu.be/{vid}")
            elif resp.status_code in (401, 403):
                print("[YT] Auto-comment skipped (add youtube.force-ssl scope to YOUTUBE_REFRESH_TOKEN to enable).")
                break
            else:
                print(f"[YT] Auto-comment note ({resp.status_code}) on {vid}: {resp.text[:140]}")
        except Exception as exc:
            print(f"[YT] Auto-comment warning on {vid}: {exc}")

    if changed:
        if HAS_GUARD:
            atomic_write_json(history_path, history, keep_backup=True)
        else:
            history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")


def main() -> int:
    if not AUTO_UPLOAD:
        print("[YT] AUTO_UPLOAD is disabled — skipping YouTube upload.")
        return 0

    if CUSTOM_INPUT.startswith("[STUDY_BOOK]"):
        print("[YT] Study Book video detected — skipping public YouTube channel upload.")
        return 0

    qa_block_file = OUTPUT_DIR / ".qa_blocked"
    if qa_block_file.exists():
        reason = qa_block_file.read_text(encoding="utf-8").strip()
        print(f"[YT] Publication Gate blocked upload ({reason}) — skipping YouTube scheduling.")
        return 0

    gate_file = OUTPUT_DIR / "publication_gate.json"
    if gate_file.exists():
        try:
            gate_data = json.loads(gate_file.read_text(encoding="utf-8"))
            if not gate_data.get("final_approval", False):
                print("[YT] publication_gate.json final_approval is False — skipping YouTube scheduling.")
                return 0
        except Exception as exc:
            print(f"[YT] Warning reading publication_gate.json: {exc}")

    if not (CLIENT_ID and CLIENT_SECRET and REFRESH_TOKEN):
        print("[YT] YouTube OAuth secrets not configured yet (YOUTUBE_CLIENT_ID / SECRET / REFRESH_TOKEN). Skipping upload.")
        return 0

    video_path: Optional[Path] = None
    for candidate in ("finance_video.mp4", "finance_short.mp4"):
        p = OUTPUT_DIR / candidate
        if p.exists():
            video_path = p
            break

    pkg_path = OUTPUT_DIR / "youtube_upload_package.md"
    if not video_path or not pkg_path.exists():
        raise RuntimeError("Missing rendered MP4 or youtube_upload_package.md in output/.")

    meta = parse_upload_package(pkg_path)
    if HAS_GUARD:
        dup = is_already_uploaded(HISTORY_FILE, meta["title"])
        if dup:
            log_event("YT_UPLOAD", "WARN", "Duplicate upload prevented — already in history.json", video_id=dup.get("youtube_video_id"), title=meta["title"])
            return 0
    publish_dt = datetime.now(timezone.utc) + timedelta(hours=SCHEDULE_DELAY_HOURS)
    publish_at_iso = publish_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    token = get_access_token()
    video_id = resumable_upload_video(token, video_path, meta, publish_at_iso)
    thumb_path = OUTPUT_DIR / "thumbnail.jpg"
    if thumb_path.exists():
        try:
            tr = requests.post(
                "https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                params={"videoId": video_id},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"},
                data=thumb_path.read_bytes(),
                timeout=30,
            )
            if tr.status_code in (200, 201):
                print(f"[YT] Custom AI thumbnail applied to {video_id}!")
            else:
                print(f"[YT] Note: thumbnail upload skipped ({tr.status_code}) — verify phone in YouTube Studio -> Feature eligibility to enable custom thumbnails.")
        except Exception as exc:
            print(f"[YT] Thumbnail upload warning: {exc}")
    update_history_video_id(video_id, publish_at_iso)
    post_pending_comments(token, HISTORY_FILE)

    if HAS_GUARD:
        try:
            collect_channel_analytics(HISTORY_FILE, Path("analytics_history.json"))
        except Exception as exc:
            log_event("ANALYTICS", "WARN", f"Post-upload analytics collection skipped: {exc}")

    gh_sum = os.getenv("GITHUB_STEP_SUMMARY")
    if gh_sum:
        with open(gh_sum, "a", encoding="utf-8") as f:
            f.write(f"\n### 📺 Auto-Scheduled on YouTube\n")
            f.write(f"- **Link:** https://youtu.be/{video_id}\n")
            f.write(f"- **Goes Public At:** `{publish_at_iso}` (2 hours from upload)\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
