#!/usr/bin/env python3
"""
Zero-Cost Auto-Research YouTube Shorts Pipeline (v5 — Pro Visuals & Clean Captions)
- ~1-minute length (55-60s), auto-researches live finance news or classic finance books
- Never repeats topics (history.json)
- Strict caption wrapping (never clips outside 1080x1920 frame!)
- Clean boilerplate filtering (never grabs website nav/menu junk!)
- Real HD stock video B-roll via optional free Pixabay API key (PIXABAY_API_KEY)
  OR 5 varied editorial publication layouts (Hook Cover, Bar Chart, Stat Card,
  Split Takeaway, Closing Card) when running with 0 API keys
- Subtle copyright-free ambient background underscore mixed under the voiceover
- Outputs exact video title slug for GitHub Actions Summary & Artifact name
"""

import asyncio
import html
import json
import math
import os
import random
import re
import struct
import subprocess
import sys
import tempfile
import textwrap
import wave
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import edge_tts
import requests
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
RESEARCH_MODE = os.getenv("RESEARCH_MODE", "Live Finance News (Auto)").strip()
CUSTOM_INPUT = os.getenv("CUSTOM_INPUT", "").strip()
VOICE_RAW = os.getenv("SHORT_VOICE", "en-US-AndrewNeural").strip()
VOICE = VOICE_RAW.split()[0]
CHANNEL_NAME = os.getenv("CHANNEL_NAME", "").strip()
ADD_BG_MUSIC = os.getenv("ADD_BG_MUSIC", "true").strip().lower() == "true"

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "").strip()

OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "output"))
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_FILE = Path(os.getenv("HISTORY_FILE", "history.json"))

VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS = 30

