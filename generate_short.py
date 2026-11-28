#!/usr/bin/env python3
"""
Zero-Cost, Zero-External-API-Key Auto-Research YouTube Shorts Pipeline (v4.1)
- Target length: ~55-60 seconds (145-165 spoken words, 8-9 fast-paced scenes)
- Automatic live research: reads public finance/business RSS articles OR
  classic finance books OR a custom topic/URL you enter
- Never repeats topics: tracks every used article/book in history.json
- AI scriptwriter: uses GitHub Models (built-in GITHUB_TOKEN, $0, 0 API keys!)
  with robust JSON extraction and clean article-to-script fallback
- Voice + Captions: edge-tts neural voices + bold Shorts ASS captions
- Visuals: Built-in dark-mode financial publication motion graphics (Pillow + FFmpeg)
"""

import asyncio
import html
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import textwrap
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import List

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

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()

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

FINANCE_BOOK_LESSONS = [
    ("The Psychology of Money by Morgan Housel", "Why wealth is what you do NOT see — the difference between looking rich and being wealthy"),
    ("The Psychology of Money by Morgan Housel", "The power of compounding and why staying in the game beats chasing high returns"),
    ("The Psychology of Money by Morgan Housel", "Why 'room for error' is the most underrated rule in personal finance"),
    ("The Intelligent Investor by Benjamin Graham", "Mr. Market explained — how to treat stock market mood swings like a business owner"),
    ("The Intelligent Investor by Benjamin Graham", "Margin of safety — why overpaying for a great company can still be a bad investment"),
    ("The Simple Path to Wealth by JL Collins", "Why low-cost index funds beat most active stock pickers over the long run"),
    ("The Simple Path to Wealth by JL Collins", "How 'F-You Money' buys freedom long before retirement"),
    ("I Will Teach You to Be Rich by Ramit Sethi", "Conscious spending — cut ruthlessly on what you don't care about, spend freely on what you love"),
    ("I Will Teach You to Be Rich by Ramit Sethi", "Why automating your bills and investments beats relying on willpower"),
    ("The Millionaire Next Door by Thomas J. Stanley", "Why most everyday millionaires drive ordinary cars and live below their means"),
    ("The Millionaire Next Door by Thomas J. Stanley", "Offensive income vs defensive spending — why high earners still end up broke"),
    ("Rich Dad Poor Dad by Robert Kiyosaki", "The simple difference between an asset (puts money in your pocket) and a liability"),
    ("Rich Dad Poor Dad by Robert Kiyosaki", "Pay yourself first — why saving what is left over never works"),
    ("Your Money or Your Life by Vicki Robin", "Calculating your real hourly wage — how much life energy a purchase actually costs"),
    ("The Little Book of Common Sense Investing by John C. Bogle", "How tiny 1% investment fees silently eat a huge chunk of your lifetime compounding"),
    ("Atomic Habits by James Clear", "How 1% daily money habits compound into massive financial results"),
    ("Zero to One by Peter Thiel", "Why competition shrinks profits and how great businesses build a moat"),
    ("The Richest Man in Babylon by George S. Clason", "The timeless rule of keeping at least 10% of everything you earn"),
    ("Thinking, Fast and Slow by Daniel Kahneman", "Loss aversion — why losing $100 hurts twice as much as gaining $100 feels good"),
    ("The Almanack of Naval Ravikant", "Specific knowledge and leverage — how modern wealth scales without trading time for money"),
    ("A Random Walk Down Wall Street by Burton Malkiel", "Why timing the market usually loses to time IN the market"),
    ("Die With Zero by Bill Perkins", "Memory dividends — balancing saving for tomorrow with living today"),
    ("Shoe Dog by Phil Knight", "How Nike survived near-bankruptcy by solving cash-flow crunches early on"),
    ("The 4-Hour Workweek by Tim Ferriss", "Relative income vs absolute income — why $50/hour for 10 hours beats $20/hour for 60"),
]

