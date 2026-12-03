#!/usr/bin/env python3
"""
quality_inspector.py — Automated Pre-Upload Video, Audio, Subtitle & Thumbnail Quality Inspection
Uses FFmpeg/FFprobe + Pillow (zero extra dependencies).
Outputs output/quality_report.json and blocks defective renders from YouTube upload.
"""

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image

try:
    from reliability_guard import atomic_write_json, log_event
except ImportError:
    def log_event(stage, level, msg, **kw): print(f"[{stage}] {level}: {msg}")
    def atomic_write_json(path, data, **kw): Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")


def _parse_ass_last_end_seconds(ass_text: str) -> float:
    max_s = 0.0
    for m in re.finditer(r"Dialogue:\s*\d+,[^,]+,(\d+):(\d+):(\d+)\.(\d+),", ass_text):
        h, mn, s, cs = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
        max_s = max(max_s, h * 3600 + mn * 60 + s + cs / 100.0)
    return max_s


def validate_srt_timestamps(srt_text: str, video_duration: float, tolerance_sec: float = 0.5) -> Dict[str, Any]:
    """Hard SRT validator checking cue presence, start < end, non-overlapping order, and end <= video_duration."""
    issues: List[str] = []
    cue_re = re.compile(r"(\d+):(\d+):(\d+),(\d+)\s*-->\s*(\d+):(\d+):(\d+),(\d+)")
    cues = []
    for m in cue_re.finditer(srt_text):
        sh, sm, ss, sms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
        eh, em, es, ems = int(m.group(5)), int(m.group(6)), int(m.group(7)), int(m.group(8))
        st = sh * 3600 + sm * 60 + ss + sms / 1000.0
        et = eh * 3600 + em * 60 + es + ems / 1000.0
        cues.append((st, et))

    if not cues:
        return {"passed": False, "cue_count": 0, "max_end_sec": 0.0, "issues": ["Long-form subtitles.srt has no valid timestamp cues."]}

    prev_end = -1.0
    invalid_order = 0
    overlaps = 0
    for st, et in cues:
        if st < 0 or et <= st:
            invalid_order += 1
        if prev_end >= 0 and st < prev_end - 0.02:
            overlaps += 1
        prev_end = max(prev_end, et)

    max_end = max(et for _, et in cues)
    if invalid_order:
        issues.append(f"SRT contains {invalid_order} invalid timestamp cue(s) where end <= start.")
    if overlaps:
        issues.append(f"SRT contains {overlaps} overlapping subtitle cue(s).")
    if video_duration > 0 and max_end > video_duration + tolerance_sec:
        issues.append(f"SRT final timestamp ({max_end:.2f}s) exceeds rendered video duration ({video_duration:.2f}s).")

    return {"passed": len(issues) == 0, "cue_count": len(cues), "max_end_sec": round(max_end, 3), "issues": issues}


def _parse_srt_last_end_seconds(srt_text: str) -> float:
    return validate_srt_timestamps(srt_text, 0.0)["max_end_sec"]


def inspect_thumbnail(thumb_path: Path, is_long_form: bool) -> Dict[str, Any]:
    """Verifies thumbnail exists, is valid JPEG, >= 10KB, and meets YouTube dimension rules."""
    issues: List[str] = []
    if not thumb_path.exists():
        return {"passed": False, "issues": ["thumbnail.jpg is missing."], "width": 0, "height": 0, "bytes": 0}
    size_bytes = thumb_path.stat().st_size
    if size_bytes < 10_000:
        issues.append(f"thumbnail.jpg too small ({size_bytes} bytes).")
    w, h = 0, 0
    try:
        with Image.open(thumb_path) as im:
            im.verify()
        with Image.open(thumb_path) as im:
            w, h = im.size
        if w < 640:
            issues.append(f"Thumbnail width {w}px is below YouTube 640px minimum.")
        if is_long_form and w < h:
            issues.append(f"Long-Form thumbnail should be landscape, got {w}x{h}.")
    except Exception as exc:
        issues.append(f"Corrupted thumbnail image: {exc}")
    return {"passed": len(issues) == 0, "issues": issues, "width": w, "height": h, "bytes": size_bytes}


