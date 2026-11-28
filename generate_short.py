#!/usr/bin/env python3
"""
Zero-Cost, Zero-API-Key YouTube Shorts Automation Pipeline
Works 100% out of the box with ZERO API keys using:
  - Built-in or custom scripts (scripts.json)
  - edge-tts (natural neural narration + word-timed captions)
  - Built-in Editorial Finance Motion-Graphic Engine (Pillow + FFmpeg)
  - Optional Pixabay stock video support if PIXABAY_API_KEY is provided
"""

import asyncio
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import List, Optional

import edge_tts
import requests
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
SCRIPT_SLOT = os.getenv("SCRIPT_SLOT", "1").strip()
CUSTOM_SCRIPT = os.getenv("CUSTOM_SCRIPT", "").strip()
CUSTOM_KEYWORDS = os.getenv("CUSTOM_KEYWORDS", "").strip()
VOICE_RAW = os.getenv("SHORT_VOICE", "en-US-AndrewNeural").strip()
VOICE = VOICE_RAW.split()[0]
CHANNEL_NAME = os.getenv("CHANNEL_NAME", "").strip()
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "").strip()  # Completely optional!

OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "output"))
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS = 30

# Publication palette per scene (deep editorial dark tones + emerald/gold/cyan accents)
SCENE_PALETTES = [
    {"bg_top": (10, 17, 32), "bg_bot": (17, 31, 56), "accent": (16, 185, 129)},   # Emerald
    {"bg_top": (15, 23, 42), "bg_bot": (30, 41, 59), "accent": (245, 158, 11)},   # Gold
    {"bg_top": (9, 20, 38),  "bg_bot": (19, 38, 66), "accent": (56, 189, 248)},   # Cyan
    {"bg_top": (17, 24, 39), "bg_bot": (31, 41, 55), "accent": (52, 211, 153)},   # Mint
    {"bg_top": (12, 18, 34), "bg_bot": (26, 35, 58), "accent": (251, 191, 36)},   # Amber
    {"bg_top": (10, 22, 34), "bg_bot": (18, 42, 58), "accent": (45, 212, 191)},   # Teal
]


# ---------------------------------------------------------------------------
# Step 1: Load Built-In or Custom Script
# ---------------------------------------------------------------------------
def load_script() -> dict:
    scripts_file = Path(__file__).parent / "scripts.json"
    presets = json.loads(scripts_file.read_text(encoding="utf-8"))

    if CUSTOM_SCRIPT:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", CUSTOM_SCRIPT) if s.strip()]
        if not sentences:
            sentences = [CUSTOM_SCRIPT]
        kw_list = (
            [k.strip() for k in CUSTOM_KEYWORDS.split(",") if k.strip()]
            if CUSTOM_KEYWORDS
            else ["finance", "money", "chart", "business", "calculator", "savings"]
        )
        scenes = []
        for i, sent in enumerate(sentences):
            words = sent.split()
            headline = " ".join(words[:6]).rstrip(",.;:!?")
            scenes.append(
                {
                    "headline": headline,
                    "narration_segment": sent,
                    "pexels_query": kw_list[i % len(kw_list)],
                }
            )
        return {
            "id": 0,
            "pillar": "PERSONAL FINANCE",
            "topic": "Custom Finance Short",
            "title": sentences[0][:62].rstrip(".!?"),
            "description": "Quick finance explainer. Educational content only — not financial advice.",
            "hashtags": ["#PersonalFinance", "#MoneyTips", "#FinancialLiteracy", "#Shorts"],
            "scenes": scenes,
        }

    slot_num = SCRIPT_SLOT.split()[0].strip()
    for item in presets:
        if str(item["id"]) == slot_num:
            return item
    return presets[0]


# ---------------------------------------------------------------------------
# Step 2: Generate Voiceover + Word-Timed ASS Captions via edge-tts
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

    chunks = []
    current = []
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
        phrase = " ".join(w["text"].strip() for w in chunk)
        phrase = phrase.replace("{", "").replace("}", "").upper()
        lines.append(
            f"Dialogue: 0,{_ass_time(start_s)},{_ass_time(end_s)},Shorts,,0,0,0,,{phrase}\n"
        )

    ass_path.write_text("".join(lines), encoding="utf-8")


