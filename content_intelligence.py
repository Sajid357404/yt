#!/usr/bin/env python3
"""
content_intelligence.py — Data-Driven Content Feedback Loop
Analyzes real collected YouTube performance (`analytics_history.json`) with strict
minimum sample-size guardrails (>= 10 videos) before recommending topic/format shifts.
"""

from pathlib import Path
from typing import Any, Dict, List

from reliability_guard import safe_load_json

MIN_SAMPLE_SIZE = 10


def analyze_performance_and_recommend(
    analytics_path: Path = Path("analytics_history.json"),
) -> Dict[str, Any]:
    """
    Computes pillar, format, and storytelling performance from real channel data.
    Never makes risky changes when sample_size < MIN_SAMPLE_SIZE.
    """
    data = safe_load_json(analytics_path, {})
    records: List[dict] = data.get("records", []) if isinstance(data, dict) else []

    if len(records) < MIN_SAMPLE_SIZE:
        return {
            "sample_size": len(records),
            "confident": False,
            "reason": f"Need at least {MIN_SAMPLE_SIZE} tracked videos before adjusting strategy (currently {len(records)}).",
            "top_pillars": [],
            "weak_pillars": [],
            "prompt_guidance": "",
        }

    pillar_stats: Dict[str, List[float]] = {}
    format_stats: Dict[str, List[float]] = {}

    for r in records:
        views = float(r.get("views", 0) or 0)
        retention = float(r.get("avg_view_percentage", 0) or 0)
        score = views + retention * 5.0
        p = str(r.get("pillar") or "General").strip()
        f = str(r.get("story_format") or r.get("format") or "Standard").strip()
        pillar_stats.setdefault(p, []).append(score)
        format_stats.setdefault(f, []).append(score)

    pillar_avgs = sorted(
        ((p, sum(vals) / len(vals), len(vals)) for p, vals in pillar_stats.items() if len(vals) >= 2),
        key=lambda x: x[1],
        reverse=True,
    )
    format_avgs = sorted(
        ((f, sum(vals) / len(vals), len(vals)) for f, vals in format_stats.items() if len(vals) >= 2),
        key=lambda x: x[1],
        reverse=True,
    )

    top_pillars = [p for p, _, _ in pillar_avgs[:2]]
    weak_pillars = [p for p, _, _ in pillar_avgs[-1:]] if len(pillar_avgs) > 2 else []
    top_formats = [f for f, _, _ in format_avgs[:2]]

    guidance_parts = []
    if top_pillars:
        guidance_parts.append(f"Channel data shows strong viewer interest in: {', '.join(top_pillars)}.")
    if top_formats:
        guidance_parts.append(f"Best-retaining narrative styles so far: {', '.join(top_formats)}.")

    return {
        "sample_size": len(records),
        "confident": True,
        "top_pillars": top_pillars,
        "weak_pillars": weak_pillars,
        "top_formats": top_formats,
        "prompt_guidance": " ".join(guidance_parts),
    }
