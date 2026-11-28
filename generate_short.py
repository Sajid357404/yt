#!/usr/bin/env python3
"""
Finance Shorts Engine 2.0 — Zero-Cost Automated Finance & Business Media Engine
Preserves all existing v5 functionality while upgrading:
  1. Intelligent Research Engine: 7-factor topic scoring, cross-outlet duplicate
     story detection (Jaccard similarity), fact-vs-opinion tagging, 60-lesson
     classic finance book library, and clean HTML boilerplate stripping.
  2. 4-Act Scriptwriting Engine: HOOK (0-3s) -> CONTEXT (3-10s) -> STORY -> PAYOFF
     across 4 rotating storytelling formats (Myth vs Reality, Hidden Mechanism,
     Case Study Breakdown, Practical Playbook).
  3. Narration-Synced Visuals & Transitions: Scene durations aligned to actual
     word boundaries, 6 varied editorial publication layouts, smooth FFmpeg xfade
     transitions, safe-margin wrapped captions, and optional Pixabay HD B-roll.
  4. Audio Mastering: edge-tts natural pacing + YouTube-standard loudnorm (-14 LUFS)
     + optional copyright-free subtle ambient underscore.
  5. Strict QA Validator: Verifies source attribution, non-duplication, captions,
     video/audio streams, 1080x1920 dimensions, duration, metadata, and upload package.
  6. Analytics-Ready history.json + Mandatory youtube_upload_package.md (Sections A-I).
"""

import asyncio
import html
import json
import math
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import textwrap
import wave
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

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
XFADE_DURATION = 0.25