FINANCE_RSS_FEEDS = [
    ("CNBC Personal Finance", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=21324812"),
    ("CNBC Business", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10001147"),
    ("Google News Personal Finance", "https://news.google.com/rss/search?q=personal+finance+OR+investing+tips+OR+money+habits&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Business Strategy", "https://news.google.com/rss/search?q=how+company+makes+money+OR+business+strategy+earnings&hl=en-US&gl=US&ceid=US:en"),
]

# Filter out website nav/footer junk from scraped HTML paragraphs
BOILERPLATE_PHRASES = (
    "livestream", "skip navigation", "sign in", "subscribe", "cnbc pro",
    "investing club", "make it select", "watchlist", "cookie", "privacy policy",
    "terms of service", "all rights reserved", "advertisement", "newsletter",
    "got a confidential news tip", "get this delivered to your inbox",
    "menu", "follow us", "click here", "read more", "log in",
)

FINANCE_BOOK_LESSONS = [
    ("The Psychology of Money by Morgan Housel", "Why wealth is what you do NOT see — the difference between looking rich and being wealthy"),
    ("The Psychology of Money by Morgan Housel", "The power of compounding and why staying in the game beats chasing high returns"),
    ("The Psychology of Money by Morgan Housel", "Why room for error is the most underrated rule in personal finance"),
    ("The Intelligent Investor by Benjamin Graham", "Mr. Market explained — how to treat stock market mood swings like a business owner"),
    ("The Intelligent Investor by Benjamin Graham", "Margin of safety — why overpaying for a great company can still be a bad investment"),
    ("The Simple Path to Wealth by JL Collins", "Why low-cost index funds beat most active stock pickers over the long run"),
    ("The Simple Path to Wealth by JL Collins", "How financial runway buys freedom long before retirement"),
    ("I Will Teach You to Be Rich by Ramit Sethi", "Conscious spending — cut ruthlessly on what you do not care about, spend freely on what you love"),
    ("I Will Teach You to Be Rich by Ramit Sethi", "Why automating your bills and investments beats relying on willpower"),
    ("The Millionaire Next Door by Thomas J. Stanley", "Why most everyday millionaires drive ordinary cars and live below their means"),
    ("The Millionaire Next Door by Thomas J. Stanley", "Offensive income vs defensive spending — why high earners still end up broke"),
    ("Rich Dad Poor Dad by Robert Kiyosaki", "The simple difference between an asset that puts money in your pocket and a liability"),
    ("Rich Dad Poor Dad by Robert Kiyosaki", "Pay yourself first — why saving only what is left over never works"),
    ("Your Money or Your Life by Vicki Robin", "Calculating your real hourly wage — how much life energy a purchase actually costs"),
    ("The Little Book of Common Sense Investing by John C. Bogle", "How tiny 1 percent investment fees silently eat a huge chunk of your lifetime compounding"),
    ("Atomic Habits by James Clear", "How 1 percent daily money habits compound into massive financial results"),
    ("Zero to One by Peter Thiel", "Why competition shrinks profits and how great businesses build a moat"),
    ("The Richest Man in Babylon by George S. Clason", "The timeless rule of keeping at least 10 percent of everything you earn"),
    ("Thinking, Fast and Slow by Daniel Kahneman", "Loss aversion — why losing 100 dollars hurts twice as much as gaining 100 dollars feels good"),
    ("The Almanack of Naval Ravikant", "Specific knowledge and leverage — how modern wealth scales without trading time for money"),
    ("A Random Walk Down Wall Street by Burton Malkiel", "Why timing the market usually loses to time in the market"),
    ("Die With Zero by Bill Perkins", "Memory dividends — balancing saving for tomorrow with living today"),
    ("Shoe Dog by Phil Knight", "How Nike survived near-bankruptcy by solving cash-flow crunches early on"),
    ("The 4-Hour Workweek by Tim Ferriss", "Relative income vs absolute income — why earning more per hour beats working longer hours"),
]

SCENE_PALETTES = [
    {"bg_top": (11, 15, 25), "bg_bot": (19, 28, 46), "accent": (16, 185, 129)},  # Emerald
    {"bg_top": (17, 17, 24), "bg_bot": (32, 29, 44), "accent": (245, 158, 11)},  # Gold
    {"bg_top": (9, 18, 28),  "bg_bot": (15, 34, 52), "accent": (56, 189, 248)},  # Sky
    {"bg_top": (15, 20, 26), "bg_bot": (26, 36, 46), "accent": (244, 114, 182)}, # Rose
    {"bg_top": (12, 18, 22), "bg_bot": (20, 36, 38), "accent": (45, 212, 191)},  # Teal
    {"bg_top": (16, 16, 22), "bg_bot": (30, 32, 46), "accent": (167, 139, 250)}, # Violet
]


# ---------------------------------------------------------------------------
# History Tracker
# ---------------------------------------------------------------------------
def load_history() -> List[dict]:
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def save_history(history: List[dict], key: str, title: str, source: str) -> None:
    history.append(
        {
            "key": key,
            "title": title,
            "source": source,
            "date_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        }
    )
    HISTORY_FILE.write_text(json.dumps(history[-200:], indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Step 1: Clean Auto-Research (Zero Menu/Nav Junk)
# ---------------------------------------------------------------------------
def _clean_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<script.*?</script>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<nav.*?</nav>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<header.*?</header>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<footer.*?</footer>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _is_boilerplate(sentence: str) -> bool:
    low = sentence.lower()
    if len(sentence) < 45:
        return True
    return any(bad in low for bad in BOILERPLATE_PHRASES)


def fetch_article_excerpt(url: str, max_chars: int = 2400) -> str:
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; FinanceShortsBot/1.0)"},
            timeout=15,
        )
        if resp.status_code != 200:
            return ""
        # Strip nav/header/footer blocks before extracting <p> tags
        body = re.sub(r"<(nav|header|footer|aside|script|style)[^>]*>.*?</\1>", " ", resp.text, flags=re.S | re.I)
        paragraphs = re.findall(r"<p[^>]*>(.*?)</p>", body, flags=re.S | re.I)
        cleaned = [_clean_html(p) for p in paragraphs]
        useful = [p for p in cleaned if not _is_boilerplate(p)]
        return " ".join(useful)[:max_chars]
    except Exception:
        return ""


def research_fresh_material(history: List[dict]) -> dict:
    used_keys = {h.get("key", "").lower() for h in history}

    if CUSTOM_INPUT:
        if CUSTOM_INPUT.startswith(("http://", "https://")):
            print(f"[1/5] Reading custom article URL: {CUSTOM_INPUT}")
            excerpt = fetch_article_excerpt(CUSTOM_INPUT)
            return {
                "key": CUSTOM_INPUT,
                "pillar": "FINANCE RESEARCH",
                "source_label": CUSTOM_INPUT,
                "raw_title": f"Article breakdown: {CUSTOM_INPUT}",
                "raw_notes": excerpt or f"Explain the core financial lesson from {CUSTOM_INPUT}.",
            }
        print(f"[1/5] Researching custom topic/book: {CUSTOM_INPUT}")
        return {
            "key": f"custom:{CUSTOM_INPUT.lower()}",
            "pillar": "MONEY EXPLAINED",
            "source_label": f"Custom topic: {CUSTOM_INPUT}",
            "raw_title": CUSTOM_INPUT,
            "raw_notes": f"Create a well-grounded 1-minute educational breakdown about: {CUSTOM_INPUT}",
        }

    if "book" in RESEARCH_MODE.lower():
        print("[1/5] Picking a fresh classic finance book lesson...")
        unused = [
            (book, lesson)
            for book, lesson in FINANCE_BOOK_LESSONS
            if f"book:{book}:{lesson}".lower() not in used_keys
        ]
        pool = unused if unused else FINANCE_BOOK_LESSONS
        book, lesson = random.choice(pool)
        return {
            "key": f"book:{book}:{lesson}",
            "pillar": "FINANCE BOOKS",
            "source_label": book,
            "raw_title": f"{book} — {lesson}",
            "raw_notes": f"Book: {book}. Core concept to teach clearly in 60 seconds: {lesson}. Explain how it works with a simple everyday example.",
        }

    print("[1/5] Scanning live finance & business RSS feeds for a fresh article...")
    candidates = []
    feeds = list(FINANCE_RSS_FEEDS)
    random.shuffle(feeds)

    for source_name, feed_url in feeds:
        try:
            resp = requests.get(
                feed_url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; FinanceShortsBot/1.0)"},
                timeout=15,
            )
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.content)
            for item in root.findall(".//item")[:12]:
                title = _clean_html(item.findtext("title", ""))
                link = (item.findtext("link", "") or "").strip()
                desc = _clean_html(item.findtext("description", ""))
                if not title or len(title) < 20:
                    continue
                key = f"news:{title.lower()[:80]}"
                if key in used_keys:
                    continue
                candidates.append(
                    {"key": key, "source_name": source_name, "title": title, "link": link, "desc": desc}
                )
        except Exception as exc:
            print(f"      Skipped feed '{source_name}': {exc}")

    if candidates:
        pick = random.choice(candidates[:10])
        print(f"      Picked fresh article: {pick['title']} ({pick['source_name']})")
        excerpt = fetch_article_excerpt(pick["link"]) if pick["link"] else ""
        notes = f"Headline: {pick['title']}\nSummary: {pick['desc']}\nArticle details: {excerpt[:1800]}"
        return {
            "key": pick["key"],
            "pillar": "FINANCE NEWS",
            "source_label": f"{pick['source_name']} ({pick['link']})",
            "raw_title": pick["title"],
            "raw_notes": notes,
        }

    book, lesson = random.choice(FINANCE_BOOK_LESSONS)
    return {
        "key": f"book:{book}:{lesson}",
        "pillar": "FINANCE BOOKS",
        "source_label": book,
        "raw_title": f"{book} — {lesson}",
        "raw_notes": f"Book: {book}. Core concept: {lesson}.",
    }


# ---------------------------------------------------------------------------
# Step 2: 1-Minute Script via GitHub Models (with clean fallback)
# ---------------------------------------------------------------------------
def _extract_json_object(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.S)
        if not match:
            raise ValueError(f"No JSON object found in model output: {cleaned[:200]!r}")
        return json.loads(match.group(0))


def _fallback_script_from_research(research: dict) -> dict:
    print("      Using clean built-in fallback script builder.")
    clean_title = research["raw_title"].split(" - ")[0].strip()[:62]
    summary_match = re.search(r"Summary:\s*(.+)", research["raw_notes"])
    summary_line = summary_match.group(1).strip() if summary_match else ""
    if _is_boilerplate(summary_line):
        summary_line = ""

    scenes = [
        {
            "headline": clean_title[:40],
            "narration_segment": f"Here is a financial story worth paying attention to right now: {clean_title}.",
            "visual_query": "finance business",
            "layout": "cover",
        },
        {
            "headline": "What Actually Happened",
            "narration_segment": summary_line or f"Behind this headline is a classic money lesson that affects everyday earners, savers, and investors.",
            "visual_query": "stock market",
            "layout": "quote",
        },
        {
            "headline": "Follow The Cash Flow",
            "narration_segment": "Whenever a major money or business story breaks, look past the noise and ask one simple question: where is the cash flowing?",
            "visual_query": "money cash",
            "layout": "bars",
        },
        {
            "headline": "Risk vs. Safety Buffer",
            "narration_segment": "Both companies and households get into trouble the exact same way — stretching too far during good times without leaving room for error.",
            "visual_query": "calculator budget",
            "layout": "split",
        },
        {
            "headline": "Why Margins Matter",
            "narration_segment": "Keeping fixed expenses low and building a real cash reserve gives you options when markets or job conditions shift unexpectedly.",
            "visual_query": "savings jar",
            "layout": "bars",
        },
        {
            "headline": "The Practical Takeaway",
            "narration_segment": "You do not need to predict every headline to win with money. Focus on steady habits, low debt, and long-term patience.",
            "visual_query": "office laptop",
            "layout": "takeaway",
        },
    ]

    return {
        "pillar": research["pillar"],
        "topic": clean_title,
        "title": clean_title,
        "description": f"1-minute breakdown inspired by {research['source_label']}. Educational content only — not financial advice.",
        "hashtags": ["#PersonalFinance", "#BusinessNews", "#MoneyExplained", "#FinancialLiteracy", "#Shorts"],
        "scenes": scenes,
    }


def generate_one_minute_script(research: dict) -> dict:
    if not GITHUB_TOKEN:
        return _fallback_script_from_research(research)

    system_msg = (
        "You are an expert financial journalist and YouTube Shorts scriptwriter. "
        "Return ONLY a valid JSON object matching the schema."
    )

    user_msg = f"""
Turn the following real finance research into ONE original, high-retention 1-minute YouTube Short script (55 to 60 seconds spoken aloud = 145 to 165 words total).

SOURCE: {research["source_label"]}
PILLAR: {research["pillar"]}
RESEARCH NOTES:
{research["raw_notes"]}

STRICT RULES:
1. Total narration across all scenes MUST be between 145 and 165 words (~55-60 seconds).
2. Break the script into 7 to 9 punchy scenes (1 to 2 sentences per scene).
3. Start Scene 1 with a sharp curiosity hook (never "Hey guys" or "Welcome back").
4. Explain the core money/business insight clearly in simple American English with a concrete takeaway.
5. NEVER invent statistics, fake dollar figures, or fake quotes not in the research notes or basic math.
6. Educational context only — never personalized investment advice.
7. Each scene needs:
   - `headline`: 3 to 5 crisp words for the on-screen title card
   - `visual_query`: 2 simple visual words for stock video search (e.g. "credit card", "city skyline", "office meeting", "stock chart", "coffee shop")
   - `layout`: one of "cover", "bars", "quote", "split", "takeaway"

Return ONLY valid JSON:
{{
  "pillar": "{research["pillar"]}",
  "topic": "Short topic summary",
  "title": "Catchy YouTube Shorts title under 65 characters",
  "description": "2-3 sentence YouTube description mentioning the source and educational disclaimer.",
  "hashtags": ["#PersonalFinance", "#MoneyTips", "#BusinessNews", "#FinancialLiteracy", "#Shorts"],
  "scenes": [
    {{
      "headline": "3-5 word bold headline",
      "narration_segment": "Spoken narration for this scene.",
      "visual_query": "2 word visual keyword",
      "layout": "cover"
    }}
  ]
}}
""".strip()

    endpoints_and_models = [
        ("https://models.github.ai/inference/chat/completions", "openai/gpt-4o-mini"),
        ("https://models.github.ai/inference/chat/completions", "openai/gpt-4o"),
        ("https://models.inference.ai.azure.com/chat/completions", "gpt-4o-mini"),
    ]

    for url, model_id in endpoints_and_models:
        try:
            print(f"[2/5] Writing 1-minute script via GitHub Models ({model_id})...")
            resp = requests.post(
                url,
                headers={
                    "Authorization": f"Bearer {GITHUB_TOKEN}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model_id,
                    "messages": [
                        {"role": "system", "content": system_msg},
                        {"role": "user", "content": user_msg},
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.7,
                    "max_tokens": 1400,
                },
                timeout=60,
            )
            if resp.status_code != 200 or not resp.text.strip():
                print(f"      HTTP {resp.status_code} from {model_id}: {resp.text[:200]}")
                continue

            content = resp.json()["choices"][0]["message"]["content"]
            script = _extract_json_object(content)
            if not script.get("scenes"):
                raise ValueError("Model JSON had no scenes.")

            word_count = sum(len(s["narration_segment"].split()) for s in script["scenes"])
            print(f"      Generated {len(script['scenes'])} scenes | {word_count} words | Title: {script['title']}")
            return script
        except Exception as exc:
            print(f"      Model {model_id} failed ({exc}); trying next...")

    return _fallback_script_from_research(research)


# ---------------------------------------------------------------------------
# Step 3: Voiceover + Safe-Margin Wrapped Captions (Never Clips Frame!)
# ---------------------------------------------------------------------------
def _ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs >= 100:
        cs = 99
    return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"


def build_ass_subtitles(word_timings: List[dict], ass_path: Path, max_words: int = 3) -> None:
    """
    Build Shorts-style captions guaranteed to stay strictly inside 1080x1920 safe margins:
    - WrapStyle: 0 (smart auto-wrap)
    - Fontsize: 58 with 100px left/right margins
    - Max 3 words per cue AND explicit \\N wrap at 17 chars per line
    """
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VIDEO_WIDTH}
PlayResY: {VIDEO_HEIGHT}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Shorts,DejaVu Sans,58,&H00FFFFFF,&H0000FFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,5,2,2,100,100,360,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    chunks, current = [], []
    for item in word_timings:
        current.append(item)
        text = item["text"].strip()
        ends_sentence = bool(re.search(r"[.!?;:,]$", text))
        cur_chars = sum(len(w["text"].strip()) for w in current) + len(current)
        if len(current) >= max_words or cur_chars >= 22 or (ends_sentence and len(current) >= 2):
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)

    for chunk in chunks:
        start_s = chunk[0]["start"]
        end_s = max(chunk[-1]["end"], start_s + 0.25)
        raw_phrase = " ".join(w["text"].strip() for w in chunk).replace("{", "").replace("}", "").upper()
        wrapped = r"\N".join(textwrap.wrap(raw_phrase, width=17)[:2])
        lines.append(f"Dialogue: 0,{_ass_time(start_s)},{_ass_time(end_s)},Shorts,,0,0,0,,{wrapped}\n")

    ass_path.write_text("".join(lines), encoding="utf-8")