SCENE_PALETTES = [
    {"bg_top": (10, 17, 32), "bg_bot": (17, 31, 56), "accent": (16, 185, 129)},
    {"bg_top": (15, 23, 42), "bg_bot": (30, 41, 59), "accent": (245, 158, 11)},
    {"bg_top": (9, 20, 38),  "bg_bot": (19, 38, 66), "accent": (56, 189, 248)},
    {"bg_top": (17, 24, 39), "bg_bot": (31, 41, 55), "accent": (52, 211, 153)},
    {"bg_top": (12, 18, 34), "bg_bot": (26, 35, 58), "accent": (251, 191, 36)},
    {"bg_top": (10, 22, 34), "bg_bot": (18, 42, 58), "accent": (45, 212, 191)},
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
# Step 1: Automatic Live Research
# ---------------------------------------------------------------------------
def _clean_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<script.*?</script>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def fetch_article_excerpt(url: str, max_chars: int = 2400) -> str:
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; FinanceShortsBot/1.0)"},
            timeout=15,
        )
        if resp.status_code != 200:
            return ""
        paragraphs = re.findall(r"<p[^>]*>(.*?)</p>", resp.text, flags=re.S | re.I)
        cleaned = [_clean_html(p) for p in paragraphs]
        useful = [p for p in cleaned if len(p) > 50]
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

    print("      RSS unreachable; falling back to a fresh finance book lesson.")
    book, lesson = random.choice(FINANCE_BOOK_LESSONS)
    return {
        "key": f"book:{book}:{lesson}",
        "pillar": "FINANCE BOOKS",
        "source_label": book,
        "raw_title": f"{book} — {lesson}",
        "raw_notes": f"Book: {book}. Core concept: {lesson}.",
    }


# ---------------------------------------------------------------------------
# Step 2: Turn Research into a 1-Minute Script via GitHub Models (with fallback)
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
    """Zero-crash fallback that turns scraped article sentences into a ~55s script."""
    print("      Using built-in article-to-script fallback so the video still renders cleanly.")
    title = research["raw_title"][:62]
    raw_text = re.sub(r"^(Headline|Summary|Article details):\s*", "", research["raw_notes"], flags=re.M)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw_text) if len(s.strip()) > 25]

    chosen = []
    word_total = 0
    for s in sentences:
        w = len(s.split())
        if word_total + w > 155 and len(chosen) >= 5:
            break
        chosen.append(s)
        word_total += w

    if len(chosen) < 4:
        chosen = [
            f"Here is a financial story worth understanding today: {research['raw_title']}.",
            "Most people scroll past headlines like this without noticing the money lesson underneath.",
            "Every major business and personal finance decision comes down to cash flow, risk management, and incentives.",
            "When cash tightens or markets shift, companies and households with a safety buffer survive while overleveraged ones get squeezed.",
            "That is why building an emergency fund and keeping fixed expenses manageable matters more than chasing hype.",
            "Save this breakdown and follow for more simple daily explanations of how money and business really work.",
        ]

    scenes = []
    for i, seg in enumerate(chosen[:9]):
        hl = " ".join(seg.split()[:5]).rstrip(",.;:!?")
        scenes.append({"headline": hl, "narration_segment": seg, "pexels_query": "finance"})

    return {
        "pillar": research["pillar"],
        "topic": research["raw_title"][:80],
        "title": title,
        "description": f"Quick 1-minute breakdown based on {research['source_label']}. Educational content only — not financial advice.",
        "hashtags": ["#PersonalFinance", "#BusinessNews", "#MoneyExplained", "#FinancialLiteracy", "#Shorts"],
        "scenes": scenes,
    }