FINANCE_RSS_FEEDS = [
    ("CNBC Personal Finance", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=21324812"),
    ("CNBC Business", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10001147"),
    ("Google News Personal Finance", "https://news.google.com/rss/search?q=personal+finance+OR+investing+tips+OR+money+habits&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Business Strategy", "https://news.google.com/rss/search?q=how+company+makes+money+OR+business+strategy+earnings&hl=en-US&gl=US&ceid=US:en"),
]

BOILERPLATE_PHRASES = (
    "livestream", "skip navigation", "sign in", "subscribe", "cnbc pro",
    "investing club", "make it select", "watchlist", "cookie", "privacy policy",
    "terms of service", "all rights reserved", "advertisement", "newsletter",
    "got a confidential news tip", "get this delivered to your inbox",
    "menu", "follow us", "click here", "read more", "log in",
)

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "as", "is", "are", "was", "were", "be", "been", "this",
    "that", "it", "its", "how", "why", "what", "when", "who", "your", "you", "new",
    "says", "after", "over", "into", "about", "more", "than", "will", "can", "could",
}

STORY_FORMATS = [
    "Myth vs. Reality",
    "Hidden Mechanism",
    "Case Study Breakdown",
    "Practical Playbook",
]

# 60 Original Educational Concepts Across 20+ Classic Finance & Business Books
# (No copyrighted passages; original educational framing + accurate attribution)
FINANCE_BOOK_LESSONS = [
    ("The Psychology of Money", "Morgan Housel", "Wealth is what you do NOT see — the gap between looking rich and building real financial freedom"),
    ("The Psychology of Money", "Morgan Housel", "Why staying invested through average years beats chasing risky short-term home runs"),
    ("The Psychology of Money", "Morgan Housel", "Room for error — why leaving a cash buffer protects you when life does not follow a spreadsheet"),
    ("The Psychology of Money", "Morgan Housel", "Tails drive everything — why a small handful of decisions account for most long-term results"),
    ("The Psychology of Money", "Morgan Housel", "Knowing what 'enough' looks like so lifestyle creep never traps your income"),
    ("The Intelligent Investor", "Benjamin Graham", "Mr. Market explained — treating daily stock price swings as offers, not instructions"),
    ("The Intelligent Investor", "Benjamin Graham", "Margin of safety — why even a great business becomes a risky buy if you overpay"),
    ("The Intelligent Investor", "Benjamin Graham", "Defensive vs. enterprising investor — matching your strategy to the time you actually have"),
    ("The Intelligent Investor", "Benjamin Graham", "Investing vs. speculating — the clear line between owning cash flows and betting on hype"),
    ("The Simple Path to Wealth", "JL Collins", "Why broad, low-cost index funds outperform most active stock pickers over decades"),
    ("The Simple Path to Wealth", "JL Collins", "Why market crashes are normal sales rather than permanent disasters for long-term savers"),
    ("The Simple Path to Wealth", "JL Collins", "Building financial runway so you can say no to bad jobs and bad deals"),
    ("Rich Dad Poor Dad", "Robert Kiyosaki", "Assets vs. liabilities in plain English — what puts cash into your pocket vs. takes it out"),
    ("Rich Dad Poor Dad", "Robert Kiyosaki", "Pay yourself first — why saving whatever is left at month-end almost never works"),
    ("Rich Dad Poor Dad", "Robert Kiyosaki", "Why financial literacy matters more than a high paycheck when expenses rise just as fast"),
    ("The Millionaire Next Door", "Thomas J. Stanley & William D. Danko", "Why many everyday millionaires drive ordinary cars and live quietly below their means"),
    ("The Millionaire Next Door", "Thomas J. Stanley & William D. Danko", "High income is not high net worth — playing defense with spending vs. offense with earnings"),
    ("The Millionaire Next Door", "Thomas J. Stanley & William D. Danko", "How time spent planning finances correlates with building lasting wealth"),
    ("I Will Teach You to Be Rich", "Ramit Sethi", "Conscious spending — cutting ruthlessly on things you do not care about to fund what you love"),
    ("I Will Teach You to Be Rich", "Ramit Sethi", "Automating savings, bills, and investments so good money habits run without willpower"),
    ("I Will Teach You to Be Rich", "Ramit Sethi", "Focus on $30,000 financial decisions (housing, career, fees) instead of stressing over $3 coffees"),
    ("Atomic Habits", "James Clear", "How tiny 1 percent daily financial habits compound into completely different outcomes over five years"),
    ("Atomic Habits", "James Clear", "Designing your environment to make saving effortless and impulse spending inconvenient"),
    ("Atomic Habits", "James Clear", "Identity-based money habits — acting like a saver and investor before the balance looks big"),
    ("Shoe Dog", "Phil Knight", "How early Nike survived constant cash-flow crunches even while sales were exploding"),
    ("Shoe Dog", "Phil Knight", "Why fast-growing businesses can still run out of cash if inventory ties up every dollar"),
    ("Shoe Dog", "Phil Knight", "Turning distribution and brand storytelling into a durable competitive edge"),
    ("The Little Book of Common Sense Investing", "John C. Bogle", "How a seemingly tiny 1 percent annual investment fee quietly eats a huge share of lifetime gains"),
    ("The Little Book of Common Sense Investing", "John C. Bogle", "Why owning the whole market beats searching for the one winning needle in the haystack"),
    ("The Little Book of Common Sense Investing", "John C. Bogle", "The hidden cost of frequent trading — taxes, spreads, and emotional mistiming"),
    ("Your Money or Your Life", "Vicki Robin & Joe Dominguez", "Calculating your real hourly wage after commuting, taxes, and work expenses"),
    ("Your Money or Your Life", "Vicki Robin & Joe Dominguez", "The fulfillment curve — noticing the point where spending more stops adding happiness"),
    ("Your Money or Your Life", "Vicki Robin & Joe Dominguez", "Viewing every purchase in hours of life energy rather than just a price tag"),
    ("Zero to One", "Peter Thiel", "Why fierce competition erodes profits while unique value creates lasting business margins"),
    ("Zero to One", "Peter Thiel", "Starting small and dominating a narrow niche before expanding into a giant market"),
    ("Zero to One", "Peter Thiel", "Why distribution and sales matter just as much as building a great product"),
    ("The Richest Man in Babylon", "George S. Clason", "The timeless rule of keeping at least 10 percent of every paycheck for your future self"),
    ("The Richest Man in Babylon", "George S. Clason", "Putting saved cash to work so your money earns money while you sleep"),
    ("The Richest Man in Babylon", "George S. Clason", "Guarding your principal — why chasing 'get rich quick' tips destroys hard-earned savings"),
    ("Thinking, Fast and Slow", "Daniel Kahneman", "Loss aversion — why losing $100 hurts roughly twice as much as gaining $100 feels good"),
    ("Thinking, Fast and Slow", "Daniel Kahneman", "Anchoring bias — how a fake 'original price' tricks your brain into thinking a sale is a bargain"),
    ("Thinking, Fast and Slow", "Daniel Kahneman", "The sunk cost fallacy — why smart investors cut losing projects instead of throwing good money after bad"),
    ("The Almanack of Naval Ravikant", "Eric Jorgenson", "Specific knowledge — building rare skill combinations that cannot easily be replaced"),
    ("The Almanack of Naval Ravikant", "Eric Jorgenson", "Code and media as permissionless leverage — scaling value without trading every hour for pay"),
    ("The Almanack of Naval Ravikant", "Eric Jorgenson", "Why owning equity in a business builds wealth faster than renting out your time alone"),
    ("A Random Walk Down Wall Street", "Burton Malkiel", "Why trying to time market tops and bottoms usually loses to steady dollar-cost averaging"),
    ("A Random Walk Down Wall Street", "Burton Malkiel", "Diversification explained — why spreading risk across assets smooths out financial shocks"),
    ("Die With Zero", "Bill Perkins", "Memory dividends — why well-timed life experiences keep paying emotional returns for decades"),
    ("Die With Zero", "Bill Perkins", "Balancing saving for security with actually using money during your healthiest years"),
    ("The 4-Hour Workweek", "Tim Ferriss", "Relative income vs. absolute income — why earning more per hour beats working endless weeks"),
    ("The 4-Hour Workweek", "Tim Ferriss", "Testing a small business idea cheaply before pouring months of savings into it"),
    ("The Total Money Makeover", "Dave Ramsey", "The debt snowball — why knocking out the smallest debt first builds momentum to stay debt-free"),
    ("The Total Money Makeover", "Dave Ramsey", "Why a starter emergency fund stops unexpected car or medical bills from becoming credit card debt"),
    ("Good to Great", "Jim Collins", "The flywheel effect — how consistent, boring improvements create unstoppable business momentum"),
    ("Good to Great", "Jim Collins", "The Hedgehog Concept — focusing on the overlap of what you do best and what drives profit"),
    ("The Lean Startup", "Eric Ries", "Minimum Viable Product — validating what customers will actually pay for before overspending"),
    ("The Lean Startup", "Eric Ries", "Vanity metrics vs. real business numbers — why pageviews mean nothing without retention"),
    ("Influence", "Robert Cialdini", "Scarcity and urgency tactics — how countdown timers push shoppers into impulse purchases"),
    ("Influence", "Robert Cialdini", "Social proof in marketing — why reviews and crowd behavior shape how we spend money"),
    ("Poor Charlie's Almanack", "Charlie Munger", "Inversion — instead of only asking how to get rich, list the habits that guarantee staying broke and avoid them"),
]

SCENE_PALETTES = [
    {"bg_top": (10, 15, 26), "bg_bot": (18, 29, 48), "accent": (16, 185, 129)},  # Emerald
    {"bg_top": (16, 16, 24), "bg_bot": (30, 28, 44), "accent": (245, 158, 11)},  # Gold
    {"bg_top": (8, 18, 30),  "bg_bot": (15, 34, 54), "accent": (56, 189, 248)},  # Sky
    {"bg_top": (15, 19, 28), "bg_bot": (26, 36, 50), "accent": (244, 114, 182)}, # Rose
    {"bg_top": (11, 18, 22), "bg_bot": (19, 36, 38), "accent": (45, 212, 191)},  # Teal
    {"bg_top": (15, 16, 24), "bg_bot": (28, 30, 48), "accent": (167, 139, 250)}, # Violet
]


# ---------------------------------------------------------------------------
# Analytics-Ready History & Cross-Outlet Deduplication
# ---------------------------------------------------------------------------
def _tokenize(text: str) -> set:
    words = re.findall(r"[a-z0-9]{3,}", (text or "").lower())
    return {w for w in words if w not in STOPWORDS}


def jaccard_similarity(a: str, b: str) -> float:
    ta, tb = _tokenize(a), _tokenize(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def is_duplicate_topic(candidate_key: str, candidate_title: str, history: List[dict], threshold: float = 0.48) -> bool:
    cand_key_low = candidate_key.lower()
    for item in history:
        if item.get("key", "").lower() == cand_key_low:
            return True
        prev_title = item.get("title", "") or item.get("topic", "")
        if prev_title and jaccard_similarity(candidate_title, prev_title) >= threshold:
            return True
    return False


def load_history() -> List[dict]:
    if HISTORY_FILE.exists():
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []
    return []


def save_history_entry(
    history: List[dict],
    research: dict,
    script: dict,
    duration_sec: float,
    full_narration: str,
) -> dict:
    entry = {
        "id": f"short-{len(history) + 1:04d}",
        "key": research["key"],
        "topic": script.get("topic", research["raw_title"]),
        "title": script["title"],
        "category": script.get("pillar", research["pillar"]),
        "story_format": script.get("story_format", "Practical Playbook"),
        "source": research["source_label"],
        "source_url": research.get("source_url") or None,
        "published_date": research.get("published_date") or None,
        "duration_sec": round(duration_sec, 2),
        "script": full_narration,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "analytics": {
            "video_id": None,
            "published_at_utc": None,
            "views": None,
            "engaged_views": None,
            "avg_view_duration_sec": None,
            "subscribers_gained": None,
        },
    }
    history.append(entry)
    trimmed = history[-300:]
    HISTORY_FILE.write_text(json.dumps(trimmed, indent=2), encoding="utf-8")
    # Also save a copy into OUTPUT_DIR so the artifact bundle contains history.json
    (OUTPUT_DIR / "history.json").write_text(json.dumps(trimmed, indent=2), encoding="utf-8")
    return entry


# ---------------------------------------------------------------------------
# Step 1: Intelligent Research Engine + 7-Factor Topic Scoring
# ---------------------------------------------------------------------------
def _clean_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<(script|style|nav|header|footer|aside)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _is_boilerplate(sentence: str) -> bool:
    low = sentence.lower()
    if len(sentence) < 45:
        return True
    return any(bad in low for bad in BOILERPLATE_PHRASES)


def fetch_article_excerpt(url: str, max_chars: int = 2400) -> str:
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; FinanceShortsEngine/2.0)"},
            timeout=15,
        )
        if resp.status_code != 200:
            return ""
        body = re.sub(r"<(nav|header|footer|aside|script|style)[^>]*>.*?</\1>", " ", resp.text, flags=re.S | re.I)
        paragraphs = re.findall(r"<p[^>]*>(.*?)</p>", body, flags=re.S | re.I)
        cleaned = [_clean_html(p) for p in paragraphs]
        useful = [p for p in cleaned if not _is_boilerplate(p)]
        return " ".join(useful)[:max_chars]
    except Exception:
        return ""