async def _synthesize_edge_tts(text: str, voice: str, audio_path: Path) -> List[dict]:
    communicate = edge_tts.Communicate(text=text, voice=voice, rate="+3%")
    word_timings = []
    with open(audio_path, "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                dur_s = chunk["duration"] / 10_000_000.0
                word_timings.append({"text": chunk["text"], "start": start_s, "end": start_s + dur_s})
    return word_timings


def get_media_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def generate_ambient_music_wav(duration: float, out_wav: Path) -> None:
    """Generate a subtle, warm, copyright-free ambient chord underscore (pure Python)."""
    sample_rate = 22050
    total_samples = int((duration + 0.5) * sample_rate)
    # Soft warm major-9th chord progression (C -> Am -> F -> G)
    chords = [
        (130.81, 164.81, 196.00, 246.94),
        (110.00, 130.81, 164.81, 196.00),
        (87.31,  130.81, 164.81, 174.61),
        (98.00,  146.83, 196.00, 246.94),
    ]
    chord_len = 4.0  # seconds per chord

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        chunk_size = 4096
        for start in range(0, total_samples, chunk_size):
            end = min(start + chunk_size, total_samples)
            buf = bytearray()
            for i in range(start, end):
                t = i / sample_rate
                chord = chords[int(t // chord_len) % len(chords)]
                # Gentle envelope per chord + fade in/out
                local_t = t % chord_len
                env = min(local_t / 0.4, 1.0) * min((chord_len - local_t) / 0.4, 1.0)
                fade = min(t / 1.0, 1.0) * min((duration - t) / 1.2, 1.0) if t < duration else 0.0
                val = sum(math.sin(2.0 * math.pi * f * t) for f in chord) / len(chord)
                sample = int(max(-1.0, min(1.0, val * env * max(0.0, fade) * 0.12)) * 32767)
                buf += struct.pack("<h", sample)
            wf.writeframes(buf)


def generate_voiceover(full_narration: str, work_dir: Path) -> tuple[Path, Path, float]:
    print(f"[3/5] Generating ~1-minute voiceover with edge-tts ({VOICE})...")
    audio_path = work_dir / "voiceover.mp3"
    ass_path = work_dir / "captions.ass"

    word_timings = asyncio.run(_synthesize_edge_tts(full_narration, VOICE, audio_path))
    duration = get_media_duration(audio_path)

    if not word_timings:
        words = full_narration.split()
        step = duration / max(len(words), 1)
        word_timings = [{"text": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(words)]

    build_ass_subtitles(word_timings, ass_path)
    print(f"      Audio duration: {duration:.2f}s | Caption words: {len(word_timings)}")
    return audio_path, ass_path, duration


# ---------------------------------------------------------------------------
# Step 4: Upgraded Visuals (Pixabay HD B-Roll OR 5 Varied Editorial Layouts)
# ---------------------------------------------------------------------------
def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
        if bold
        else ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
    )
    for fp in candidates:
        if Path(fp).exists():
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def create_varied_editorial_card(
    scene_idx: int,
    total_scenes: int,
    pillar: str,
    headline: str,
    layout: str,
    out_png: Path,
    channel_name: str = "",
) -> None:
    """Render 5 distinct financial-publication layouts instead of repeating one graph."""
    pal = SCENE_PALETTES[scene_idx % len(SCENE_PALETTES)]
    accent = pal["accent"]
    img = Image.new("RGB", (VIDEO_WIDTH, VIDEO_HEIGHT), pal["bg_top"])
    draw = ImageDraw.Draw(img)

    # Smooth vertical editorial gradient
    r1, g1, b1 = pal["bg_top"]
    r2, g2, b2 = pal["bg_bot"]
    for y in range(0, VIDEO_HEIGHT, 4):
        t = y / VIDEO_HEIGHT
        col = (int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t))
        draw.rectangle([(0, y), (VIDEO_WIDTH, y + 4)], fill=col)

    ov = Image.new("RGBA", (VIDEO_WIDTH, VIDEO_HEIGHT), (0, 0, 0, 0))
    g = ImageDraw.Draw(ov)

    # Top accent bar
    g.rectangle([(0, 0), (VIDEO_WIDTH, 14)], fill=(*accent, 255))

    # Subtle ambient glow orb
    for rad in range(380, 40, -35):
        alpha = max(3, int(22 * (1 - rad / 400)))
        cx = 220 if scene_idx % 2 == 0 else 860
        cy = 520 if scene_idx % 2 == 0 else 700
        g.ellipse([(cx - rad, cy - rad), (cx + rad, cy + rad)], fill=(*accent, alpha))

    # Header pillar badge + channel name
    if channel_name:
        bf = _load_font(30, bold=True)
        bb = g.textbbox((0, 0), channel_name.upper(), font=bf)
        g.text(((VIDEO_WIDTH - (bb[2] - bb[0])) // 2, 100), channel_name.upper(), font=bf, fill=(226, 232, 240, 210))

    pf = _load_font(30, bold=True)
    pt = f"{pillar.upper()[:20]}  •  {scene_idx + 1}/{total_scenes}"
    pb = g.textbbox((0, 0), pt, font=pf)
    pw = pb[2] - pb[0] + 56
    px0, py0 = (VIDEO_WIDTH - pw) // 2, 185
    g.rounded_rectangle([(px0, py0), (px0 + pw, py0 + 60)], radius=30, fill=(*accent, 38), outline=(*accent, 190), width=2)
    g.text((px0 + 28, py0 + 13), pt, font=pf, fill=(255, 255, 255, 240))

    # Choose varied visual layout per scene
    layouts = ["cover", "bars", "quote", "split", "takeaway"]
    mode = layout if layout in layouts else layouts[scene_idx % len(layouts)]

    head_font = _load_font(64, bold=True)
    sub_font = _load_font(34, bold=False)

    if mode == "bars":
        # Visual bar-chart graphic in middle + bold title above
        wrapped = textwrap.wrap(headline, width=18)[:3]
        for idx, line in enumerate(wrapped):
            lb = g.textbbox((0, 0), line, font=head_font)
            g.text(((VIDEO_WIDTH - (lb[2] - lb[0])) // 2, 340 + idx * 80), line, font=head_font, fill=(248, 250, 252, 255))
        # Animated-style multi-bar graphic
        bar_heights = [160, 240, 210, 320, 410]
        base_y = 1140
        for i, bh in enumerate(bar_heights):
            bx0 = 165 + i * 160
            bar_alpha = 90 + i * 38
            g.rounded_rectangle([(bx0, base_y - bh), (bx0 + 100, base_y)], radius=18, fill=(*accent, min(255, bar_alpha)))
        g.line([(130, base_y + 4), (VIDEO_WIDTH - 130, base_y + 4)], fill=(255, 255, 255, 110), width=4)

    elif mode == "quote":
        # Big editorial pull-quote card with giant accent quotation mark
        qf = _load_font(160, bold=True)
        g.text((100, 310), "“", font=qf, fill=(*accent, 180))
        g.rounded_rectangle([(90, 430), (VIDEO_WIDTH - 90, 960)], radius=32, fill=(15, 23, 42, 210), outline=(255, 255, 255, 40), width=2)
        wrapped = textwrap.wrap(headline, width=17)[:4]
        start_y = 430 + (530 - len(wrapped) * 84) // 2
        for idx, line in enumerate(wrapped):
            g.text((150, start_y + idx * 84), line, font=head_font, fill=(248, 250, 252, 255))

    elif mode == "split":
        # Two-box comparison / key insight card
        g.rounded_rectangle([(90, 350), (VIDEO_WIDTH - 90, 720)], radius=28, fill=(*accent, 35), outline=(*accent, 210), width=3)
        wrapped = textwrap.wrap(headline, width=18)[:3]
        start_y = 350 + (370 - len(wrapped) * 82) // 2
        for idx, line in enumerate(wrapped):
            lb = g.textbbox((0, 0), line, font=head_font)
            g.text(((VIDEO_WIDTH - (lb[2] - lb[0])) // 2, start_y + idx * 82), line, font=head_font, fill=(255, 255, 255, 255))
        # Subtle 3-pill visual accent strip below
        labels = ["CASH FLOW", "RISK", "LONG TERM"]
        for i, lbl in enumerate(labels):
            rx0 = 100 + i * 305
            g.rounded_rectangle([(rx0, 780), (rx0 + 275, 860)], radius=20, fill=(255, 255, 255, 18), outline=(255, 255, 255, 45), width=2)
            lb = g.textbbox((0, 0), lbl, font=sub_font)
            g.text((rx0 + (275 - (lb[2] - lb[0])) // 2, 800), lbl, font=sub_font, fill=(226, 232, 240, 220))

    elif mode == "takeaway":
        # Bold highlight takeaway card
        g.rounded_rectangle([(85, 380), (VIDEO_WIDTH - 85, 920)], radius=36, fill=(*accent, 235))
        tf = _load_font(34, bold=True)
        g.text((140, 430), "KEY TAKEAWAY", font=tf, fill=(10, 17, 32, 210))
        wrapped = textwrap.wrap(headline, width=17)[:4]
        for idx, line in enumerate(wrapped):
            g.text((140, 510 + idx * 84), line, font=head_font, fill=(10, 17, 32, 255))

    else:
        # Clean magazine cover hero layout
        big_font = _load_font(74, bold=True)
        wrapped = textwrap.wrap(headline, width=15)[:4]
        start_y = 420
        for idx, line in enumerate(wrapped):
            lb = g.textbbox((0, 0), line, font=big_font)
            g.text(((VIDEO_WIDTH - (lb[2] - lb[0])) // 2, start_y + idx * 96), line, font=big_font, fill=(248, 250, 252, 255))
        g.rounded_rectangle([(390, start_y + len(wrapped) * 96 + 30), (690, start_y + len(wrapped) * 96 + 42)], radius=6, fill=(*accent, 255))

    # Bottom progress bar
    bar_w, bar_x0, bar_y0 = VIDEO_WIDTH - 180, 90, 1775
    g.rounded_rectangle([(bar_x0, bar_y0), (bar_x0 + bar_w, bar_y0 + 12)], radius=6, fill=(255, 255, 255, 45))
    fill_w = int(bar_w * ((scene_idx + 1) / total_scenes))
    g.rounded_rectangle([(bar_x0, bar_y0), (bar_x0 + fill_w, bar_y0 + 12)], radius=6, fill=(*accent, 255))

    Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB").save(out_png, "PNG")


def fetch_pixabay_broll(scenes: List[dict], work_dir: Path) -> Optional[tuple[List[Path], List[str]]]:
    if not PIXABAY_API_KEY:
        return None
    print(f"[4/5] Fetching {len(scenes)} real HD stock video clips from Pixabay...")
    used_ids = set()
    clips, credits = [], []
    fallbacks = ["finance", "money", "business office", "stock market", "city skyline", "calculator"]

    for idx, scene in enumerate(scenes):
        queries = [scene.get("visual_query") or scene.get("pexels_query") or "finance", fallbacks[idx % len(fallbacks)]]
        got_one = False
        for q in queries:
            try:
                resp = requests.get(
                    "https://pixabay.com/api/videos/",
                    params={"key": PIXABAY_API_KEY, "q": q, "per_page": 10, "safesearch": "true"},
                    timeout=25,
                )
                if resp.status_code != 200:
                    continue
                for h in resp.json().get("hits", []):
                    if h.get("id") in used_ids:
                        continue
                    vids = h.get("videos", {})
                    dl_url = (vids.get("medium") or vids.get("large") or vids.get("small") or {}).get("url")
                    if not dl_url:
                        continue
                    cf = work_dir / f"raw_{idx:02d}.mp4"
                    with requests.get(dl_url, stream=True, timeout=60) as r:
                        r.raise_for_status()
                        with open(cf, "wb") as f:
                            for chunk in r.iter_content(chunk_size=1024 * 256):
                                f.write(chunk)
                    used_ids.add(h["id"])
                    clips.append(cf)
                    credits.append(f"- Video by {h.get('user', 'Pixabay Creator')} on Pixabay ({h.get('pageURL', 'https://pixabay.com')})")
                    got_one = True
                    break
                if got_one:
                    break
            except Exception:
                continue
        if not got_one:
            return None
    return clips, credits


def build_visual_clips(script: dict, seg_duration: float, work_dir: Path, channel_name: str = "") -> tuple[List[Path], List[str]]:
    scenes = script["scenes"]
    pillar = script.get("pillar", "PERSONAL FINANCE")
    pix = fetch_pixabay_broll(scenes, work_dir)

    if pix:
        raw_clips, credits = pix
        norm_clips = []
        for idx, (raw, scene) in enumerate(zip(raw_clips, scenes)):
            norm = work_dir / f"norm_{idx:02d}.mp4"
            hl = (scene.get("headline") or "").replace("'", "").replace(":", "")[:34]
            vf = (
                f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:force_original_aspect_ratio=increase,"
                f"crop={VIDEO_WIDTH}:{VIDEO_HEIGHT},setsar=1,fps={VIDEO_FPS},"
                f"eq=brightness=-0.10:contrast=1.08,"
                f"drawbox=x=0:y=0:w=iw:h=240:color=black@0.45:t=fill,"
                f"drawtext=text='{hl}':fontcolor=white:fontsize=48:x=(w-text_w)/2:y=120"
            )
            subprocess.run(
                [
                    "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(raw),
                    "-t", f"{seg_duration:.3f}", "-vf", vf, "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(norm),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            norm_clips.append(norm)
        return norm_clips, credits

    print(f"[4/5] Rendering {len(scenes)} varied editorial motion-graphic scenes...")
    clips = []
    frames = max(int(math.ceil(seg_duration * VIDEO_FPS)), 30)
    for idx, scene in enumerate(scenes):
        card_png = work_dir / f"card_{idx:02d}.png"
        headline = scene.get("headline") or " ".join(scene["narration_segment"].split()[:5])
        layout = scene.get("layout", "")
        create_varied_editorial_card(idx, len(scenes), pillar, headline, layout, card_png, channel_name)

        clip_mp4 = work_dir / f"norm_{idx:02d}.mp4"
        vf = (
            f"zoompan=z='min(zoom+0.0005,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:fps={VIDEO_FPS},setsar=1"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(card_png), "-vf", vf,
                "-t", f"{seg_duration:.3f}", "-c:v", "libx264", "-preset", "veryfast",
                "-pix_fmt", "yuv420p", str(clip_mp4),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        clips.append(clip_mp4)
    return clips, []


def render_final_video(
    normalized_clips: List[Path],
    audio_path: Path,
    ass_path: Path,
    duration: float,
    work_dir: Path,
    output_mp4: Path,
) -> None:
    print("[5/5] Stitching final 1-minute Short with safe captions + subtle music...")
    concat_list = work_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p.resolve()}'" for p in normalized_clips) + "\n", encoding="utf-8")

    merged_video = work_dir / "merged.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(merged_video)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    final_audio = audio_path
    if ADD_BG_MUSIC:
        bg_wav = work_dir / "ambient.wav"
        mixed_audio = work_dir / "mixed.m4a"
        generate_ambient_music_wav(duration, bg_wav)
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(audio_path), "-i", str(bg_wav),
                "-filter_complex", "[0:a]volume=1.0[v];[1:a]volume=0.22[m];[v][m]amix=inputs=2:duration=first:dropout_transition=2[aout]",
                "-map", "[aout]", "-c:a", "aac", "-b:a", "192k", str(mixed_audio),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        final_audio = mixed_audio

    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(merged_video), "-i", str(final_audio),
            "-vf", f"ass='{ass_escaped}'", "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(output_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    print(f"      Finished: {output_mp4} ({output_mp4.stat().st_size / (1024 * 1024):.2f} MB)")


def _slugify(text: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")
    return slug[:60] or "finance-short"


def write_metadata_and_github_outputs(script: dict, research: dict, credits: List[str], duration: float) -> None:
    full_narration = " ".join(s["narration_segment"].strip() for s in script["scenes"])
    hashtags_str = " ".join(h if h.startswith("#") else f"#{h}" for h in script.get("hashtags", ["#Shorts"]))
    credits_md = "\n".join(credits) if credits else "- Original generated editorial visuals + procedural ambient underscore (100% copyright-free)"

    content = f"""# {script["title"]}

**Mode:** {RESEARCH_MODE}
**Duration:** {duration:.1f} seconds
**Source Researched:** {research["source_label"]}
**Voice:** {VOICE}

## Description (Copy-Paste to YouTube)
{script["description"]}

{hashtags_str}

*Educational content only — not financial or investment advice.*

## Full Narration Script
{full_narration}

## Visual & Audio Attribution
{credits_md}
"""
    (OUTPUT_DIR / "metadata.md").write_text(content, encoding="utf-8")

    # Export clean title slug for GitHub Actions Artifact name
    gh_out = os.getenv("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"video_title={script['title']}\n")
            f.write(f"artifact_slug={_slugify(script['title'])}\n")

    # Write rich GitHub Actions Run Summary so the title appears prominently!
    gh_sum = os.getenv("GITHUB_STEP_SUMMARY")
    if gh_sum:
        with open(gh_sum, "a", encoding="utf-8") as f:
            f.write(f"## 🎬 {script['title']}\n\n")
            f.write(f"- **Duration:** {duration:.1f}s | **Voice:** `{VOICE}`\n")
            f.write(f"- **Source:** {research['source_label']}\n\n")
            f.write(f"**Script:**\n> {full_narration}\n")


def main() -> int:
    history = load_history()
    research = research_fresh_material(history)
    script = generate_one_minute_script(research)
    full_narration = " ".join(s["narration_segment"].strip() for s in script["scenes"])

    with tempfile.TemporaryDirectory(prefix="shorts_v5_") as tmp:
        work_dir = Path(tmp)
        audio_path, ass_path, duration = generate_voiceover(full_narration, work_dir)
        seg_duration = (duration + 0.35) / len(script["scenes"])
        norm_clips, credits = build_visual_clips(script, seg_duration, work_dir, CHANNEL_NAME)
        output_mp4 = OUTPUT_DIR / "short_final.mp4"
        render_final_video(norm_clips, audio_path, ass_path, duration, work_dir, output_mp4)
        write_metadata_and_github_outputs(script, research, credits, duration)

    save_history(history, research["key"], script["title"], research["source_label"])
    print(f"\nDone! Title: {script['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