def generate_one_minute_script(research: dict) -> dict:
    if not GITHUB_TOKEN:
        print("[2/5] GITHUB_TOKEN missing; using fallback script builder.")
        return _fallback_script_from_research(research)

    system_msg = (
        "You are an expert financial journalist and YouTube Shorts scriptwriter. "
        "Return ONLY a valid JSON object matching the schema."
    )

    user_msg = f"""
Turn the following real finance research into ONE original, engaging 1-minute YouTube Short script (target 55 to 60 seconds spoken aloud = 145 to 165 words total).

SOURCE: {research["source_label"]}
PILLAR: {research["pillar"]}
RESEARCH NOTES:
{research["raw_notes"]}

STRICT RULES:
1. Total narration across all scenes MUST be between 145 and 165 words (~55-60 seconds).
2. Break the script into 8 or 9 short, punchy scenes (1 to 2 sentences per scene).
3. Start Scene 1 with a sharp curiosity hook (never say "Hey guys" or "Welcome back").
4. Explain the core money/business insight clearly in simple American English with a concrete takeaway.
5. NEVER invent statistics, fake dollar figures, or fake quotes not in the research notes or basic math.
6. Educational context only — never personalized investment advice.
7. Each scene needs a short 3-to-6 word bold visual headline (`headline`).

Return ONLY valid JSON:
{{
  "pillar": "{research["pillar"]}",
  "topic": "Short topic summary",
  "title": "Catchy YouTube Shorts title under 65 characters",
  "description": "2-3 sentence YouTube description mentioning the source and that this is educational content only.",
  "hashtags": ["#PersonalFinance", "#MoneyTips", "#BusinessNews", "#FinancialLiteracy", "#Shorts"],
  "scenes": [
    {{
      "headline": "3-6 word bold headline",
      "narration_segment": "Spoken narration for this scene.",
      "pexels_query": "2 word visual keyword"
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
            if resp.status_code != 200:
                print(f"      HTTP {resp.status_code} from {model_id}: {resp.text[:220]}")
                continue
            if not resp.text.strip():
                print(f"      Empty response body from {model_id}; trying next...")
                continue

            payload = resp.json()
            content = payload["choices"][0]["message"]["content"]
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
# Step 3: Generate Voiceover + Word-Timed Captions via edge-tts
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


def build_ass_subtitles(word_timings: List[dict], ass_path: Path, max_words: int = 4) -> None:
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VIDEO_WIDTH}
PlayResY: {VIDEO_HEIGHT}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Shorts,DejaVu Sans,76,&H00FFFFFF,&H0000FFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,6,2,2,80,80,380,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    chunks, current = [], []
    for item in word_timings:
        current.append(item)
        text = item["text"].strip()
        ends_sentence = bool(re.search(r"[.!?;:,]$", text))
        if len(current) >= max_words or (ends_sentence and len(current) >= 2):
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)

    for chunk in chunks:
        start_s = chunk[0]["start"]
        end_s = max(chunk[-1]["end"], start_s + 0.25)
        phrase = " ".join(w["text"].strip() for w in chunk).replace("{", "").replace("}", "").upper()
        lines.append(f"Dialogue: 0,{_ass_time(start_s)},{_ass_time(end_s)},Shorts,,0,0,0,,{phrase}\n")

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
# Step 4: Editorial Finance Motion-Graphic Engine (Pillow + FFmpeg)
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


def create_editorial_card_png(
    scene_idx: int,
    total_scenes: int,
    pillar: str,
    headline: str,
    out_png: Path,
    channel_name: str = "",
) -> None:
    pal = SCENE_PALETTES[scene_idx % len(SCENE_PALETTES)]
    img = Image.new("RGB", (VIDEO_WIDTH, VIDEO_HEIGHT), pal["bg_top"])
    draw = ImageDraw.Draw(img)

    r1, g1, b1 = pal["bg_top"]
    r2, g2, b2 = pal["bg_bot"]
    for y in range(0, VIDEO_HEIGHT, 4):
        t = y / VIDEO_HEIGHT
        col = (int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t))
        draw.rectangle([(0, y), (VIDEO_WIDTH, y + 4)], fill=col)

    grid_overlay = Image.new("RGBA", (VIDEO_WIDTH, VIDEO_HEIGHT), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grid_overlay)
    for x in range(90, VIDEO_WIDTH, 120):
        gdraw.line([(x, 0), (x, VIDEO_HEIGHT)], fill=(255, 255, 255, 14), width=2)
    for y in range(120, VIDEO_HEIGHT, 120):
        gdraw.line([(0, y), (VIDEO_WIDTH, y)], fill=(255, 255, 255, 14), width=2)

    accent = pal["accent"]
    pts = [(90 + i * 112, 1160 - i * 38 + math.sin((i + scene_idx) * 0.9) * 45) for i in range(9)]
    gdraw.line(pts, fill=(*accent, 90), width=8)
    for px, py in pts[::2]:
        gdraw.ellipse([(px - 10, py - 10), (px + 10, py + 10)], fill=(*accent, 140))

    gdraw.rectangle([(0, 0), (VIDEO_WIDTH, 16)], fill=(*accent, 255))

    pill_font = _load_font(34, bold=True)
    pill_text = pillar.upper()[:24]
    bbox = gdraw.textbbox((0, 0), pill_text, font=pill_font)
    pw = bbox[2] - bbox[0] + 64
    px0, py0 = (VIDEO_WIDTH - pw) // 2, 210
    gdraw.rounded_rectangle([(px0, py0), (px0 + pw, py0 + 68)], radius=34, fill=(*accent, 42), outline=(*accent, 210), width=3)
    gdraw.text((px0 + 32, py0 + 15), pill_text, font=pill_font, fill=(255, 255, 255, 245))

    step_font = _load_font(30, bold=False)
    step_text = f"POINT {scene_idx + 1} OF {total_scenes}"
    sb = gdraw.textbbox((0, 0), step_text, font=step_font)
    gdraw.text(((VIDEO_WIDTH - (sb[2] - sb[0])) // 2, 315), step_text, font=step_font, fill=(203, 213, 225, 210))

    card_x0, card_y0, card_x1, card_y1 = 80, 410, VIDEO_WIDTH - 80, 920
    gdraw.rounded_rectangle([(card_x0, card_y0), (card_x1, card_y1)], radius=36, fill=(15, 23, 42, 205), outline=(*accent, 150), width=3)
    gdraw.rounded_rectangle([(card_x0 + 28, card_y0 + 44), (card_x0 + 40, card_y1 - 44)], radius=6, fill=(*accent, 255))

    head_font = _load_font(66, bold=True)
    wrapped = textwrap.wrap(headline, width=18)[:4]
    line_h = 84
    start_y = card_y0 + (card_y1 - card_y0 - len(wrapped) * line_h) // 2
    for idx, line in enumerate(wrapped):
        gdraw.text((card_x0 + 78, start_y + idx * line_h), line, font=head_font, fill=(248, 250, 252, 255))

    bar_w, bar_x0, bar_y0 = VIDEO_WIDTH - 180, 90, 1760
    gdraw.rounded_rectangle([(bar_x0, bar_y0), (bar_x0 + bar_w, bar_y0 + 14)], radius=7, fill=(255, 255, 255, 45))
    fill_w = int(bar_w * ((scene_idx + 1) / total_scenes))
    gdraw.rounded_rectangle([(bar_x0, bar_y0), (bar_x0 + fill_w, bar_y0 + 14)], radius=7, fill=(*accent, 255))

    if channel_name:
        brand_font = _load_font(32, bold=True)
        bb = gdraw.textbbox((0, 0), channel_name, font=brand_font)
        gdraw.text(((VIDEO_WIDTH - (bb[2] - bb[0])) // 2, 115), channel_name, font=brand_font, fill=(226, 232, 240, 210))

    Image.alpha_composite(img.convert("RGBA"), grid_overlay).convert("RGB").save(out_png, "PNG")


def build_motion_graphic_clips(script: dict, seg_duration: float, work_dir: Path, channel_name: str = "") -> List[Path]:
    scenes = script["scenes"]
    pillar = script.get("pillar", "PERSONAL FINANCE")
    print(f"[4/5] Rendering {len(scenes)} editorial motion-graphic scenes ({seg_duration:.1f}s each)...")
    clips: List[Path] = []
    frames = max(int(math.ceil(seg_duration * VIDEO_FPS)), 30)

    for idx, scene in enumerate(scenes):
        card_png = work_dir / f"card_{idx:02d}.png"
        headline = scene.get("headline") or " ".join(scene["narration_segment"].split()[:6])
        create_editorial_card_png(idx, len(scenes), pillar, headline, card_png, channel_name)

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
    return clips


def render_final_video(normalized_clips: List[Path], audio_path: Path, ass_path: Path, work_dir: Path, output_mp4: Path) -> None:
    print("[5/5] Stitching final 1-minute 1080x1920 Short with burned-in captions...")
    concat_list = work_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p.resolve()}'" for p in normalized_clips) + "\n", encoding="utf-8")

    merged_video = work_dir / "merged.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(merged_video)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(merged_video), "-i", str(audio_path),
            "-vf", f"ass='{ass_escaped}'", "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(output_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    print(f"      Finished: {output_mp4} ({output_mp4.stat().st_size / (1024 * 1024):.2f} MB)")


def write_metadata(script: dict, research: dict, duration: float, out_path: Path) -> None:
    full_narration = " ".join(s["narration_segment"].strip() for s in script["scenes"])
    hashtags_str = " ".join(h if h.startswith("#") else f"#{h}" for h in script.get("hashtags", ["#Shorts"]))

    content = f"""# YouTube Short — Ready for Review