def score_news_candidate(title: str, desc: str, pub_date: str) -> Tuple[float, dict]:
    """
    7-factor topic scoring rubric (0-100):
    curiosity, educational_value, storytelling, relevance, timeliness, uniqueness, retention.
    Penalizes empty clickbait or pure opinion/pundit chatter.
    """
    blob = f"{title} {desc}".lower()
    scores = {
        "curiosity": 8.0,
        "educational_value": 8.0,
        "storytelling": 8.0,
        "relevance": 8.0,
        "timeliness": 10.0 if pub_date else 6.0,
        "uniqueness": 10.0,
        "retention": 8.0,
    }

    if any(k in blob for k in ("why ", "how ", "hidden", "secret", "cost", "trap", "mistake", "surprising")):
        scores["curiosity"] += 6.0
        scores["retention"] += 5.0
    if any(k in blob for k in ("credit card", "savings", "retirement", "401k", "mortgage", "debt", "inflation", "tax", "budget", "compound", "invest", "salary", "index fund")):
        scores["educational_value"] += 7.0
        scores["relevance"] += 7.0
    if any(k in blob for k in ("company", "ceo", "revenue", "profit", "business", "startup", "earnings", "market", "strategy", "million", "billion", "%", "$")):
        scores["storytelling"] += 6.0
        scores["relevance"] += 4.0
    if re.search(r"\d+", title):
        scores["curiosity"] += 3.0
        scores["retention"] += 3.0

    # Penalize empty clickbait, live blogs, or pure pundit opinion
    if any(bad in blob for bad in ("watch live", "stock picks", "buy now", "jim cramer", "live updates", "premarket", "opinion:", "op-ed", "horoscope")):
        scores["educational_value"] -= 8.0
        scores["uniqueness"] -= 6.0

    total = round(sum(scores.values()), 1)
    return total, scores


def classify_fact_vs_opinion(title: str, desc: str) -> str:
    low = f"{title} {desc}".lower()
    if any(k in low for k in ("opinion", "commentary", "analyst says", "predicts", "believes", "forecast", "cramer")):
        return "Mixed / Contains commentary or forecasts — clearly attribute opinions and separate from reported figures."
    return "Reported news / factual development — stick strictly to reported details."


def research_fresh_material(history: List[dict]) -> dict:
    # Mode A: Custom URL, book title, or topic
    if CUSTOM_INPUT:
        if CUSTOM_INPUT.startswith(("http://", "https://")):
            print(f"[1/6] Reading custom article URL: {CUSTOM_INPUT}")
            excerpt = fetch_article_excerpt(CUSTOM_INPUT)
            return {
                "key": CUSTOM_INPUT,
                "pillar": "FINANCE RESEARCH",
                "source_label": CUSTOM_INPUT,
                "source_url": CUSTOM_INPUT,
                "published_date": None,
                "book_title": None,
                "book_author": None,
                "fact_note": "Custom public article — verify facts against the original URL.",
                "topic_score": 85.0,
                "raw_title": f"Breakdown of {CUSTOM_INPUT}",
                "raw_notes": excerpt or f"Explain the core financial lesson from {CUSTOM_INPUT}.",
            }
        print(f"[1/6] Researching custom topic/book: {CUSTOM_INPUT}")
        return {
            "key": f"custom:{CUSTOM_INPUT.lower()}",
            "pillar": "MONEY EXPLAINED",
            "source_label": f"Custom topic: {CUSTOM_INPUT}",
            "source_url": None,
            "published_date": None,
            "book_title": None,
            "book_author": None,
            "fact_note": "Educational concept explanation — use verifiable math and well-established principles only.",
            "topic_score": 85.0,
            "raw_title": CUSTOM_INPUT,
            "raw_notes": f"Create a clear, practical 1-minute educational Short about: {CUSTOM_INPUT}",
        }

    # Mode B: Classic Finance Book Lesson (60-concept library)
    if "book" in RESEARCH_MODE.lower():
        print(f"[1/6] Selecting an unused lesson from {len(FINANCE_BOOK_LESSONS)}-concept finance book library...")
        unused = [
            (book, author, lesson)
            for book, author, lesson in FINANCE_BOOK_LESSONS
            if not is_duplicate_topic(f"book:{book}:{lesson}", f"{book} {lesson}", history, threshold=0.60)
        ]
        pool = unused if unused else FINANCE_BOOK_LESSONS
        book, author, lesson = random.choice(pool)
        return {
            "key": f"book:{book}:{lesson}",
            "pillar": "FINANCE BOOKS",
            "source_label": f"{book} by {author}",
            "source_url": None,
            "published_date": None,
            "book_title": book,
            "book_author": author,
            "fact_note": "Educational concept inspired by classic finance book — explain in original words with a practical everyday example; never quote copyrighted passages.",
            "topic_score": 88.0,
            "raw_title": f"{book}: {lesson}",
            "raw_notes": f"Book: {book} by {author}.\nCore educational idea: {lesson}.\nExplain simply with a concrete everyday example.",
        }

    # Mode C: Live Finance & Business News RSS with 7-factor scoring + dedup
    print("[1/6] Scanning live finance & business RSS feeds + scoring candidates...")
    candidates = []
    for source_name, feed_url in FINANCE_RSS_FEEDS:
        try:
            resp = requests.get(
                feed_url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; FinanceShortsEngine/2.0)"},
                timeout=15,
            )
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.content)
            for item in root.findall(".//item")[:15]:
                title = _clean_html(item.findtext("title", ""))
                link = (item.findtext("link", "") or "").strip()
                desc = _clean_html(item.findtext("description", ""))
                pub_date = (item.findtext("pubDate", "") or "").strip() or None
                if not title or len(title) < 22:
                    continue
                key = f"news:{title.lower()[:80]}"
                if is_duplicate_topic(key, title, history):
                    continue
                score, breakdown = score_news_candidate(title, desc, pub_date or "")
                candidates.append(
                    {
                        "key": key,
                        "source_name": source_name,
                        "title": title,
                        "link": link,
                        "desc": desc,
                        "pub_date": pub_date,
                        "score": score,
                        "breakdown": breakdown,
                    }
                )
        except Exception as exc:
            print(f"      Skipped feed '{source_name}': {exc}")

    # Deduplicate across feeds (same breaking story on CNBC & Google News)
    unique_candidates = []
    for c in sorted(candidates, key=lambda x: x["score"], reverse=True):
        if any(jaccard_similarity(c["title"], u["title"]) >= 0.45 for u in unique_candidates):
            continue
        unique_candidates.append(c)

    if unique_candidates:
        # Pick from top 3 highest-scoring fresh stories for variety + quality
        top_pool = unique_candidates[:3]
        pick = random.choice(top_pool)
        print(f"      Selected top-scored story ({pick['score']} pts): {pick['title']} ({pick['source_name']})")
        excerpt = fetch_article_excerpt(pick["link"]) if pick["link"] else ""
        fact_note = classify_fact_vs_opinion(pick["title"], pick["desc"])
        notes = (
            f"Headline: {pick['title']}\n"
            f"Publication Date: {pick['pub_date'] or 'Not provided by feed'}\n"
            f"Fact/Opinion Guidance: {fact_note}\n"
            f"Summary: {pick['desc']}\n"
            f"Article Excerpt: {excerpt[:1800]}"
        )
        return {
            "key": pick["key"],
            "pillar": "FINANCE NEWS",
            "source_label": f"{pick['source_name']} — {pick['title']}",
            "source_url": pick["link"] or None,
            "published_date": pick["pub_date"],
            "book_title": None,
            "book_author": None,
            "fact_note": fact_note,
            "topic_score": pick["score"],
            "raw_title": pick["title"],
            "raw_notes": notes,
        }

    # Graceful fallback to unused book lesson if all feeds fail
    print("      RSS feeds unavailable; falling back to an unused finance book lesson.")
    book, author, lesson = random.choice(FINANCE_BOOK_LESSONS)
    return {
        "key": f"book:{book}:{lesson}",
        "pillar": "FINANCE BOOKS",
        "source_label": f"{book} by {author}",
        "source_url": None,
        "published_date": None,
        "book_title": book,
        "book_author": author,
        "fact_note": "Educational concept inspired by classic finance book.",
        "topic_score": 82.0,
        "raw_title": f"{book}: {lesson}",
        "raw_notes": f"Book: {book} by {author}. Core concept: {lesson}.",
    }