def run_ffmpeg_media_checks(mp4_path: Path) -> Dict[str, Any]:
    """Runs FFmpeg volumedetect, silencedetect, and blackdetect on the rendered MP4."""
    result: Dict[str, Any] = {
        "mean_volume_db": None,
        "max_volume_db": None,
        "max_silence_sec": 0.0,
        "max_black_sec": 0.0,
        "probe_ok": False,
        "duration": 0.0,
        "width": 0,
        "height": 0,
        "has_video": False,
        "has_audio": False,
    }
    if not mp4_path.exists() or mp4_path.stat().st_size < 10_000:
        return result

    try:
        probe = json.loads(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4_path)],
                text=True,
                timeout=30,
            )
        )
        vs = [s for s in probe.get("streams", []) if s.get("codec_type") == "video"]
        as_ = [s for s in probe.get("streams", []) if s.get("codec_type") == "audio"]
        result["probe_ok"] = True
        result["has_video"] = bool(vs)
        result["has_audio"] = bool(as_)
        if vs:
            result["width"] = int(vs[0].get("width", 0))
            result["height"] = int(vs[0].get("height", 0))
        result["duration"] = float(probe.get("format", {}).get("duration", 0.0) or 0.0)
        v_dur = float(vs[0].get("duration", result["duration"]) or result["duration"]) if vs else 0.0
        a_dur = float(as_[0].get("duration", result["duration"]) or result["duration"]) if as_ else 0.0
        result["av_sync_delta_sec"] = round(abs(v_dur - a_dur), 3)
    except Exception as exc:
        log_event("QA_VIDEO", "ERROR", f"ffprobe failed: {exc}")
        return result

    # Audio loudness + long silence check
    if result["has_audio"]:
        try:
            proc = subprocess.run(
                [
                    "ffmpeg", "-v", "info", "-i", str(mp4_path),
                    "-af", "volumedetect,silencedetect=noise=-45dB:d=2.5",
                    "-f", "null", "-",
                ],
                capture_output=True, text=True, timeout=90,
            )
            stderr = proc.stderr or ""
            m_mean = re.search(r"mean_volume:\s*([-\d\.]+)\s*dB", stderr)
            m_max = re.search(r"max_volume:\s*([-\d\.]+)\s*dB", stderr)
            if m_mean:
                result["mean_volume_db"] = float(m_mean.group(1))
            if m_max:
                result["max_volume_db"] = float(m_max.group(1))
            silences = [float(x) for x in re.findall(r"silence_duration:\s*([\d\.]+)", stderr)]
            if silences:
                result["max_silence_sec"] = max(silences)
        except Exception as exc:
            log_event("QA_VIDEO", "WARN", f"Audio check skipped: {exc}")

    # Black-screen detection
    try:
        proc_b = subprocess.run(
            ["ffmpeg", "-v", "info", "-i", str(mp4_path), "-vf", "blackdetect=d=1.5:pic_th=0.98:pix_th=0.03", "-an", "-f", "null", "-"],
            capture_output=True, text=True, timeout=90,
        )
        blacks = [float(x) for x in re.findall(r"black_duration:\s*([\d\.]+)", proc_b.stderr or "")]
        if blacks:
            result["max_black_sec"] = max(blacks)
    except Exception as exc:
        log_event("QA_VIDEO", "WARN", f"Blackdetect skipped: {exc}")

    return result


