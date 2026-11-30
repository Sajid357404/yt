#!/usr/bin/env python3
"""
reliability_guard.py — Production Reliability, Self-Recovery, Atomic State & Health Reporting
Zero external dependencies beyond Python stdlib + requests.
"""

import json
import os
import random
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests


def log_event(stage: str, level: str, message: str, **fields: Any) -> None:
    """Structured single-line logger safe for GitHub Actions logs (never prints secrets)."""
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload = {"ts": ts, "stage": stage, "level": level.upper(), "msg": message}
    if fields:
        payload.update(fields)
    print(f"[{stage}] {level.upper()}: {message}" + (f" | {json.dumps(fields, default=str)}" if fields else ""))


def check_required_env(required: List[str], optional: Optional[List[str]] = None) -> Dict[str, Any]:
    """Detect missing environment variables without ever exposing their values."""
    missing_req = [k for k in required if not os.getenv(k, "").strip()]
    missing_opt = [k for k in (optional or []) if not os.getenv(k, "").strip()]
    return {
        "ok": len(missing_req) == 0,
        "missing_required": missing_req,
        "missing_optional": missing_opt,
    }


def request_with_retry(
    method: str,
    url: str,
    *,
    max_retries: int = 3,
    base_delay: float = 1.5,
    timeout: int = 30,
    retry_statuses: tuple = (429, 500, 502, 503, 504),
    **kwargs: Any,
) -> requests.Response:
    """
    HTTP request wrapper with exponential backoff, jitter, Retry-After support,
    and explicit auth-failure detection (never retries 401/403 blindly).
    """
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        try:
            resp = requests.request(method, url, timeout=timeout, **kwargs)
            if resp.status_code in (401, 403):
                log_event("HTTP", "ERROR", f"Authentication/permission error {resp.status_code}", url=url.split("?")[0])
                return resp
            if resp.status_code not in retry_statuses or attempt == max_retries:
                return resp
            retry_after = resp.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                delay = min(30.0, float(retry_after))
            else:
                delay = min(30.0, base_delay * (2 ** attempt) + random.uniform(0.1, 0.6))
            log_event("HTTP", "WARN", f"HTTP {resp.status_code}, retrying in {delay:.1f}s", attempt=attempt + 1)
            time.sleep(delay)
        except (requests.Timeout, requests.ConnectionError, requests.RequestException) as exc:
            last_exc = exc
            if attempt == max_retries:
                raise
            delay = min(30.0, base_delay * (2 ** attempt) + random.uniform(0.1, 0.6))
            log_event("HTTP", "WARN", f"Request error ({type(exc).__name__}), retrying in {delay:.1f}s", attempt=attempt + 1)
            time.sleep(delay)
    if last_exc:
        raise last_exc
    raise RuntimeError("request_with_retry exhausted without response")


def safe_load_json(path: Path, default: Any) -> Any:
    """Loads JSON safely, recovering from .bak if primary file is corrupted."""
    bak = path.with_suffix(path.suffix + ".bak")
    for candidate in (path, bak):
        if candidate.exists():
            try:
                raw = candidate.read_text(encoding="utf-8").strip()
                if not raw:
                    continue
                return json.loads(raw)
            except Exception as exc:
                log_event("STATE", "WARN", f"Corrupted JSON in {candidate.name}: {exc}")
    return default


def atomic_write_json(path: Path, data: Any, *, keep_backup: bool = True) -> None:
    """Atomic JSON write using temp file + os.replace so interrupted runs never corrupt history.json."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if keep_backup and path.exists():
        try:
            bak = path.with_suffix(path.suffix + ".bak")
            bak.write_bytes(path.read_bytes())
        except Exception:
            pass
    serialized = json.dumps(data, indent=2, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(serialized)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def is_already_uploaded(history_path: Path, title: str, topic_key: str = "") -> Optional[dict]:
    """Duplicate-upload prevention: checks if this exact title or topic_key already has a youtube_video_id."""
    history = safe_load_json(history_path, [])
    if not isinstance(history, list):
        return None
    norm_title = " ".join(title.lower().split())
    for item in reversed(history):
        vid = str(item.get("youtube_video_id") or "").strip()
        if not vid:
            continue
        item_title = " ".join(str(item.get("title") or "").lower().split())
        if item_title and item_title == norm_title:
            return item
        if topic_key and item.get("topic_key") == topic_key:
            return item
    return None


def update_system_health_report(
    output_dir: Path,
    *,
    stage_results: Dict[str, Any],
    video_format: str,
    title: str,
    qa_approved: bool,
    uploaded_video_id: str = "",
    scheduled_at: str = "",
    retries: int = 0,
    error: str = "",
) -> Path:
    """Writes output/system_health_report.json summarizing run health, QA, upload, and failures."""
    report = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "video_format": video_format,
        "title": title,
        "qa_approved": qa_approved,
        "uploaded_video_id": uploaded_video_id,
        "scheduled_publish_utc": scheduled_at,
        "retry_attempts": retries,
        "error": error,
        "stages": stage_results,
        "status": "HEALTHY" if (not error and qa_approved) else ("BLOCKED" if not qa_approved else "FAILED"),
    }
    out_path = output_dir / "system_health_report.json"
    atomic_write_json(out_path, report, keep_backup=False)
    return out_path