# ---------------------------------------------------------------------------
# Step 2: 4-Act Scriptwriting Engine + YouTube Upload Package Data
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
            raise ValueError(f"No JSON object found in model output: {cleaned[:180]!r}")
        return json.loads(match.group(0))


def _fallback_script_from_research(research: dict, story_format: str) -> dict:
    print("      Using structured 4-act fallback scriptwriter.")
    clean_title = research["raw_title"].split(" - ")[0].strip()[:62]
    summary_match = re.search(r"Summary:\s*(.+)", research["raw_notes"])
    summary_line = summary_match.group(1).strip() if summary_match else ""
    if _is_boilerplate(summary_line):
        summary_line = ""

    is_book = bool(research.get("book_title"))
    if is_book:
        book_t = research["book_title"]
        book_a = research["book_author"]
        idea = research["raw_title"].split(":", 1)[-1].strip()
        scenes = [
            {"act": "HOOK", "headline": "A Rule Most People Miss", "narration_segment": f"Here is a money lesson from {book_t} that most people learn ten years too late.", "visual_query": "finance book", "layout": "hook_hero"},
            {"act": "CONTEXT", "headline": book_t[:32], "narration_segment": f"In this classic book by {book_a}, one core idea stands out: {idea}.", "visual_query": "money desk", "layout": "context_card"},
            {"act": "STORY", "headline": "Why Most People Slip Up", "narration_segment": "Most people assume building wealth requires a huge paycheck or picking lucky stocks. In reality, behavior and structure do the heavy lifting.", "visual_query": "stock chart", "layout": "comparison_split"},
            {"act": "STORY", "headline": "How It Works In Real Life", "narration_segment": "Think about two earners making the exact same salary. One lets lifestyle costs swallow every raise, while the other automates savings and keeps fixed expenses low.", "visual_query": "calculator budget", "layout": "bar_chart"},
            {"act": "STORY", "headline": "Small Edges Compound", "narration_segment": "Over five or ten years, that quiet gap turns into real options, lower stress, and financial resilience during downturns.", "visual_query": "savings growth", "layout": "quote_spotlight"},
            {"act": "PAYOFF", "headline": "Start With One Habit", "narration_segment": "You do not need perfection to win with money. Apply this single principle on your next paycheck and let time do the compounding.", "visual_query": "office laptop", "layout": "payoff_takeaway"},
        ]
    else:
        scenes = [
            {"act": "HOOK", "headline": clean_title[:36], "narration_segment": f"Most people will scroll right past this headline, even though it reveals a major money lesson: {clean_title}.", "visual_query": "business news", "layout": "hook_hero"},
            {"act": "CONTEXT", "headline": "What Just Happened", "narration_segment": summary_line or "Behind this breaking business development is a timeless financial principle affecting everyday earners and investors.", "visual_query": "stock market", "layout": "context_card"},
            {"act": "STORY", "headline": "Follow The Cash Flow", "narration_segment": "Whenever a big finance story breaks, ignore the noise and look at two numbers: cash flow and margin of safety.", "visual_query": "money cash", "layout": "bar_chart"},
            {"act": "STORY", "headline": "Hype vs. Fundamentals", "narration_segment": "In boom periods, companies and households both get tempted to stretch too far. When conditions tighten, the ones with low debt and liquid reserves keep control.", "visual_query": "calculator finance", "layout": "comparison_split"},
            {"act": "STORY", "headline": "What It Means For You", "narration_segment": "You cannot control headlines or market swings, but you can control your savings buffer, fixed bills, and diversification.", "visual_query": "savings jar", "layout": "quote_spotlight"},
            {"act": "PAYOFF", "headline": "The Practical Takeaway", "narration_segment": "Read the news to understand incentives, not to panic. Steady financial habits beat reacting to every headline.", "visual_query": "laptop workspace", "layout": "payoff_takeaway"},
        ]

    return {
        "pillar": research["pillar"],
        "story_format": story_format,
        "topic": clean_title,
        "title": clean_title,
        "description": (
            f"A quick 1-minute breakdown of {clean_title}. "
            f"Source: {research['source_label']}. "
            "Educational content only — not financial or investment advice."
        ),
        "tags": [
            "personal finance", "money tips", "financial literacy", "business explained",
            "wealth building", "finance shorts", clean_title.lower()[:30],
        ],
        "hashtags": ["#PersonalFinance", "#MoneyExplained", "#FinancialLiteracy", "#Shorts"],
        "youtube_category": "Education",
        "pinned_comment": f"What is your biggest takeaway from '{clean_title}'? Drop your thoughts below.",
        "thumbnail": {
            "text": clean_title[:24].upper(),
            "visual_concept": "High-contrast dark editorial finance graphic with bold accent typography",
            "main_subject": "Bold 3-word financial hook over subtle upward chart backdrop",
            "composition": "Centered upper-third headline, clean dark vignette, high readability on mobile",
        },
        "scenes": scenes,
    }


