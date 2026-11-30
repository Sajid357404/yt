#!/usr/bin/env python3
"""
storytelling_engine.py — Originality, Anti-Repetition & Narrative Diversity Engine
Prevents consecutive videos from reusing identical hooks, story formats, or conclusions.
"""

import random
import re
from typing import Dict, List


NARRATIVE_ARCHETYPES: List[Dict[str, str]] = [
    {
        "name": "Micro-History Mystery",
        "hook_rule": "Open with a specific date, place, or forgotten historical event from the research.",
        "arc": "Event -> Hidden Incentive -> Systemic Domino Effect -> Modern Lesson",
    },
    {
        "name": "Contrarian Math Breakdown",
        "hook_rule": "Open by challenging a common money assumption using one concrete calculation.",
        "arc": "Common Myth -> Step-by-Step Math -> Why People Miss It -> Practical Rule",
    },
    {
        "name": "Follow-the-Money Chain",
        "hook_rule": "Open by tracing where one dollar actually flows behind the scenes.",
        "arc": "Consumer Action -> Middlemen & Fees -> Balance Sheet Reality -> Smarter Alternative",
    },
    {
        "name": "Case-Study Autopsy",
        "hook_rule": "Open at the exact turning point where a strategy or company broke down or succeeded.",
        "arc": "Peak Moment -> Structural Flaw or Edge -> Trigger -> Enduring Principle",
    },
    {
        "name": "Everyday Paradox",
        "hook_rule": "Open with a relatable everyday paradox viewers experience with prices, salaries, or debt.",
        "arc": "Relatable Paradox -> Economic Mechanism -> Real-World Data -> Clear Takeaway",
    },
]


def pick_fresh_archetype(history: List[dict]) -> Dict[str, str]:
    """Selects a storytelling archetype not used in the last 2 videos in history.json."""
    recent_formats = {
        str(h.get("story_format", "")).strip()
        for h in (history[-2:] if history else [])
    }
    candidates = [a for a in NARRATIVE_ARCHETYPES if a["name"] not in recent_formats]
    return random.choice(candidates or NARRATIVE_ARCHETYPES)


def get_recent_openings(history: List[dict], limit: int = 8) -> List[str]:
    """Extracts recent titles/openings so the scriptwriter avoids repeating patterns."""
    out = []
    for h in reversed(history[-limit:]):
        t = str(h.get("title", "")).strip()
        if t:
            out.append(t)
    return out


def check_script_originality(script: dict, history: List[dict]) -> Dict[str, object]:
    """Checks for banned AI slop phrases and excessive opening similarity with recent runs."""
    banned = (
        "in today's fast-paced world", "let's dive in", "buckle up", "wait until the end",
        "most people don't realize", "here's the secret", "game-changer", "unlock the power",
        "hey guys welcome back", "at the end of the day",
    )
    scenes = script.get("scenes", [])
    full_text = " ".join(str(s.get("narration_segment", "")) for s in scenes).lower()
    hits = [b for b in banned if b in full_text]

    first_line = str(scenes[0].get("narration_segment", "")).strip().lower() if scenes else ""
    first_words = set(re.findall(r"[a-z]+", first_line)[:10])
    repeated_hook = False
    for prev in history[-5:]:
        prev_words = set(re.findall(r"[a-z]+", str(prev.get("hook", "")).lower())[:10])
        if first_words and prev_words and len(first_words & prev_words) / max(1, len(first_words)) >= 0.70:
            repeated_hook = True
            break

    # Check if any full sentence (>= 45 chars) repeats verbatim from recent 10 videos
    new_sents = {s.strip().lower() for s in re.split(r"(?<=[.!?])\s+", full_text) if len(s.strip()) >= 45}
    repeated_sents = []
    for prev in history[-10:]:
        prev_txt = str(prev.get("script", "")).lower()
        for ns in new_sents:
            if ns in prev_txt and ns not in repeated_sents:
                repeated_sents.append(ns)

    return {
        "passed": len(hits) == 0 and not repeated_hook and len(repeated_sents) < 2,
        "banned_cliches_found": hits,
        "repeated_recent_hook": repeated_hook,
        "repeated_sentences_count": len(repeated_sents),
    }