def inspect_video_package(
    *,
    output_mp4: Path,
    thumb_path: Path,
    ass_path: Optional[Path],
    srt_path: Optional[Path],
    expected_width: int,
    expected_height: int,
    is_long_form: bool,
    credits: List[str],
    output_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Full automated QA gate covering video, audio, subtitles, thumbnail, and visual diversity."""
    critical: List[str] = []
    warnings: List[str] = []

    media = run_ffmpeg_media_checks(output_mp4)
    if not media["probe_ok"]:
        critical.append("Output MP4 missing, unreadable, or corrupted.")
    else:
        if not media["has_video"] or (media["width"], media["height"]) != (expected_width, expected_height):
            critical.append(f"Resolution mismatch: got {media['width']}x{media['height']}, expected {expected_width}x{expected_height}.")
        if not media["has_audio"]:
            critical.append("Missing audio track in MP4.")
        if media["mean_volume_db"] is not None and media["mean_volume_db"] < -45.0:
            critical.append(f"Audio is near-silent (mean_volume={media['mean_volume_db']} dB).")
        if media["max_silence_sec"] > 4.5:
            warnings.append(f"Long silence gap detected ({media['max_silence_sec']:.1f}s).")
        if media.get("av_sync_delta_sec", 0.0) > 2.5:
            critical.append(f"Audio/Video duration desync detected ({media['av_sync_delta_sec']:.2f}s drift).")
        if media["max_black_sec"] > 2.5:
            critical.append(f"Extended black-screen segment detected ({media['max_black_sec']:.1f}s).")
        min_dur = float(os.getenv("LONG_MIN_DURATION_SEC", "300")) if is_long_form else float(os.getenv("SHORT_MIN_DURATION_SEC", "38"))
        max_dur = float(os.getenv("LONG_MAX_DURATION_SEC", "720")) if is_long_form else float(os.getenv("SHORT_MAX_DURATION_SEC", "65"))
        if media["duration"] < min_dur or media["duration"] > max_dur:
            critical.append(f"Duration {media['duration']:.1f}s outside required tolerance ({min_dur:.0f}-{max_dur:.0f}s).")

    # Subtitle positioning & sync
    sub_ok = True
    if is_long_form:
        if not srt_path or not srt_path.exists():
            critical.append("Long-form subtitles.srt missing.")
            sub_ok = False
        else:
            srt_txt = srt_path.read_text(encoding="utf-8")
            srt_val = validate_srt_timestamps(srt_txt, media["duration"])
            if not srt_val["passed"]:
                critical.extend(srt_val["issues"])
                sub_ok = False
    else:
        if not ass_path or not ass_path.exists():
            critical.append("Shorts captions.ass missing.")
            sub_ok = False
        else:
            ass_txt = ass_path.read_text(encoding="utf-8")
            if "Dialogue:" not in ass_txt:
                critical.append("Shorts captions.ass has no Dialogue cues.")
                sub_ok = False
            m_mv = re.search(r"Style:\s*Shorts,[^,]+,\d+,[^,]*,[^,]*,[^,]*,[^,]*,[-\d]+,[-\d]+,[-\d]+,[-\d]+,[\d\.]+,[\d\.]+,[\d\.]+,[\d\.]+,\d+,[\d\.]+,[\d\.]+,\d+,\d+,\d+,(\d+),", ass_txt)
            if m_mv and int(m_mv.group(1)) < 560:
                warnings.append(f"Shorts MarginV ({m_mv.group(1)}) may overlap bottom YouTube UI.")
            if media["duration"] > 0 and _parse_ass_last_end_seconds(ass_txt) > media["duration"] + 2.5:
                warnings.append("ASS caption timestamps exceed video duration.")

    # Thumbnail check
    thumb = inspect_thumbnail(thumb_path, is_long_form)
    if not thumb["passed"]:
        critical.extend(thumb["issues"])

    # Visual diversity check
    unique_credits = len(set(credits or []))
    if credits and unique_credits < min(2, len(credits)):
        warnings.append("Low visual asset diversity (repeated stock footage).")

    approved = len(critical) == 0
    report = {
        "inspected_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "approved": approved,
        "critical_failures": critical,
        "warnings": warnings,
        "media": media,
        "subtitle_ok": sub_ok,
        "thumbnail": thumb,
        "unique_visual_credits": unique_credits,
    }
    if output_dir is not None:
        atomic_write_json(output_dir / "quality_report.json", report, keep_backup=False)
    log_event("QA_VIDEO", "INFO" if approved else "ERROR", f"Video QA approved={approved}", critical=len(critical), warnings=len(warnings))
    return report