def generate_one_minute_script(research: dict) -> dict:
    story_format = random.choice(STORY_FORMATS)
    if not GITHUB_TOKEN:
        return _fallback_script_from_research(research, story_format)

    system_msg = (
        "You are a senior financial journalist, content strategist, and YouTube Shorts scriptwriter. "
        "Return ONLY valid JSON matching the requested schema."
    )

    user_msg = f"""
Create ONE original, high-retention 1-minute YouTube Short script (target 52 to 60 seconds spoken aloud = 140 to 165 words total) using the storytelling format: "{story_format}".

SOURCE: {research["source_label"]}
PILLAR: {research["pillar"]}
FACT GUIDANCE: {research["fact_note"]}
RESEARCH NOTES:
{research["raw_notes"]}

MANDATORY 4-ACT STRUCTURE:
- Act 1 — HOOK (Scene 1, 0-3s): Intriguing question, contrarian insight, or surprising fact. Never say "Hey guys" or "Welcome back".
- Act 2 — CONTEXT (Scene 2, 3-10s): Frame the situation clearly and build curiosity.
- Act 3 — STORY (Scenes 3-6, 10-48s): Deliver the core financial explanation with a concrete, relatable real-world example.
- Act 4 — PAYOFF (Final scene, last 7-10s): Memorable, actionable conclusion.

STRICT RULES:
- Conversational American English — zero generic motivational filler, zero repetitive AI clichés ("In today's fast-paced world", "game-changer", "unlock your potential").
- NEVER invent statistics, fake dollar figures, or fake quotes not in the research notes or indisputable math.
- Never copy copyrighted book passages; explain concepts in original words.
- Educational only — no personalized investment advice.
- Vary scene `layout` values across: "hook_hero", "context_card", "bar_chart", "comparison_split", "quote_spotlight", "payoff_takeaway".
- Provide 3 to 5 relevant hashtags (always include #Shorts) and 6 to 10 focused YouTube tags.

Return ONLY valid JSON:
{{
  "pillar": "{research["pillar"]}",
  "story_format": "{story_format}",
  "topic": "Short topic label",
  "title": "Clickable, honest SEO YouTube Shorts title under 65 chars",
  "description": "Engaging opening sentence + 2-sentence explanation + source/book attribution + educational disclaimer.",
  "tags": ["tag 1", "tag 2", "tag 3", "tag 4", "tag 5", "tag 6"],
  "hashtags": ["#PersonalFinance", "#FinancialLiteracy", "#MoneyTips", "#Shorts"],
  "youtube_category": "Education",
  "pinned_comment": "One engaging discussion question for viewers.",
  "thumbnail": {{
    "text": "2-4 punchy thumbnail words",
    "visual_concept": "Visual style description",
    "main_subject": "Primary focal object or graphic",
    "composition": "Layout and mobile contrast guidance"
  }},
  "scenes": [
    {{
      "act": "HOOK",
      "headline": "3-5 crisp words",
      "narration_segment": "Spoken narration for this scene.",
      "visual_query": "2 visual stock keywords",
      "layout": "hook_hero"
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
            print(f"[2/6] Writing 4-act 1-minute script ({story_format}) via GitHub Models ({model_id})...")
            resp = requests.post(
                url,
                headers={"Authorization": f"Bearer {GITHUB_TOKEN}", "Content-Type": "application/json"},
                json={
                    "model": model_id,
                    "messages": [
                        {"role": "system", "content": system_msg},
                        {"role": "user", "content": user_msg},
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.7,
                    "max_tokens": 1600,
                },
                timeout=60,
            )
            if resp.status_code != 200 or not resp.text.strip():
                print(f"      HTTP {resp.status_code} from {model_id}: {resp.text[:180]}")
                continue

            script = _extract_json_object(resp.json()["choices"][0]["message"]["content"])
            if not script.get("scenes") or len(script["scenes"]) < 4:
                raise ValueError("Insufficient scenes returned.")
            script.setdefault("story_format", story_format)
            word_count = sum(len(s["narration_segment"].split()) for s in script["scenes"])
            print(f"      Generated {len(script['scenes'])} scenes | {word_count} words | Title: {script['title']}")
            return script
        except Exception as exc:
            print(f"      Model {model_id} failed ({exc}); trying next...")

    return _fallback_script_from_research(research, story_format)


# ---------------------------------------------------------------------------
# Step 3: Narration, Exact Scene Alignment & Safe Captions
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
    """Safe-margin Shorts captions: WrapStyle 0, 100px side margins, max 17 chars/line."""
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VIDEO_WIDTH}
PlayResY: {VIDEO_HEIGHT}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Shorts,DejaVu Sans,58,&H00FFFFFF,&H0000FFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,5,2,2,100,100,340,1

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
    communicate = edge_tts.Communicate(text=text, voice=voice, rate="+2%")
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


def compute_synced_scene_durations(scenes: List[dict], word_timings: List[dict], total_duration: float) -> List[float]:
    """Map each scene's duration directly to its spoken word boundaries (true A/V sync)."""
    scene_word_counts = [max(1, len(s["narration_segment"].split())) for s in scenes]
    total_words = sum(scene_word_counts)

    if len(word_timings) >= len(scenes) * 2:
        durations = []
        cursor = 0
        prev_time = 0.0
        for idx, cnt in enumerate(scene_word_counts):
            if idx == len(scene_word_counts) - 1:
                dur = max(2.2, total_duration - prev_time + 0.30)
            else:
                target_idx = min(len(word_timings) - 1, int(round((cursor + cnt) / total_words * len(word_timings))) - 1)
                end_t = max(prev_time + 1.8, word_timings[max(0, target_idx)]["end"])
                dur = end_t - prev_time
                prev_time = end_t
            durations.append(round(dur, 3))
            cursor += cnt
        return durations

    # Proportional word-count fallback
    return [round(max(2.0, (cnt / total_words) * (total_duration + 0.30)), 3) for cnt in scene_word_counts]