**Mode:** {RESEARCH_MODE}
**Duration:** {duration:.1f} seconds
**Source Researched:** {research["source_label"]}
**Voice:** {VOICE}

## Title
{script["title"]}

## Description (Copy-Paste to YouTube)
{script["description"]}

{hashtags_str}

*Educational content only — not financial or investment advice.*

## Full Narration Script
{full_narration}

## Quick Pre-Upload Fact Check
- [ ] Checked source link/book above for accuracy
- [ ] Watched `short_final.mp4` start to finish
"""
    out_path.write_text(content, encoding="utf-8")


def main() -> int:
    history = load_history()
    research = research_fresh_material(history)
    script = generate_one_minute_script(research)
    full_narration = " ".join(s["narration_segment"].strip() for s in script["scenes"])

    with tempfile.TemporaryDirectory(prefix="shorts_v4_") as tmp:
        work_dir = Path(tmp)
        audio_path, ass_path, duration = generate_voiceover(full_narration, work_dir)
        seg_duration = (duration + 0.35) / len(script["scenes"])
        norm_clips = build_motion_graphic_clips(script, seg_duration, work_dir, CHANNEL_NAME)
        output_mp4 = OUTPUT_DIR / "short_final.mp4"
        render_final_video(norm_clips, audio_path, ass_path, work_dir, output_mp4)
        write_metadata(script, research, duration, OUTPUT_DIR / "metadata.md")

    save_history(history, research["key"], script["title"], research["source_label"])
    print("\nDone! Fresh 1-minute Short ready in output/short_final.mp4.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
