#!/usr/bin/env python3
"""
youtube_analytics.py — YouTube Data & Analytics Collector
Collects channel video metrics using existing OAuth credentials:
  1. YouTube Data API v3 `videos.list` (views, likes, comments) — works with existing upload OAuth scope.
  2. YouTube Analytics API v2 `reports` (watch time, avg view duration, retention %, subs gained)
     when `https://www.googleapis.com/auth/yt-analytics.readonly` scope is authorized.
Never invents metrics; gracefully skips Analytics API if scope is not yet granted.
"""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from reliability_guard import atomic_write_json, log_event, request_with_retry, safe_load_json

CLIENT_ID = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
REFRESH_TOKEN = os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip()


def _refresh_access_token() -> Optional[str]:
    if not (CLIENT_ID and CLIENT_SECRET and REFRESH_TOKEN):
        return None
    try:
        r = request_with_retry(
            "POST",
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "refresh_token": REFRESH_TOKEN,
                "grant_type": "refresh_token",
            },
            timeout=20,
        )
        if r.status_code == 200:
            return r.json().get("access_token")
    except Exception as exc:
        log_event("ANALYTICS", "WARN", f"Token refresh failed: {exc}")
    return None


def collect_channel_analytics(
    history_path: Path = Path("history.json"),
    analytics_path: Path = Path("analytics_history.json"),
    max_videos: int = 30,
) -> Dict[str, Any]:
    """Collects real performance metrics for previously uploaded FBE Brief videos."""
    history = safe_load_json(history_path, [])
    uploaded = [h for h in history if str(h.get("youtube_video_id") or "").strip()]
    if not uploaded:
        return {"ok": True, "videos_checked": 0, "analytics_api_enabled": False, "records": []}

    token = _refresh_access_token()
    if not token:
        return {"ok": False, "reason": "Missing or invalid YouTube OAuth credentials.", "videos_checked": 0, "records": []}

    recent = uploaded[-max_videos:]
    id_map = {str(h["youtube_video_id"]).strip(): h for h in recent}
    vid_ids = list(id_map.keys())
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Public & Studio basic stats via videos.list (batch up to 50)
    records_by_id: Dict[str, Dict[str, Any]] = {}
    try:
        r = request_with_retry(
            "GET",
            "https://www.googleapis.com/youtube/v3/videos",
            headers=headers,
            params={"part": "statistics,snippet,status", "id": ",".join(vid_ids)},
            timeout=25,
        )
        if r.status_code == 200:
            for item in r.json().get("items", []):
                vid = item["id"]
                stats = item.get("statistics", {})
                hist_entry = id_map.get(vid, {})
                records_by_id[vid] = {
                    "youtube_video_id": vid,
                    "title": hist_entry.get("title") or item.get("snippet", {}).get("title", ""),
                    "pillar": hist_entry.get("pillar", ""),
                    "format": hist_entry.get("format", ""),
                    "story_format": hist_entry.get("story_format", ""),
                    "duration_sec": hist_entry.get("duration_sec", 0),
                    "published_at": item.get("snippet", {}).get("publishedAt", ""),
                    "views": int(stats.get("viewCount", 0) or 0),
                    "likes": int(stats.get("likeCount", 0) or 0),
                    "comments": int(stats.get("commentCount", 0) or 0),
                }
    except Exception as exc:
        log_event("ANALYTICS", "WARN", f"videos.list failed: {exc}")

    # 2. Optional YouTube Analytics API v2 (requires yt-analytics.readonly scope)
    analytics_api_enabled = False
    end_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    start_date = (datetime.now(timezone.utc) - timedelta(days=90)).strftime("%Y-%m-%d")
    try:
        ar = request_with_retry(
            "GET",
            "https://youtubeanalytics.googleapis.com/v2/reports",
            headers=headers,
            params={
                "ids": "channel==MINE",
                "startDate": start_date,
                "endDate": end_date,
                "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained",
                "dimensions": "video",
                "filters": f"video=={','.join(vid_ids)}",
                "maxResults": max_videos,
            },
            timeout=25,
        )
        if ar.status_code == 200:
            analytics_api_enabled = True
            cols = [c.get("name") for c in ar.json().get("columnHeaders", [])]
            for row in ar.json().get("rows", []):
                rmap = dict(zip(cols, row))
                vid = str(rmap.get("video", ""))
                if vid in records_by_id:
                    records_by_id[vid].update({
                        "views": int(rmap.get("views", records_by_id[vid]["views"])),
                        "watch_time_minutes": float(rmap.get("estimatedMinutesWatched", 0.0)),
                        "avg_view_duration_sec": float(rmap.get("averageViewDuration", 0.0)),
                        "avg_view_percentage": float(rmap.get("averageViewPercentage", 0.0)),
                        "subscribers_gained": int(rmap.get("subscribersGained", 0)),
                    })
        elif ar.status_code in (401, 403):
            log_event("ANALYTICS", "INFO", "yt-analytics.readonly scope not yet authorized; using videos.list stats only.")
    except Exception as exc:
        log_event("ANALYTICS", "WARN", f"YouTube Analytics API probe skipped: {exc}")

    snapshot = {
        "collected_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "analytics_api_enabled": analytics_api_enabled,
        "videos_checked": len(records_by_id),
        "records": list(records_by_id.values()),
    }
    atomic_write_json(analytics_path, snapshot, keep_backup=True)
    return snapshot