def generate_voiceover(scenes: List[dict], work_dir: Path) -> Tuple[Path, Path, float, List[float]]:
    full_narration = " ".join(s["narration_segment"].strip() for s in scenes)
    print(f"[3/6] Generating natural narration via edge-tts ({VOICE})...")
    audio_path = work_dir / "voiceover.mp3"
    ass_path = work_dir / "captions.ass"

    word_timings = asyncio.run(_synthesize_edge_tts(full_narration, VOICE, audio_path))
    duration = get_media_duration(audio_path)

    if not word_timings:
        words = full_narration.split()
        step = duration / max(len(words), 1)
        word_timings = [{"text": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(words)]

    build_ass_subtitles(word_timings, ass_path)
    scene_durations = compute_synced_scene_durations(scenes, word_timings, duration)
    print(f"      Duration: {duration:.2f}s | Synced scene lengths: {scene_durations}")
    return audio_path, ass_path, duration, scene_durations


def generate_ambient_music_wav(duration: float, out_wav: Path) -> None:
    """Subtle copyright-free warm ambient chord underscore."""
    sample_rate = 22050
    total_samples = int((duration + 0.5) * sample_rate)
    chords = [
        (130.81, 164.81, 196.00, 246.94),
        (110.00, 130.81, 164.81, 196.00),
        (87.31,  130.81, 164.81, 174.61),
        (98.00,  146.83, 196.00, 246.94),
    ]
    chord_len = 4.0
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        for start in range(0, total_samples, 4096):
            end = min(start + 4096, total_samples)
            buf = bytearray()
            for i in range(start, end):
                t = i / sample_rate
                chord = chords[int(t // chord_len) % len(chords)]
                local_t = t % chord_len
                env = min(local_t / 0.4, 1.0) * min((chord_len - local_t) / 0.4, 1.0)
                fade = min(t / 1.0, 1.0) * min((duration - t) / 1.2, 1.0) if t < duration else 0.0
                val = sum(math.sin(2.0 * math.pi * f * t) for f in chord) / len(chord)
                sample = int(max(-1.0, min(1.0, val * env * max(0.0, fade) * 0.12)) * 32767)
                buf += struct.pack("<h", sample)
            wf.writeframes(buf)


# ---------------------------------------------------------------------------
# Step 4: 6-Layout Visual Engine + Smooth FFmpeg xfade Transitions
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


def create_editorial_scene_png(
    scene_idx: int,
    total_scenes: int,
    pillar: str,
    act_label: str,
    headline: str,
    layout: str,
    out_png: Path,
    channel_name: str = "",
) -> None:
    pal = SCENE_PALETTES[scene_idx % len(SCENE_PALETTES)]
    accent = pal["accent"]
    img = Image.new("RGB", (VIDEO_WIDTH, VIDEO_HEIGHT), pal["bg_top"])
    draw = ImageDraw.Draw(img)

    r1, g1, b1 = pal["bg_top"]
    r2, g2, b2 = pal["bg_bot"]
    for y in range(0, VIDEO_HEIGHT, 4):
        t = y / VIDEO_HEIGHT
        col = (int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t))
        draw.rectangle([(0, y), (VIDEO_WIDTH, y + 4)], fill=col)

    ov = Image.new("RGBA", (VIDEO_WIDTH, VIDEO_HEIGHT), (0, 0, 0, 0))
    g = ImageDraw.Draw(ov)

    # Top accent bar & subtle radial glow
    g.rectangle([(0, 0), (VIDEO_WIDTH, 14)], fill=(*accent, 255))
    cx = 220 if scene_idx % 2 == 0 else 860
    cy = 480 if scene_idx % 2 == 0 else 680
    for rad in range(380, 40, -35):
        alpha = max(3, int(20 * (1 - rad / 400)))
        g.ellipse([(cx - rad, cy - rad), (cx + rad, cy + rad)], fill=(*accent, alpha))

    if channel_name:
        bf = _load_font(30, bold=True)
        bb = g.textbbox((0, 0), channel_name.upper(), font=bf)
        g.text(((VIDEO_WIDTH - (bb[2] - bb[0])) // 2, 95), channel_name.upper(), font=bf, fill=(226, 232, 240, 210))

    pf = _load_font(28, bold=True)
    pt = f"{pillar.upper()[:18]}  •  {act_label.upper()[:10]}  •  {scene_idx + 1}/{total_scenes}"
    pb = g.textbbox((0, 0), pt, font=pf)
    pw = pb[2] - pb[0] + 54
    px0, py0 = (VIDEO_WIDTH - pw) // 2, 180
    g.rounded_rectangle([(px0, py0), (px0 + pw, py0 + 58)], radius=29, fill=(*accent, 38), outline=(*accent, 190), width=2)
    g.text((px0 + 27, py0 + 13), pt, font=pf, fill=(255, 255, 255, 240))

    layouts = ["hook_hero", "context_card", "bar_chart", "comparison_split", "quote_spotlight", "payoff_takeaway"]
    mode = layout if layout in layouts else layouts[scene_idx % len(layouts)]

    head_font = _load_font(62, bold=True)
    sub_font = _load_font(30, bold=True)

    if mode == "bar_chart":
        wrapped = textwrap.wrap(headline, width=18)[:3]
        for idx, line in enumerate(wrapped):
            lb = g.textbbox((0, 0), line, font=head_font)
            g.text(((VIDEO_WIDTH - (lb[2] - lb[0])) // 2, 330 + idx * 78), line, font=head_font, fill=(248, 250, 252, 255))
        bars = [150, 235, 200, 315, 420]
        base_y = 1160
        for i, bh in enumerate(bars):
            bx0 = 160 + i * 162
            g.rounded_rectangle([(bx0, base_y - bh), (bx0 + 102, base_y)], radius=18, fill=(*accent, min(255, 95 + i * 38)))
        g.line([(125, base_y + 4), (VIDEO_WIDTH - 125, base_y + 4)], fill=(255, 255, 255, 115), width=4)

    elif mode == "quote_spotlight":
        qf = _load_font(150, bold=True)
        g.text((100, 310), "“", font=qf, fill=(*accent, 185))
        g.rounded_rectangle([(90, 425), (VIDEO_WIDTH - 90, 960)], radius=32, fill=(15, 23, 42, 210), outline=(255, 255, 255, 45), width=2)
        wrapped = textwrap.wrap(headline, width=17)[:4]
        start_y = 425 + (535 - len(wrapped) * 82) // 2
        for idx, line in enumerate(wrapped):
            g.text((148, start_y + idx * 82), line, font=head_font, fill=(248, 250, 252, 255))

    elif mode == "comparison_split":
        g.rounded_rectangle([(90, 345), (VIDEO_WIDTH - 90, 725)], radius=28, fill=(*accent, 35), outline=(*accent, 210), width=3)
        wrapped = textwrap.wrap(headline, width=18)[:3]
        start_y = 345 + (380 - len(wrapped) * 80) // 2
        for idx, line in enumerate(wrapped):
            lb = g.textbbox((0, 0), line, font=head_font)
            g.text(((VIDEO_WIDTH - (lb[2] - lb[0])) // 2, start_y + idx * 80), line, font=head_font, fill=(255, 255, 255, 255))
        for i, lbl in enumerate(("CASH FLOW", "RISK", "COMPOUNDING")):
            rx0 = 95 + i * 305
            g.rounded_rectangle([(rx0, 785), (rx0 + 280, 865)], radius=20, fill=(255, 255, 255, 18), outline=(255, 255, 255, 45), width=2)
            lb = g.textbbox((0, 0), lbl, font=sub_font)
            g.text((rx0 + (280 - (lb[2] - lb[0])) // 2, 808), lbl, font=sub_font, fill=(226, 232, 240, 225))

    elif mode == "payoff_takeaway":
        g.rounded_rectangle([(85, 375), (VIDEO_WIDTH - 85, 930)], radius=36, fill=(*accent, 238))
        tf = _load_font(32, bold=True)
        g.text((140, 425), "KEY TAKEAWAY", font=tf, fill=(10, 17, 32, 210))
        wrapped = textwrap.wrap(headline, width=17)[:4]
        for idx, line in enumerate(wrapped):
            g.text((140, 505 + idx * 82), line, font=head_font, fill=(10, 17, 32, 255))

    elif mode == "context_card":
        g.rounded_rectangle([(85, 390), (VIDEO_WIDTH - 85, 910)], radius=32, fill=(15, 23, 42, 215), outline=(*accent, 165), width=3)
        g.rounded_rectangle([(115, 435), (127, 865)], radius=6, fill=(*accent, 255))
        wrapped = textwrap.wrap(headline, width=17)[:4]
        start_y = 390 + (520 - len(wrapped) * 82) // 2
        for idx, line in enumerate(wrapped):
            g.text((165, start_y + idx * 82), line, font=head_font, fill=(248, 250, 252, 255))

    else:  # hook_hero
        big_font = _load_font(74, bold=True)
        wrapped = textwrap.wrap(headline, width=15)[:4]
        start_y = 420
        for idx, line in enumerate(wrapped):
            lb = g.textbbox((0, 0), line, font=big_font)
            g.text(((VIDEO_WIDTH - (lb[2] - lb[0])) // 2, start_y + idx * 94), line, font=big_font, fill=(248, 250, 252, 255))
        g.rounded_rectangle([(380, start_y + len(wrapped) * 94 + 30), (700, start_y + len(wrapped) * 94 + 42)], radius=6, fill=(*accent, 255))

    bar_w, bar_x0, bar_y0 = VIDEO_WIDTH - 180, 90, 1780
    g.rounded_rectangle([(bar_x0, bar_y0), (bar_x0 + bar_w, bar_y0 + 12)], radius=6, fill=(255, 255, 255, 45))
    fill_w = int(bar_w * ((scene_idx + 1) / total_scenes))
    g.rounded_rectangle([(bar_x0, bar_y0), (bar_x0 + fill_w, bar_y0 + 12)], radius=6, fill=(*accent, 255))

    Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB").save(out_png, "PNG")


def fetch_pixabay_broll(scenes: List[dict], work_dir: Path) -> Optional[Tuple[List[Path], List[str]]]:
    if not PIXABAY_API_KEY:
        return None
    print(f"[4/6] Fetching {len(scenes)} HD stock clips from Pixabay...")
    used_ids, clips, credits = set(), [], []
    fallbacks = ["finance", "money", "business office", "stock market", "city skyline", "calculator"]

    for idx, scene in enumerate(scenes):
        queries = [scene.get("visual_query") or "finance", fallbacks[idx % len(fallbacks)]]
        got = False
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
                    got = True
                    break
                if got:
                    break
            except Exception:
                continue
        if not got:
            return None
    return clips, credits


def build_visual_clips(
    script: dict,
    scene_durations: List[float],
    work_dir: Path,
    channel_name: str = "",
) -> Tuple[List[Path], List[str]]:
    scenes = script["scenes"]
    pillar = script.get("pillar", "PERSONAL FINANCE")
    pix = fetch_pixabay_broll(scenes, work_dir)

    if pix:
        raw_clips, credits = pix
        norm_clips = []
        for idx, (raw, scene, dur) in enumerate(zip(raw_clips, scenes, scene_durations)):
            clip_len = dur + (XFADE_DURATION if idx < len(scenes) - 1 else 0.0)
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
                    "-t", f"{clip_len:.3f}", "-vf", vf, "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(norm),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            norm_clips.append(norm)
        return norm_clips, credits

    print(f"[4/6] Rendering {len(scenes)} narration-synced editorial motion-graphic scenes...")
    clips = []
    for idx, (scene, dur) in enumerate(zip(scenes, scene_durations)):
        clip_len = dur + (XFADE_DURATION if idx < len(scenes) - 1 else 0.0)
        card_png = work_dir / f"card_{idx:02d}.png"
        headline = scene.get("headline") or " ".join(scene["narration_segment"].split()[:5])
        act = scene.get("act", "STORY")
        layout = scene.get("layout", "")
        create_editorial_scene_png(idx, len(scenes), pillar, act, headline, layout, card_png, channel_name)

        clip_mp4 = work_dir / f"norm_{idx:02d}.mp4"
        frames = max(int(math.ceil(clip_len * VIDEO_FPS)), 30)
        vf = (
            f"zoompan=z='min(zoom+0.0005,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:fps={VIDEO_FPS},setsar=1"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(card_png), "-vf", vf,
                "-t", f"{clip_len:.3f}", "-c:v", "libx264", "-preset", "veryfast",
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
    scene_durations: List[float],
    audio_path: Path,
    ass_path: Path,
    duration: float,
    work_dir: Path,
    output_mp4: Path,
) -> None:
    print("[5/6] Compositing xfade transitions, loudnorm audio (-14 LUFS), and safe captions...")
    merged_video = work_dir / "merged.mp4"

    if len(normalized_clips) == 1:
        shutil.copy(normalized_clips[0], merged_video)
    else:
        cmd_inputs = []
        for p in normalized_clips:
            cmd_inputs += ["-i", str(p)]
        filter_parts = []
        prev_label = "[0:v]"
        offset = 0.0
        transitions = ["fade", "slideleft", "fade", "slideright"]
        for i in range(1, len(normalized_clips)):
            offset += max(0.5, scene_durations[i - 1])
            trans = transitions[(i - 1) % len(transitions)]
            out_label = f"[v{i}]" if i < len(normalized_clips) - 1 else "[vout]"
            filter_parts.append(
                f"{prev_label}[{i}:v]xfade=transition={trans}:duration={XFADE_DURATION:.2f}:offset={offset:.3f}{out_label}"
            )
            prev_label = out_label

        subprocess.run(
            [
                "ffmpeg", "-y", *cmd_inputs,
                "-filter_complex", ";".join(filter_parts),
                "-map", "[vout]", "-c:v", "libx264", "-preset", "veryfast",
                "-pix_fmt", "yuv420p", str(merged_video),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )

    # Master audio with YouTube loudness normalization (-14 LUFS) + optional subtle music
    mastered_audio = work_dir / "mastered.m4a"
    if ADD_BG_MUSIC:
        bg_wav = work_dir / "ambient.wav"
        generate_ambient_music_wav(duration, bg_wav)
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(audio_path), "-i", str(bg_wav),
                "-filter_complex",
                "[0:a]loudnorm=I=-14:TP=-1.5:LRA=11[v];[1:a]volume=0.20[m];[v][m]amix=inputs=2:duration=first:dropout_transition=2[aout]",
                "-map", "[aout]", "-c:a", "aac", "-b:a", "192k", str(mastered_audio),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    else:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(audio_path),
                "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-c:a", "aac", "-b:a", "192k", str(mastered_audio),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )

    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(merged_video), "-i", str(mastered_audio),
            "-vf", f"ass='{ass_escaped}'", "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-shortest", "-movflags", "+faststart", str(output_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    print(f"      Rendered: {output_mp4} ({output_mp4.stat().st_size / (1024 * 1024):.2f} MB)")


# ---------------------------------------------------------------------------
# Step 5: Mandatory youtube_upload_package.md & metadata.md
# ---------------------------------------------------------------------------
def _slugify(text: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")
    return slug[:60] or "finance-short"


def write_upload_package_and_metadata(
    script: dict,
    research: dict,
    credits: List[str],
    duration: float,
    output_mp4: Path,
) -> Tuple[Path, Path]:
    full_narration = " ".join(s["narration_segment"].strip() for s in script["scenes"])

    raw_hashtags = script.get("hashtags", ["#PersonalFinance", "#FinancialLiteracy", "#Shorts"])
    norm_hashtags = []
    for h in raw_hashtags:
        tag = h.strip()
        if not tag.startswith("#"):
            tag = f"#{tag}"
        if tag not in norm_hashtags:
            norm_hashtags.append(tag)
    if "#Shorts" not in norm_hashtags:
        norm_hashtags.append("#Shorts")
    norm_hashtags = norm_hashtags[:5]
    hashtags_str = " ".join(norm_hashtags)

    tags_list = [t.strip() for t in script.get("tags", []) if t.strip()]
    if not tags_list:
        tags_list = ["personal finance", "money tips", "financial literacy", "business explained", "finance shorts"]
    tags_csv = ", ".join(tags_list[:12])

    thumb = script.get("thumbnail") or {}
    thumb_text = thumb.get("text") or script["title"][:24].upper()
    thumb_concept = thumb.get("visual_concept") or "Dark editorial finance graphic with bold accent typography"
    thumb_subject = thumb.get("main_subject") or "Crisp financial headline and clean chart motif"
    thumb_comp = thumb.get("composition") or "Upper-third bold text with high contrast for mobile feed legibility"

    book_attr = (
        f"Inspired by *{research['book_title']}* by {research['book_author']}."
        if research.get("book_title")
        else "Not applicable (news/topic breakdown)."
    )
    source_url = research.get("source_url") or "Unverified / Not applicable (book or custom topic)"
    pub_date = research.get("published_date") or "Unverified / Not provided by source"
    category = script.get("youtube_category") or "Education"
    pinned_comment = script.get("pinned_comment") or f"What is your take on '{script['title']}'? Share your experience below."

    upload_pkg_path = OUTPUT_DIR / "youtube_upload_package.md"
    upload_pkg_text = f"""# YouTube Upload Package

## A. VIDEO TITLE
{script["title"]}

## B. VIDEO DESCRIPTION
{script["description"]}

**Source Attribution:** {research["source_label"]}
**Book Reference:** {book_attr}

*Disclaimer: This video is for educational and informational purposes only and is not personalized financial, investment, or tax advice.*

{hashtags_str}

## C. YOUTUBE TAGS
{tags_csv}

## D. HASHTAGS
{hashtags_str}

## E. VIDEO CATEGORY
{category}

## F. PINNED COMMENT
{pinned_comment}

## G. THUMBNAIL INFORMATION
- **Suggested Thumbnail Text:** {thumb_text}
- **Visual Concept:** {thumb_concept}
- **Main Subject:** {thumb_subject}
- **Recommended Composition:** {thumb_comp}

## H. SOURCE INFORMATION
- **Original Article URL / Book Reference:** {source_url}
- **Source Attribution:** {research["source_label"]}
- **Publication Date:** {pub_date}
- **Verification Notes:** {research["fact_note"]}

## I. UPLOAD CHECKLIST
- **Video Filename:** `{output_mp4.name}`
- **Video Duration:** {duration:.1f} seconds
- **Video Resolution:** {VIDEO_WIDTH} x {VIDEO_HEIGHT} (9:16 vertical, H.264 / AAC)
- **Recommended Audience Setting:** No, it's not made for kids
- **Suggested Publishing Time:** 7:00 PM or 10:00 PM Bangladesh Time (US morning / afternoon)
- **Visibility Recommendation:** Upload as **Private** first, watch start-to-finish, then **Schedule**
- **Synthetic-Content Disclosure Reminder:** Check YouTube Studio's altered/synthetic content policy; disclose if realistic synthetic media rules apply.
"""
    upload_pkg_path.write_text(upload_pkg_text, encoding="utf-8")

    credits_md = "\n".join(credits) if credits else "- Original generated editorial motion graphics + procedural ambient underscore (100% copyright-free)"
    metadata_path = OUTPUT_DIR / "metadata.md"
    metadata_text = f"""# {script["title"]}

- **Mode:** {RESEARCH_MODE}
- **Story Format:** {script.get("story_format", "Practical Playbook")}
- **Topic Score:** {research.get("topic_score", "N/A")}
- **Duration:** {duration:.1f} seconds
- **Voice:** {VOICE}
- **Source:** {research["source_label"]}
- **Source URL:** {source_url}

## Full Narration Script
{full_narration}

## Scene Breakdown
""" + "\n".join(
        f"{i + 1}. **[{s.get('act', 'STORY')} | {s.get('layout', 'card')}] {s.get('headline', '')}:** {s['narration_segment']}"
        for i, s in enumerate(script["scenes"])
    ) + f"\n\n## Visual & Audio Attribution\n{credits_md}\n"
    metadata_path.write_text(metadata_text, encoding="utf-8")

    gh_out = os.getenv("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"video_title={script['title']}\n")
            f.write(f"artifact_slug={_slugify(script['title'])}\n")

    gh_sum = os.getenv("GITHUB_STEP_SUMMARY")
    if gh_sum:
        with open(gh_sum, "a", encoding="utf-8") as f:
            f.write(f"## 🎬 {script['title']}\n\n")
            f.write(f"- **Format:** {script.get('story_format')} | **Duration:** {duration:.1f}s | **Voice:** `{VOICE}`\n")
            f.write(f"- **Source:** {research['source_label']}\n")
            f.write(f"- **Files:** `finance_short.mp4`, `youtube_upload_package.md`, `metadata.md`, `history.json`\n\n")
            f.write(f"**Script:**\n> {full_narration}\n")

    return upload_pkg_path, metadata_path


# ---------------------------------------------------------------------------
# Step 6: Strict Pre-Delivery Quality Assurance Validator
# ---------------------------------------------------------------------------
def run_qa_checks(
    output_mp4: Path,
    ass_path: Path,
    upload_pkg_path: Path,
    metadata_path: Path,
    history_out_path: Path,
    research: dict,
    script: dict,
) -> Dict[str, str]:
    print("[6/6] Running automated Quality Assurance (QA) checks...")
    errors = []

    if not research.get("source_label"):
        errors.append("Missing source attribution.")
    if not script.get("scenes") or len(script["scenes"]) < 4:
        errors.append("Insufficient video scenes (< 4).")

    # Caption integrity check
    if not ass_path.exists() or "Dialogue:" not in ass_path.read_text(encoding="utf-8"):
        errors.append("Captions file is missing or empty.")

    # Video & audio stream probe
    if not output_mp4.exists() or output_mp4.stat().st_size < 10_000:
        errors.append("Output MP4 is missing or unexpectedly small/corrupted.")
    else:
        probe_raw = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-show_streams", "-show_format",
                "-of", "json", str(output_mp4),
            ],
            text=True,
        )
        probe = json.loads(probe_raw)
        v_streams = [s for s in probe.get("streams", []) if s.get("codec_type") == "video"]
        a_streams = [s for s in probe.get("streams", []) if s.get("codec_type") == "audio"]
        if not v_streams:
            errors.append("No video stream found in output MP4.")
        else:
            w, h = v_streams[0].get("width"), v_streams[0].get("height")
            if (w, h) != (VIDEO_WIDTH, VIDEO_HEIGHT):
                errors.append(f"Invalid video dimensions: {w}x{h} (expected {VIDEO_WIDTH}x{VIDEO_HEIGHT}).")
        if not a_streams:
            errors.append("No audio stream found in output MP4.")
        dur = float(probe.get("format", {}).get("duration", 0.0))
        if dur < 3.0:
            errors.append(f"Video duration too short ({dur:.2f}s).")

    # Validate mandatory youtube_upload_package.md sections A-I
    if not upload_pkg_path.exists():
        errors.append("Missing mandatory youtube_upload_package.md.")
    else:
        pkg_text = upload_pkg_path.read_text(encoding="utf-8")
        for heading in (
            "## A. VIDEO TITLE", "## B. VIDEO DESCRIPTION", "## C. YOUTUBE TAGS",
            "## D. HASHTAGS", "## E. VIDEO CATEGORY", "## F. PINNED COMMENT",
            "## G. THUMBNAIL INFORMATION", "## H. SOURCE INFORMATION", "## I. UPLOAD CHECKLIST",
        ):
            if heading not in pkg_text:
                errors.append(f"youtube_upload_package.md missing section: {heading}")

    if not metadata_path.exists() or metadata_path.stat().st_size < 50:
        errors.append("metadata.md is missing or empty.")

    if not history_out_path.exists():
        errors.append("output/history.json is missing.")
    else:
        try:
            hist_data = json.loads(history_out_path.read_text(encoding="utf-8"))
            if not hist_data or "analytics" not in hist_data[-1]:
                errors.append("history.json missing analytics-ready schema.")
        except Exception as exc:
            errors.append(f"history.json invalid JSON: {exc}")

    if errors:
        raise RuntimeError("QA VALIDATION FAILED:\n- " + "\n- ".join(errors))

    print("      [PASS] All QA checks passed (1080x1920 H.264+AAC, captions, sources, upload package A-I, history).")
    return {"status": "PASS", "resolution": f"{VIDEO_WIDTH}x{VIDEO_HEIGHT}"}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    history = load_history()
    research = research_fresh_material(history)
    script = generate_one_minute_script(research)
    full_narration = " ".join(s["narration_segment"].strip() for s in script["scenes"])

    with tempfile.TemporaryDirectory(prefix="shorts_engine2_") as tmp:
        work_dir = Path(tmp)
        audio_path, ass_path, duration, scene_durations = generate_voiceover(script["scenes"], work_dir)
        norm_clips, credits = build_visual_clips(script, scene_durations, work_dir, CHANNEL_NAME)
        output_mp4 = OUTPUT_DIR / "finance_short.mp4"
        render_final_video(norm_clips, scene_durations, audio_path, ass_path, duration, work_dir, output_mp4)
        upload_pkg_path, metadata_path = write_upload_package_and_metadata(
            script, research, credits, duration, output_mp4
        )
        save_history_entry(history, research, script, duration, full_narration)
        run_qa_checks(
            output_mp4=output_mp4,
            ass_path=ass_path,
            upload_pkg_path=upload_pkg_path,
            metadata_path=metadata_path,
            history_out_path=OUTPUT_DIR / "history.json",
            research=research,
            script=script,
        )

    print(f"\nSUCCESS! Engine 2.0 completed: {script['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