async def _synthesize_edge_tts(text: str, voice: str, audio_path: Path) -> List[dict]:
    communicate = edge_tts.Communicate(text=text, voice=voice, rate="+4%")
    word_timings = []
    with open(audio_path, "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                dur_s = chunk["duration"] / 10_000_000.0
                word_timings.append(
                    {"text": chunk["text"], "start": start_s, "end": start_s + dur_s}
                )
    return word_timings


def generate_voiceover(full_narration: str, work_dir: Path) -> tuple[Path, Path, float]:
    print(f"[1/4] Generating voiceover with edge-tts ({VOICE})...")
    audio_path = work_dir / "voiceover.mp3"
    ass_path = work_dir / "captions.ass"

    word_timings = asyncio.run(_synthesize_edge_tts(full_narration, VOICE, audio_path))
    duration = get_media_duration(audio_path)

    if not word_timings:
        words = full_narration.split()
        step = duration / max(len(words), 1)
        word_timings = [
            {"text": w, "start": i * step, "end": (i + 1) * step}
            for i, w in enumerate(words)
        ]

    build_ass_subtitles(word_timings, ass_path)
    print(f"      Audio duration: {duration:.2f}s | Caption words: {len(word_timings)}")
    return audio_path, ass_path, duration


# ---------------------------------------------------------------------------
# Step 3: Build Visual Scenes (Zero-Key Editorial Graphics OR Optional Pixabay)
# ---------------------------------------------------------------------------
def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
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
    """Render a crisp 1080x1920 financial-publication motion-graphic frame."""
    pal = SCENE_PALETTES[scene_idx % len(SCENE_PALETTES)]
    img = Image.new("RGB", (VIDEO_WIDTH, VIDEO_HEIGHT), pal["bg_top"])
    draw = ImageDraw.Draw(img)

    # Vertical gradient background
    r1, g1, b1 = pal["bg_top"]
    r2, g2, b2 = pal["bg_bot"]
    for y in range(0, VIDEO_HEIGHT, 4):
        t = y / VIDEO_HEIGHT
        col = (int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t))
        draw.rectangle([(0, y), (VIDEO_WIDTH, y + 4)], fill=col)

    # Subtle financial chart grid lines
    grid_col = (255, 255, 255)
    grid_overlay = Image.new("RGBA", (VIDEO_WIDTH, VIDEO_HEIGHT), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grid_overlay)
    for x in range(90, VIDEO_WIDTH, 120):
        gdraw.line([(x, 0), (x, VIDEO_HEIGHT)], fill=(*grid_col, 14), width=2)
    for y in range(120, VIDEO_HEIGHT, 120):
        gdraw.line([(0, y), (VIDEO_WIDTH, y)], fill=(*grid_col, 14), width=2)

    # Decorative rising financial trendline in the background
    accent = pal["accent"]
    pts = []
    base_y = 1160
    for i in range(9):
        px = 90 + i * 112
        wave = math.sin((i + scene_idx) * 0.9) * 45
        py = base_y - i * 38 + wave
        pts.append((px, py))
    gdraw.line(pts, fill=(*accent, 90), width=8)
    for px, py in pts[::2]:
        gdraw.ellipse([(px - 10, py - 10), (px + 10, py + 10)], fill=(*accent, 140))

    # Top editorial accent bar
    gdraw.rectangle([(0, 0), (VIDEO_WIDTH, 16)], fill=(*accent, 255))

    # Pillar pill badge
    pill_font = _load_font(34, bold=True)
    pill_text = pillar.upper()
    bbox = gdraw.textbbox((0, 0), pill_text, font=pill_font)
    pw = bbox[2] - bbox[0] + 64
    ph = 68
    px0 = (VIDEO_WIDTH - pw) // 2
    py0 = 210
    gdraw.rounded_rectangle([(px0, py0), (px0 + pw, py0 + ph)], radius=34, fill=(*accent, 42), outline=(*accent, 210), width=3)
    gdraw.text((px0 + 32, py0 + 15), pill_text, font=pill_font, fill=(255, 255, 255, 245))

    # Scene counter pill (e.g. 01 / 06)
    step_font = _load_font(30, bold=False)
    step_text = f"KEY POINT {scene_idx + 1} OF {total_scenes}"
    sb = gdraw.textbbox((0, 0), step_text, font=step_font)
    sw = sb[2] - sb[0]
    gdraw.text(((VIDEO_WIDTH - sw) // 2, 315), step_text, font=step_font, fill=(203, 213, 225, 210))

    # Main editorial headline card
    card_x0, card_y0, card_x1, card_y1 = 80, 410, VIDEO_WIDTH - 80, 920
    gdraw.rounded_rectangle(
        [(card_x0, card_y0), (card_x1, card_y1)],
        radius=36,
        fill=(15, 23, 42, 205),
        outline=(*accent, 150),
        width=3,
    )
    # Left vertical accent stripe inside card
    gdraw.rounded_rectangle([(card_x0 + 28, card_y0 + 44), (card_x0 + 40, card_y1 - 44)], radius=6, fill=(*accent, 255))

    head_font = _load_font(68, bold=True)
    wrapped = textwrap.wrap(headline, width=18)[:4]
    line_h = 86
    total_h = len(wrapped) * line_h
    start_y = card_y0 + (card_y1 - card_y0 - total_h) // 2
    for idx, line in enumerate(wrapped):
        gdraw.text((card_x0 + 78, start_y + idx * line_h), line, font=head_font, fill=(248, 250, 252, 255))

    # Bottom progress indicator
    bar_w = VIDEO_WIDTH - 180
    bar_x0 = 90
    bar_y0 = 1760
    gdraw.rounded_rectangle([(bar_x0, bar_y0), (bar_x0 + bar_w, bar_y0 + 14)], radius=7, fill=(255, 255, 255, 45))
    fill_w = int(bar_w * ((scene_idx + 1) / total_scenes))
    gdraw.rounded_rectangle([(bar_x0, bar_y0), (bar_x0 + fill_w, bar_y0 + 14)], radius=7, fill=(*accent, 255))

    if channel_name:
        brand_font = _load_font(32, bold=True)
        bb = gdraw.textbbox((0, 0), channel_name, font=brand_font)
        bw = bb[2] - bb[0]
        gdraw.text(((VIDEO_WIDTH - bw) // 2, 115), channel_name, font=brand_font, fill=(226, 232, 240, 210))

    final = Image.alpha_composite(img.convert("RGBA"), grid_overlay).convert("RGB")
    final.save(out_png, "PNG")


def fetch_optional_pixabay_clips(scenes: List[dict], work_dir: Path) -> Optional[tuple[List[Path], List[str]]]:
    if not PIXABAY_API_KEY:
        return None
    print(f"[2/4] Fetching {len(scenes)} stock clips from Pixabay...")
    used_ids = set()
    clips: List[Path] = []
    credits: List[str] = []

    for idx, scene in enumerate(scenes):
        query = scene.get("pexels_query", "finance money")
        try:
            resp = requests.get(
                "https://pixabay.com/api/videos/",
                params={"key": PIXABAY_API_KEY, "q": query, "per_page": 8, "safesearch": "true"},
                timeout=25,
            )
            if resp.status_code != 200:
                return None
            hits = resp.json().get("hits", [])
            picked = None
            for h in hits:
                if h.get("id") in used_ids:
                    continue
                vids = h.get("videos", {})
                dl_url = (vids.get("medium") or vids.get("large") or vids.get("small") or {}).get("url")
                if dl_url:
                    picked = (h, dl_url)
                    break
            if not picked:
                return None
            h, dl_url = picked
            clip_file = work_dir / f"raw_clip_{idx:02d}.mp4"
            with requests.get(dl_url, stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(clip_file, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1024 * 256):
                        f.write(chunk)
            used_ids.add(h["id"])
            clips.append(clip_file)
            credits.append(f"- Video by {h.get('user', 'Pixabay Creator')} on Pixabay ({h.get('pageURL', 'https://pixabay.com')})")
        except Exception:
            return None
    return clips, credits


def build_motion_graphic_clips(
    script: dict, seg_duration: float, work_dir: Path, channel_name: str = ""
) -> List[Path]:
    print(f"[2/4] Generating {len(script['scenes'])} editorial finance motion-graphic scenes (0 API keys)...")
    scenes = script["scenes"]
    pillar = script.get("pillar", "PERSONAL FINANCE")
    clips: List[Path] = []
    frames = max(int(math.ceil(seg_duration * VIDEO_FPS)), 30)

    for idx, scene in enumerate(scenes):
        card_png = work_dir / f"card_{idx:02d}.png"
        headline = scene.get("headline") or " ".join(scene["narration_segment"].split()[:6])
        create_editorial_card_png(idx, len(scenes), pillar, headline, card_png, channel_name)

        clip_mp4 = work_dir / f"norm_{idx:02d}.mp4"
        # Subtle smooth zoom-in motion (1.0x -> 1.06x) via FFmpeg zoompan
        vf = (
            f"zoompan=z='min(zoom+0.0006,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:fps={VIDEO_FPS},"
            f"setsar=1"
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(card_png),
                "-vf",
                vf,
                "-t",
                f"{seg_duration:.3f}",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
                str(clip_mp4),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        clips.append(clip_mp4)
    return clips


# ---------------------------------------------------------------------------
# Step 4: Render Final 1080x1920 Short with FFmpeg
# ---------------------------------------------------------------------------
def get_media_duration(path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    return float(subprocess.check_output(cmd, text=True).strip())


def render_final_video(
    normalized_clips: List[Path],
    audio_path: Path,
    ass_path: Path,
    work_dir: Path,
    output_mp4: Path,
) -> None:
    print("[3/4] Stitching scenes, audio, and bold Shorts captions with FFmpeg...")
    concat_list = work_dir / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.resolve()}'" for p in normalized_clips) + "\n",
        encoding="utf-8",
    )

    merged_video = work_dir / "merged.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c",
            "copy",
            str(merged_video),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(merged_video),
            "-i",
            str(audio_path),
            "-vf",
            f"ass='{ass_escaped}'",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    print(f"      Rendered: {output_mp4} ({output_mp4.stat().st_size / (1024 * 1024):.2f} MB)")


def write_metadata(script: dict, credits: List[str], out_path: Path) -> None:
    print("[4/4] Writing metadata.md...")
    full_narration = " ".join(s["narration_segment"].strip() for s in script["scenes"])
    hashtags_str = " ".join(
        h if h.startswith("#") else f"#{h}" for h in script["hashtags"]
    )
    credits_block = "\n".join(credits) if credits else "- Original generated editorial graphics (100% copyright-free)"

    content = f"""# YouTube Short — Ready for Review

**Topic:** {script["topic"]}
**Voice:** {VOICE}

## Title
{script["title"]}

## Description (Copy-Paste to YouTube)
{script["description"]}

{hashtags_str}

*Educational content only — not financial or investment advice.*

## Full Narration Script
{full_narration}

## Visual Attribution
{credits_block}
"""
    out_path.write_text(content, encoding="utf-8")


def main() -> int:
    script = load_script()
    full_narration = " ".join(s["narration_segment"].strip() for s in script["scenes"])

    with tempfile.TemporaryDirectory(prefix="shorts_build_") as tmp:
        work_dir = Path(tmp)
        audio_path, ass_path, duration = generate_voiceover(full_narration, work_dir)
        seg_duration = (duration + 0.35) / len(script["scenes"])

        pixabay_result = fetch_optional_pixabay_clips(script["scenes"], work_dir)
        credits: List[str] = []
        if pixabay_result:
            raw_clips, credits = pixabay_result
            norm_clips = []
            for idx, raw in enumerate(raw_clips):
                norm = work_dir / f"norm_{idx:02d}.mp4"
                vf = (
                    f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:force_original_aspect_ratio=increase,"
                    f"crop={VIDEO_WIDTH}:{VIDEO_HEIGHT},setsar=1,fps={VIDEO_FPS},"
                    f"eq=brightness=-0.06:contrast=1.06"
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
        else:
            norm_clips = build_motion_graphic_clips(script, seg_duration, work_dir, CHANNEL_NAME)

        output_mp4 = OUTPUT_DIR / "short_final.mp4"
        render_final_video(norm_clips, audio_path, ass_path, work_dir, output_mp4)
        write_metadata(script, credits, OUTPUT_DIR / "metadata.md")

    print("\nDone! Download output/short_final.mp4 and output/metadata.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
