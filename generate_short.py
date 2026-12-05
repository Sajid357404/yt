#!/usr/bin/env python3
"""
Finance Shorts & Long-Form Engine 2.5 — Dual-Format Automated Media Engine
Supports BOTH:
  - Short (1-Min 9:16, 1080x1920): Fast-paced 4-act Short with burned-in captions
  - Long-Form (8-10 Min 16:9, 1920x1080): 6-chapter deep dive with YouTube
    Chapter timestamps, toggleable subtitles.srt, landscape Pixabay HD B-roll
    or 16:9 editorial chapter slides, and -14 LUFS audio mastering.

Strict Anti-Merge & Anti-Repeat:
  - Both formats share one global history.json with token-Jaccard similarity
    deduplication so a concept used in a Short is NEVER repeated in a Long-Form
    video (and vice versa).
"""

import asyncio
import base64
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
import time
import uuid
import textwrap
import wave
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import edge_tts
import requests
from PIL import Image, ImageDraw, ImageFont

try:
    from reliability_guard import atomic_write_json, check_required_env, log_event, safe_load_json, update_system_health_report
    from fact_checker import verify_script_claims
    from storytelling_engine import check_script_originality, get_recent_openings, pick_fresh_archetype
    from quality_inspector import inspect_thumbnail, inspect_video_package
    from content_intelligence import analyze_performance_and_recommend
    HAS_EXCELLENCE_MODULES = True
except ImportError:
    HAS_EXCELLENCE_MODULES = False

RUN_TRACE: Dict[str, Any] = {
    "correlation_id": uuid.uuid4().hex[:10],
    "request_seq": 0,
    "script_attempts": [],
    "script_winner": "",
    "second_mind_script": {"status": "NOT_RUN", "provider": "", "changes": []},
    "second_mind_vision": {"status": "NOT_RUN", "frames_sent": 0, "reason": ""},
}

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
VIDEO_FORMAT = os.getenv("VIDEO_FORMAT", "Short (1-Min 9:16)").strip()
IS_LONG_FORM = "long" in VIDEO_FORMAT.lower()

RESEARCH_MODE = os.getenv("RESEARCH_MODE", "Live Finance News (Auto)").strip()
CUSTOM_INPUT = os.getenv("CUSTOM_INPUT", "").strip()
VOICE_RAW = os.getenv("SHORT_VOICE", "en-US-AndrewNeural").strip()
VOICE = VOICE_RAW.split()[0]
CHANNEL_NAME = os.getenv("CHANNEL_NAME", "").strip()
ADD_BG_MUSIC = os.getenv("ADD_BG_MUSIC", "true").strip().lower() == "true"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "").strip()

OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "output"))
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_FILE = Path(os.getenv("HISTORY_FILE", "history.json"))

VIDEO_WIDTH = 1920 if IS_LONG_FORM else 1080
VIDEO_HEIGHT = 1080 if IS_LONG_FORM else 1920
VIDEO_FPS = 24 if IS_LONG_FORM else 30
XFADE_DURATION = 0.25

FINANCE_RSS_FEEDS = [
    ("CNBC Personal Finance", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=21324812"),
    ("CNBC Business", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10001147"),
    ("CNBC Economy", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"),
    ("CNBC Investing", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=15839069"),
    ("Yahoo Finance News", "https://finance.yahoo.com/news/rssindex"),
    ("Google News Personal Finance", "https://news.google.com/rss/search?q=personal+finance+OR+investing+tips+OR+money+habits&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Business Strategy", "https://news.google.com/rss/search?q=how+company+makes+money+OR+business+strategy+earnings&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Macroeconomics", "https://news.google.com/rss/search?q=inflation+OR+central+bank+OR+interest+rates+OR+GDP+economy&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Global Economics", "https://news.google.com/rss/search?q=housing+market+OR+labor+market+OR+global+trade+economics&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Startups & Tech Business", "https://news.google.com/rss/search?q=startup+business+model+OR+tech+company+revenue+profit&hl=en-US&gl=US&ceid=US:en"),
]

# Massive 20,000+ Topic Pool via Free Public Wikipedia Economics, Business & Finance Categories
WIKIPEDIA_TOPIC_CATEGORIES = [
    "Category:Personal_finance",
    "Category:Behavioral_economics",
    "Category:Corporate_finance",
    "Category:Business_models",
    "Category:Economic_bubbles",
    "Category:Financial_crises",
    "Category:Macroeconomics",
    "Category:Microeconomics",
    "Category:Investment",
    "Category:Entrepreneurship",
    "Category:Economic_history",
    "Category:Monetary_economics",
    "Category:International_trade",
    "Category:Financial_markets",
    "Category:Business_terms",
    "Category:Market_failure",
    "Category:Financial_scandals",
    "Category:Consumer_behaviour",
    "Category:Economic_crises",
    "Category:Marketing",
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

# Bite-sized Short book lessons (60 concepts)
FINANCE_BOOK_LESSONS = [
    ("The Psychology of Money", "Morgan Housel", "Wealth is what you do NOT see — looking rich vs. building real financial freedom"),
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
    ("I Will Teach You to Be Rich", "Ramit Sethi", "Focus on $30,000 financial decisions instead of stressing over $3 coffees"),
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
    ("The Total Money Makeover", "Dave Ramsey", "Why a starter emergency fund stops unexpected bills from becoming credit card debt"),
    ("Good to Great", "Jim Collins", "The flywheel effect — how consistent, boring improvements create unstoppable business momentum"),
    ("Good to Great", "Jim Collins", "The Hedgehog Concept — focusing on the overlap of what you do best and what drives profit"),
    ("The Lean Startup", "Eric Ries", "Minimum Viable Product — validating what customers will actually pay for before overspending"),
    ("The Lean Startup", "Eric Ries", "Vanity metrics vs. real business numbers — why pageviews mean nothing without retention"),
    ("Influence", "Robert Cialdini", "Scarcity and urgency tactics — how countdown timers push shoppers into impulse purchases"),
    ("Influence", "Robert Cialdini", "Social proof in marketing — why reviews and crowd behavior shape how we spend money"),
    ("Poor Charlie's Almanack", "Charlie Munger", "Inversion — listing the habits that guarantee staying broke and systematically avoiding them"),
]

# Separate Long-Form Deep-Dive Curriculum (distinct multi-chapter documentary topics!)
LONG_FORM_DEEP_DIVES = [
    ("Complete Guide to Personal Finance Architecture", "Financial Education Series", "How to build a bulletproof personal finance system from scratch: cash-flow triage, emergency tiers, debt payoff math, automated investing, and tax-aware habits"),
    ("How Subscription & Membership Business Models Print Cash", "Business Strategy Deep Dive", "Why companies like Costco, Amazon Prime, and SaaS platforms earn predictable recurring cash flow — unit economics, churn, and pricing psychology"),
    ("The Complete Psychology of Debt & Credit Systems", "Personal Finance Deep Dive", "How credit card APRs, amortization schedules, minimum payments, and credit utilization work behind the scenes — plus a step-by-step escape blueprint"),
    ("How Compound Interest Actually Works Over 30 Years", "Wealth Education Deep Dive", "The real math of compounding: why the first decade feels slow, why starting early beats contributing double later, and how fees and inflation erode returns"),
    ("Behavioral Economics: 7 Cognitive Biases Costing You Money", "Behavioral Finance Deep Dive", "A deep tour of loss aversion, anchoring, mental accounting, present bias, sunk cost fallacy, herd mentality, and lifestyle inflation — with practical defenses"),
    ("How Great Businesses Build Economic Moats", "Business Strategy Deep Dive", "Network effects, switching costs, scale economies, intangible brand power, and cost advantages explained through clear real-world business mechanics"),
    ("Inflation, Purchasing Power & Protecting Long-Term Savings", "Macro & Money Deep Dive", "Why cash loses value quietly over decades, how CPI and real returns work, and how households think about productive assets vs. liquid reserves"),
    ("From First Paycheck to Financial Independence: A Practical Roadmap", "Wealth Education Deep Dive", "Savings rate math, the 4 percent withdrawal framework, sequence-of-returns risk, and building optionality without extreme deprivation"),
    ("Cash Flow vs. Profit: Why Profitable Businesses Still Go Bankrupt", "Business Mechanics Deep Dive", "Working capital, inventory traps, accounts receivable delays, and why cash conversion cycles separate surviving companies from collapsed startups"),
    ("The Hidden Math of Lifestyle Inflation & High-Income Traps", "Personal Finance Deep Dive", "Why earning six figures still leaves many households paycheck-to-paycheck — fixed-cost lock-in, status spending, and designing a low-overhead life"),
    ("Index Investing vs. Active Stock Picking: What Decades of Evidence Show", "Investing Fundamentals Deep Dive", "Expense ratios, survivorship bias, market concentration, turnover taxes, and why simple diversified portfolios beat complexity for most people"),
    ("How Modern Digital Banks, Payment Networks & Fintechs Make Money", "Business Strategy Deep Dive", "Interchange fees, net interest margin, float income, and payment rails explained in plain English so you understand every swipe"),
]

SCENE_PALETTES = [
    {"bg_top": (10, 15, 26), "bg_bot": (18, 29, 48), "accent": (16, 185, 129)},
    {"bg_top": (16, 16, 24), "bg_bot": (30, 28, 44), "accent": (245, 158, 11)},
    {"bg_top": (8, 18, 30),  "bg_bot": (15, 34, 54), "accent": (56, 189, 248)},
    {"bg_top": (15, 19, 28), "bg_bot": (26, 36, 50), "accent": (244, 114, 182)},
    {"bg_top": (11, 18, 22), "bg_bot": (19, 36, 38), "accent": (45, 212, 191)},
    {"bg_top": (15, 16, 24), "bg_bot": (28, 30, 48), "accent": (167, 139, 250)},
]


# ---------------------------------------------------------------------------
# Global History & Cross-Format Deduplication (Prevents Shorts/Long Overlap!)
# ---------------------------------------------------------------------------
def _tokenize(text: str) -> set:
    words = re.findall(r"[a-z0-9]{3,}", (text or "").lower())
    return {w for w in words if w not in STOPWORDS}


def jaccard_similarity(a: str, b: str) -> float:
    ta, tb = _tokenize(a), _tokenize(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def is_duplicate_topic(candidate_key: str, candidate_title: str, history: List[dict], threshold: float = 0.45) -> bool:
    """Checks BOTH Shorts and Long-Form history so concepts never merge or repeat."""
    cand_key_low = candidate_key.lower()
    for item in history:
        if item.get("key", "").lower() == cand_key_low:
            return True
        prev_title = item.get("title", "") or item.get("topic", "")
        if prev_title and jaccard_similarity(candidate_title, prev_title) >= threshold:
            return True
    return False


def load_history() -> List[dict]:
    if HAS_EXCELLENCE_MODULES:
        data = safe_load_json(HISTORY_FILE, [])
        return data if isinstance(data, list) else []
    if HISTORY_FILE.exists():
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []
    return []


def get_recent_used_media(history: List[dict], lookback: int = 100) -> set:
    used = set()
    for h in (history[-lookback:] if history else []):
        for mid in (h.get("media_ids") or []):
            used.add(str(mid))
    return used


def save_history_entry(
    history: List[dict],
    research: dict,
    script: dict,
    duration_sec: float,
    full_narration: str,
    media_ids: Optional[List[str]] = None,
) -> dict:
    entry = {
        "id": f"{'long' if IS_LONG_FORM else 'short'}-{len(history) + 1:04d}",
        "video_format": "long" if IS_LONG_FORM else "short",
        "key": research["key"],
        "topic": script.get("topic", research["raw_title"]),
        "title": script["title"],
        "category": script.get("pillar", research["pillar"]),
        "story_format": script.get("story_format", "Documentary Deep Dive" if IS_LONG_FORM else "Practical Playbook"),
        "source": research["source_label"],
        "source_url": research.get("source_url") or None,
        "published_date": research.get("published_date") or None,
        "duration_sec": round(duration_sec, 2),
        "script": full_narration[:4000],
        "pinned_comment": script.get("pinned_comment", ""),
        "media_ids": list(dict.fromkeys(str(x) for x in (media_ids or [])))[:40],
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
    trimmed = history[-11000:]
    if HAS_EXCELLENCE_MODULES:
        atomic_write_json(HISTORY_FILE, trimmed, keep_backup=True)
        atomic_write_json(OUTPUT_DIR / "history.json", trimmed, keep_backup=False)
    else:
        HISTORY_FILE.write_text(json.dumps(trimmed, indent=2), encoding="utf-8")
        (OUTPUT_DIR / "history.json").write_text(json.dumps(trimmed, indent=2), encoding="utf-8")
    return entry


# ---------------------------------------------------------------------------
# Step 1: Intelligent Research Engine (Strictly Separated Short vs Long)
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


def fetch_article_excerpt(url: str, max_chars: int = 3200) -> str:
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; FinanceEngine/2.5)"},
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
    blob = f"{title} {desc}".lower()
    scores = {
        "curiosity": 8.0, "educational_value": 8.0, "storytelling": 8.0,
        "relevance": 8.0, "timeliness": 10.0 if pub_date else 6.0,
        "uniqueness": 10.0, "retention": 8.0,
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
    if any(bad in blob for bad in ("watch live", "stock picks", "buy now", "jim cramer", "live updates", "premarket", "opinion:", "op-ed")):
        scores["educational_value"] -= 8.0
        scores["uniqueness"] -= 6.0
    return round(sum(scores.values()), 1), scores


def classify_fact_vs_opinion(title: str, desc: str) -> str:
    low = f"{title} {desc}".lower()
    if any(k in low for k in ("opinion", "commentary", "analyst says", "predicts", "believes", "forecast", "cramer")):
        return "Mixed / Contains commentary or forecasts — clearly attribute opinions and separate from reported figures."
    return "Reported news / factual development — stick strictly to reported details."


def score_knowledge_topic(title: str) -> float:
    """Rank interesting, relatable stories/psychology/bubbles high; push dry academic theory to the back."""
    low = title.lower()
    score = 50.0
    if any(k in low for k in ("scandal", "bubble", "crash", "crisis", "fraud", "mania", "psychology", "bias", "fallacy", "effect", "trap", "inflation", "monopoly", "cartel", "bankruptcy", "million", "billion", "debt", "credit", "tax", "wealth", "startup", "empire", "strategy", "brand", "pricing", "subscription")):
        score += 25.0
    if 2 <= len(title.split()) <= 5:
        score += 8.0
    if any(dry in low for dry in ("theorem", "lemma", "aggregation", "equilibrium", "econometric", "stochastic", "axiom", "topology", "isomorphism", "regression", "elasticity of substitution", "paradox of", "ontology", "methodology")):
        score -= 30.0
    return score


def _ai_pick_most_interesting(candidates: List[Tuple[str, str, float]]) -> Optional[str]:
    """Use Gemini (or GitHub Models) to pick the #1 most engaging topic from the top-scored pool."""
    if not candidates or (not GEMINI_API_KEY and not GITHUB_TOKEN):
        return None
    titles_str = "\n".join(f"- {t}" for t, _, _ in candidates[:12])
    sys_m = "You are a viral YouTube finance/business producer. Return ONLY JSON: {\"best_title\": \"...\"}."
    usr_m = (
        "Pick the SINGLE most fascinating, relatable, curiosity-driven topic for everyday YouTube viewers "
        "from this list. Avoid dry academic math/theory unless nothing better exists:\n" + titles_str
    )
    res = _call_gemini_json(sys_m, usr_m, max_tokens=150, stage="TOPIC_RANKER", invocation_id="topic-rank-1", reason="curiosity_ranking")
    if res and res.get("best_title"):
        return str(res["best_title"]).strip()
    return None


def fetch_wikipedia_econ_business_topic(history: List[dict]) -> Optional[dict]:
    """
    Tap into 20,000+ free public Economics, Business & Finance articles via Wikipedia's
    MediaWiki API (category + subcategory exploration), skipping anything in history.json.
    """
    api_url = "https://en.wikipedia.org/w/api.php"
    headers = {"User-Agent": "FinanceMediaEngine/2.5 (educational video research)"}
    cats = list(WIKIPEDIA_TOPIC_CATEGORIES)
    random.shuffle(cats)

    pool: List[Tuple[str, str, float]] = []
    seen_titles = set()

    for root_cat in cats[:6]:
        try:
            r = requests.get(
                api_url,
                headers=headers,
                params={
                    "action": "query", "list": "categorymembers", "cmtitle": root_cat,
                    "cmtype": "page|subcat", "cmlimit": 50, "format": "json",
                },
                timeout=15,
            )
            if r.status_code != 200:
                continue
            members = r.json().get("query", {}).get("categorymembers", [])
            pages = [m for m in members if m.get("ns") == 0]
            subcats = [m for m in members if m.get("ns") == 14]

            if subcats and (not pages or random.random() < 0.55):
                sub = random.choice(subcats)["title"]
                r2 = requests.get(
                    api_url,
                    headers=headers,
                    params={"action": "query", "list": "categorymembers", "cmtitle": sub, "cmtype": "page", "cmlimit": 50, "format": "json"},
                    timeout=15,
                )
                if r2.status_code == 200:
                    sub_pages = [m for m in r2.json().get("query", {}).get("categorymembers", []) if m.get("ns") == 0]
                    if sub_pages:
                        pages = sub_pages

            for pg in pages:
                title = pg.get("title", "").strip()
                if not title or title in seen_titles or title.lower().startswith(("list of ", "index of ", "outline of ", "glossary of ")):
                    continue
                key = f"wiki:{title.lower()}"
                if is_duplicate_topic(key, title, history, threshold=0.45):
                    continue
                seen_titles.add(title)
                pool.append((title, root_cat, score_knowledge_topic(title)))
        except Exception as exc:
            print(f"      Skipped Wikipedia category '{root_cat}': {exc}")

    if not pool:
        return None

    # Sort best/most interesting topics to the top (boring academic ones stay at the bottom until needed!)
    pool.sort(key=lambda x: x[2], reverse=True)
    ai_choice = _ai_pick_most_interesting(pool[:12])
    if ai_choice:
        matched = [item for item in pool if item[0].lower() == ai_choice.lower()]
        if matched:
            pool.remove(matched[0])
            pool.insert(0, matched[0])

    for title, root_cat, t_score in pool[:10]:
        try:
            r3 = requests.get(
                api_url,
                headers=headers,
                params={"action": "query", "prop": "extracts|info", "inprop": "url", "explaintext": 1, "exchars": 3000, "titles": title, "format": "json"},
                timeout=15,
            )
            if r3.status_code != 200:
                continue
            page_obj = next(iter(r3.json().get("query", {}).get("pages", {}).values()), {})
            extract = (page_obj.get("extract") or "").strip()
            full_url = page_obj.get("fullurl") or f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"
            if len(extract) < 280:
                continue

            cat_clean = root_cat.replace("Category:", "").replace("_", " ")
            print(f"      AI/Scored Top Topic ({t_score} pts | {cat_clean}): {title}")
            return {
                "key": f"wiki:{title.lower()}",
                "pillar": "ECONOMICS & BUSINESS" if any(k in cat_clean.lower() for k in ("econ", "business", "trade", "entrepreneur", "market", "scandal", "crises")) else "FINANCE EXPLAINED",
                "source_label": f"Wikipedia ({cat_clean}) — {title}",
                "source_url": full_url,
                "published_date": None,
                "book_title": None,
                "book_author": None,
                "fact_note": "Public encyclopedia reference — explain clearly in plain English with practical everyday examples; never invent extra stats.",
                "topic_score": t_score,
                "raw_title": title,
                "raw_notes": f"Topic: {title}\nCategory: {cat_clean}\nSource URL: {full_url}\nReference Summary:\n{extract[:2600]}",
            }
        except Exception:
            continue
    return None


def research_fresh_material(history: List[dict]) -> dict:
    if CUSTOM_INPUT:
        if CUSTOM_INPUT.startswith("[STUDY_BOOK]"):
            lines = CUSTOM_INPUT.splitlines()
            title_line = lines[0].replace("[STUDY_BOOK]", "").strip() or "Study Chapter Breakdown"
            body_text = "\n".join(lines[1:]).strip() or title_line
            print(f"[1/6] Processing dropped study book/notes: {title_line} ({len(body_text)} chars)")
            return {
                "key": f"study:{title_line.lower()[:70]}:{len(body_text)}",
                "pillar": "STUDY EXPLAINER",
                "source_label": f"Study Material — {title_line}",
                "source_url": None,
                "published_date": None,
                "book_title": title_line,
                "book_author": "User Study Notes / Textbook",
                "fact_note": "Teach the exact concepts, definitions, and mechanisms from the provided study chapter clearly for exam revision; never invent facts outside the text.",
                "topic_score": 95.0,
                "raw_title": title_line,
                "raw_notes": f"Study Chapter: {title_line}\n\nSource Text:\n{body_text[:10000]}",
            }
        if CUSTOM_INPUT.startswith(("http://", "https://")):
            print(f"[1/6] Reading custom article URL: {CUSTOM_INPUT}")
            excerpt = fetch_article_excerpt(CUSTOM_INPUT)
            return {
                "key": f"{'long' if IS_LONG_FORM else 'short'}:url:{CUSTOM_INPUT}",
                "pillar": "FINANCE DEEP DIVE" if IS_LONG_FORM else "FINANCE RESEARCH",
                "source_label": CUSTOM_INPUT,
                "source_url": CUSTOM_INPUT,
                "published_date": None,
                "book_title": None,
                "book_author": None,
                "fact_note": "Custom public article — verify facts against the original URL.",
                "topic_score": 86.0,
                "raw_title": f"Breakdown of {CUSTOM_INPUT}",
                "raw_notes": excerpt or f"Explain the core financial concepts from {CUSTOM_INPUT}.",
            }
        print(f"[1/6] Researching custom topic/book: {CUSTOM_INPUT}")
        return {
            "key": f"custom:{CUSTOM_INPUT.lower()}",
            "pillar": "MONEY DEEP DIVE" if IS_LONG_FORM else "MONEY EXPLAINED",
            "source_label": f"Custom topic: {CUSTOM_INPUT}",
            "source_url": None,
            "published_date": None,
            "book_title": None,
            "book_author": None,
            "fact_note": "Educational concept explanation — use verifiable math and well-established principles only.",
            "topic_score": 86.0,
            "raw_title": CUSTOM_INPUT,
            "raw_notes": f"Create a clear, practical educational breakdown about: {CUSTOM_INPUT}",
        }

    # Dedicated Economics & Macro (20,000+ Topics) mode
    if "econom" in RESEARCH_MODE.lower():
        print("[1/6] Researching fresh Economics & Macro topic (Wikipedia + Economy RSS)...")
        if random.random() < 0.65:
            orig_cats = list(WIKIPEDIA_TOPIC_CATEGORIES)
            econ_cats = [c for c in orig_cats if any(k in c.lower() for k in ("econ", "macro", "micro", "monetary", "trade", "bubble", "crises", "market_failure"))]
            WIKIPEDIA_TOPIC_CATEGORIES[:] = econ_cats or orig_cats
            wk = fetch_wikipedia_econ_business_topic(history)
            WIKIPEDIA_TOPIC_CATEGORIES[:] = orig_cats
            if wk:
                return wk

    # Dedicated Business & Strategy (20,000+ Topics) mode
    if "business" in RESEARCH_MODE.lower():
        print("[1/6] Researching fresh Business & Strategy topic (Wikipedia + Business RSS)...")
        if random.random() < 0.65:
            orig_cats = list(WIKIPEDIA_TOPIC_CATEGORIES)
            biz_cats = [c for c in orig_cats if any(k in c.lower() for k in ("business", "corporate", "entrepreneur", "finance", "invest"))]
            WIKIPEDIA_TOPIC_CATEGORIES[:] = biz_cats or orig_cats
            wk = fetch_wikipedia_econ_business_topic(history)
            WIKIPEDIA_TOPIC_CATEGORIES[:] = orig_cats
            if wk:
                return wk

    # Classic Book / 20,000+ Economics & Business Knowledge Engine
    if "book" in RESEARCH_MODE.lower():
        # 50% of runs explore the 20,000+ Wikipedia Economics/Business/Finance graph so topics never run dry!
        if random.random() < 0.50:
            print("[1/6] Exploring 20,000+ Economics, Business & Finance knowledge topics (Wikipedia API)...")
            wiki_topic = fetch_wikipedia_econ_business_topic(history)
            if wiki_topic:
                return wiki_topic
        if IS_LONG_FORM:
            print(f"[1/6] Selecting unused Long-Form Deep Dive (cross-checked against all Shorts & Long history)...")
            unused = [
                (t, s, desc)
                for t, s, desc in LONG_FORM_DEEP_DIVES
                if not is_duplicate_topic(f"long_curriculum:{t}", t, history, threshold=0.42)
            ]
            pool = unused if unused else LONG_FORM_DEEP_DIVES
            title, series, desc = random.choice(pool)
            return {
                "key": f"long_curriculum:{title}",
                "pillar": "FINANCE DEEP DIVE",
                "source_label": f"{series} — {title}",
                "source_url": None,
                "published_date": None,
                "book_title": title,
                "book_author": series,
                "fact_note": "Original long-form educational documentary — use verifiable math and concrete real-world examples.",
                "topic_score": 92.0,
                "raw_title": title,
                "raw_notes": f"Long-Form Topic: {title}\nScope: {desc}",
            }

        print(f"[1/6] Selecting unused Short lesson from {len(FINANCE_BOOK_LESSONS)}-concept book library...")
        unused = [
            (book, author, lesson)
            for book, author, lesson in FINANCE_BOOK_LESSONS
            if not is_duplicate_topic(f"book:{book}:{lesson}", f"{book} {lesson}", history, threshold=0.45)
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
            "fact_note": "Educational concept inspired by classic finance book — original words only.",
            "topic_score": 88.0,
            "raw_title": f"{book}: {lesson}",
            "raw_notes": f"Book: {book} by {author}.\nCore educational idea: {lesson}.",
        }

    # Live Finance News RSS (global dedup across BOTH Short & Long-Form history!)
    print("[1/6] Scanning live finance & business RSS feeds + cross-format deduplication...")
    candidates = []
    for source_name, feed_url in FINANCE_RSS_FEEDS:
        try:
            resp = requests.get(
                feed_url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; FinanceEngine/2.5)"},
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
                    {"key": key, "source_name": source_name, "title": title, "link": link, "desc": desc, "pub_date": pub_date, "score": score}
                )
        except Exception as exc:
            print(f"      Skipped feed '{source_name}': {exc}")

    unique_candidates = []
    for c in sorted(candidates, key=lambda x: x["score"], reverse=True):
        if any(jaccard_similarity(c["title"], u["title"]) >= 0.45 for u in unique_candidates):
            continue
        unique_candidates.append(c)

    if unique_candidates:
        pick = random.choice(unique_candidates[:3])
        print(f"      Selected top-scored story ({pick['score']} pts): {pick['title']} ({pick['source_name']})")
        excerpt = fetch_article_excerpt(pick["link"]) if pick["link"] else ""
        fact_note = classify_fact_vs_opinion(pick["title"], pick["desc"])
        notes = (
            f"Headline: {pick['title']}\n"
            f"Publication Date: {pick['pub_date'] or 'Not provided by feed'}\n"
            f"Fact/Opinion Guidance: {fact_note}\n"
            f"Summary: {pick['desc']}\n"
            f"Article Excerpt: {excerpt[:2400]}"
        )
        return {
            "key": pick["key"],
            "pillar": "FINANCE NEWS DEEP DIVE" if IS_LONG_FORM else "FINANCE NEWS",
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

    # Graceful fallback (strictly separated by format)
    if IS_LONG_FORM:
        title, series, desc = random.choice(LONG_FORM_DEEP_DIVES)
        return {
            "key": f"long_curriculum:{title}", "pillar": "FINANCE DEEP DIVE",
            "source_label": f"{series} — {title}", "source_url": None, "published_date": None,
            "book_title": title, "book_author": series,
            "fact_note": "Original long-form educational documentary.",
            "topic_score": 85.0, "raw_title": title, "raw_notes": desc,
        }
    book, author, lesson = random.choice(FINANCE_BOOK_LESSONS)
    return {
        "key": f"book:{book}:{lesson}", "pillar": "FINANCE BOOKS",
        "source_label": f"{book} by {author}", "source_url": None, "published_date": None,
        "book_title": book, "book_author": author,
        "fact_note": "Educational concept inspired by classic finance book.",
        "topic_score": 82.0, "raw_title": f"{book}: {lesson}", "raw_notes": lesson,
    }


# ---------------------------------------------------------------------------
# Step 2: Dual-Format Scriptwriting Engine (Short 1-Min OR Long-Form 8-10 Min)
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


def _call_gemini_json(system_msg: str, user_msg: str, max_tokens: int = 3200, stage: str = "SCRIPT_GENERATION", invocation_id: str = "", reason: str = "initial") -> Optional[dict]:
    if not GEMINI_API_KEY:
        return None
    for model_id in ("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3-flash-preview"):
        for attempt in range(2):
            RUN_TRACE["request_seq"] = int(RUN_TRACE.get("request_seq", 0)) + 1
            req_id = f"req-{RUN_TRACE['request_seq']:03d}"
            corr_id = RUN_TRACE.get("correlation_id", "")
            try:
                print(f"[2/6] Calling Gemini API ({model_id}, try {attempt + 1})...")
                gen_cfg = {
                    "maxOutputTokens": max(max_tokens, 8192),
                    "responseMimeType": "application/json",
                }
                resp = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent",
                    params={"key": GEMINI_API_KEY},
                    headers={"Content-Type": "application/json"},
                    json={
                        "system_instruction": {"parts": [{"text": system_msg}]},
                        "contents": [{"parts": [{"text": user_msg}]}],
                        "generationConfig": gen_cfg,
                    },
                    timeout=90,
                )
                if resp.status_code != 200 or not resp.text.strip():
                    print(f"      Gemini HTTP {resp.status_code} ({model_id}): {resp.text[:180]}")
                    err_type = "QUOTA_EXHAUSTED" if resp.status_code == 429 else ("SERVICE_OVERLOAD" if resp.status_code == 503 else ("MODEL_UNAVAILABLE" if resp.status_code == 404 else f"HTTP_{resp.status_code}"))
                    RUN_TRACE["script_attempts"].append({"request_id": req_id, "correlation_id": corr_id, "stage_invocation_id": invocation_id or f"{stage.lower()}-1", "reason": reason, "stage": stage, "model": model_id, "attempt": attempt + 1, "status": resp.status_code, "error_type": err_type, "outcome": "RETRY_OR_FALLBACK", "detail": resp.text[:110]})
                    if resp.status_code in (400, 401, 403, 404, 429):
                        # Quota/rate-limit or model unavailable: switch immediately to next model instead of wasting retries
                        break
                    if resp.status_code in (500, 502, 503, 504) and attempt == 0:
                        time.sleep(2.0)
                    continue
                parts = resp.json()["candidates"][0]["content"]["parts"]
                text = "".join(pt.get("text", "") for pt in parts if not pt.get("thought"))
                parsed = _extract_json_object(text)
                if parsed:
                    parsed["_ai_model"] = model_id
                    RUN_TRACE["script_attempts"].append({"request_id": req_id, "correlation_id": corr_id, "stage_invocation_id": invocation_id or f"{stage.lower()}-1", "reason": reason, "stage": stage, "model": model_id, "attempt": attempt + 1, "status": 200, "error_type": "NONE", "outcome": "SUCCESS"})
                    RUN_TRACE["script_winner"] = model_id
                    return parsed
                RUN_TRACE["script_attempts"].append({"request_id": req_id, "correlation_id": corr_id, "stage_invocation_id": invocation_id or f"{stage.lower()}-1", "reason": reason, "stage": stage, "model": model_id, "attempt": attempt + 1, "status": 200, "error_type": "JSON_PARSE_FAIL", "outcome": "RETRY_OR_FALLBACK"})
            except Exception as exc:
                print(f"      Gemini {model_id} failed ({exc}); trying next...")
    return None


def _call_github_models_json(system_msg: str, user_msg: str, max_tokens: int = 3200, stage: str = "SCRIPT_GENERATION", invocation_id: str = "", reason: str = "initial") -> Optional[dict]:
    gem = _call_gemini_json(system_msg, user_msg, max_tokens=max_tokens, stage=stage, invocation_id=invocation_id, reason=reason)
    if gem:
        return gem
    if not GITHUB_TOKEN:
        return None
    endpoints_and_models = [
        ("https://models.github.ai/inference/chat/completions", "openai/gpt-4o-mini"),
        ("https://models.github.ai/inference/chat/completions", "openai/gpt-4o"),
        ("https://models.inference.ai.azure.com/chat/completions", "gpt-4o-mini"),
    ]
    for url, model_id in endpoints_and_models:
        try:
            print(f"[2/6] Calling GitHub Models ({model_id})...")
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
                    "max_tokens": max_tokens,
                },
                timeout=90,
            )
            if resp.status_code != 200 or not resp.text.strip():
                print(f"      HTTP {resp.status_code} from {model_id}: {resp.text[:160]}")
                RUN_TRACE["script_attempts"].append({"model": model_id, "result": f"HTTP {resp.status_code}", "detail": resp.text[:120]})
                continue
            parsed_gh = _extract_json_object(resp.json()["choices"][0]["message"]["content"])
            if parsed_gh:
                parsed_gh["_ai_model"] = model_id
                RUN_TRACE["script_attempts"].append({"model": model_id, "result": "OK"})
                RUN_TRACE["script_winner"] = model_id
                return parsed_gh
        except Exception as exc:
            print(f"      Model {model_id} failed ({exc}); trying next...")
    return None


def _fallback_long_script(research: dict) -> dict:
    """True 8-to-9 minute (~1,320+ words) 8-chapter fallback grounded in the researched Wikipedia/article text."""
    print("      Using 8-chapter Long-Form (~8.5-9 min) research-grounded scriptwriter.")
    clean_title = _trim_words(research["raw_title"].split(" - ")[0].strip(), 64)
    # Extract clean factual sentences from the Wikipedia/RSS research notes
    raw_body = re.sub(r"^(Topic|Category|Source URL|Reference Summary|Headline|Publication Date|Fact/Opinion Guidance|Summary|Article Excerpt):.*$", "", research.get("raw_notes", ""), flags=re.M).strip()
    fact_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw_body) if len(s.strip()) > 45 and not _is_boilerplate(s)]
    fact_chunk_1 = " ".join(fact_sents[:4]) if fact_sents else f"{clean_title} is a revealing case study in how financial incentives, capital allocation, and risk management interact in the real world."
    fact_chunk_2 = " ".join(fact_sents[4:8]) if len(fact_sents) > 4 else "When you trace the timeline carefully, the turning points rarely happen overnight; instead, quiet structural pressures build up over years before they ever make front-page headlines."
    fact_chunk_3 = " ".join(fact_sents[8:12]) if len(fact_sents) > 8 else "Economists and institutional analysts often point back to episodes like this because the underlying mechanics repeat across different decades, industries, and credit cycles."

    chapters = [
        {
            "chapter_title": "Introduction & Why This Matters",
            "headline": _trim_words(clean_title, 40),
            "visual_query": "finance city skyline",
            "narration_segment": (
                f"Most people spend decades earning, spending, and investing money without ever studying the real-world financial stories that shape our modern economy. Today, we are taking a deep, plain-English look at {clean_title}. "
                "When you only see a two-line headline or a quick social media post, it is easy to miss the deeper mechanics underneath — the incentives, the balance-sheet pressures, and the human decisions that actually drive financial outcomes. "
                "Over the next eight to nine minutes, we are going to break down the full story step by step with zero jargon and zero hype. "
                "We will start with the documented background and historical context, examine the exact financial mechanism at work, unpack the warning signs that were easy to miss at the time, walk through a concrete everyday comparison, and finish with practical lessons you can apply to your own personal finances and business decisions."
            ),
        },
        {
            "chapter_title": "The Background & Core Facts",
            "headline": "The Real Story Behind The Name",
            "visual_query": "historic financial district",
            "narration_segment": (
                f"Let us ground ourselves in the actual documented facts first. {fact_chunk_1} "
                "Pause and think about why those details matter. In finance and economics, surface narratives change every decade, new technologies arrive, and regulations evolve, yet the core mathematical constraints never disappear. "
                "Whether you are looking at a major financial institution, a fast-growing company, or an ordinary household budget, survival always comes down to matching inflows with obligations and respecting downside risk. "
                "Understanding the real background prevents us from falling for oversimplified myths and lets us see how ordinary incentives slowly compound into extraordinary consequences."
            ),
        },
        {
            "chapter_title": "How The Financial Mechanism Works",
            "headline": "Follow The Cash Flow & Incentives",
            "visual_query": "stock market chart",
            "narration_segment": (
                f"Now let us look deeper at the mechanics behind {clean_title}. {fact_chunk_2} "
                "Whenever you study an economic event, a business model, or a financial crisis, there are two questions professional analysts ask immediately: first, where is the cash actually coming from, and second, who absorbs the loss if assumptions go wrong? "
                "During calm, optimistic periods, leverage and rapid expansion look effortless. Borrowed money magnifies returns on the way up, and rising valuations hide operational weaknesses. "
                "However, the exact same leverage works violently in reverse the moment interest rates shift, credit tightens, or customer demand slows down. "
                "That asymmetry between upside comfort and downside fragility is the single most important pattern in all of financial history."
            ),
        },
        {
            "chapter_title": "Deeper Context & Ripple Effects",
            "headline": "Why The Impact Spreads Wide",
            "visual_query": "global economy trade",
            "narration_segment": (
                f"To appreciate the wider picture, consider the broader context surrounding {clean_title}. {fact_chunk_3} "
                "Financial systems are deeply interconnected. A decision made inside one boardroom, bank, or policy committee rarely stays isolated; it ripples outward into lending standards, asset prices, employment, and everyday household borrowing costs. "
                "That is why studying economic history and business strategy gives you an unfair advantage even if you never work on Wall Street. "
                "Instead of panicking whenever scary headlines appear on the news, you begin recognizing familiar cycles — credit expansion, overconfidence, stress testing, and eventual rebalancing."
            ),
        },
        {
            "chapter_title": "Three Mistakes That Repeat Every Cycle",
            "headline": "Traps That Catch Smart People",
            "visual_query": "credit card calculator",
            "narration_segment": (
                "Looking across decades of finance and business case studies, three specific mistakes show up again and again. "
                "The first mistake is extrapolating recent good times forever. When markets or revenues grow smoothly for several years, people assume stability is permanent and take on fixed obligations that leave zero room for error. "
                "The second mistake is confusing short-term cash inflows with durable long-term profitability. Rapid top-line growth means very little if unit economics are broken or if debt service eats up every spare dollar. "
                "The third mistake is ignoring liquidity. You can own valuable long-term assets on paper and still be forced into devastating losses if you run out of liquid cash when bills come due."
            ),
        },
        {
            "chapter_title": "Translating This To Personal Finance",
            "headline": "How It Applies To Your Money",
            "visual_query": "business office laptop",
            "narration_segment": (
                "So how does a big economic or business lesson like this translate directly to your own wallet? Think of your personal finances as a small, one-person company. "
                "Your monthly income is your revenue, your rent, utilities, and loan payments are your fixed operating costs, and whatever remains after expenses is your free cash flow. "
                "Compare two households earning the exact same salary. Household A commits ninety percent of its income to fixed payments and relies on credit cards whenever an unexpected expense hits. "
                "Household B keeps fixed obligations modest, maintains a dedicated liquid emergency reserve, and steadily channels surplus cash into low-cost diversified investments month after month. "
                "When an economic downturn or job disruption arrives, Household A faces an immediate crisis, while Household B has the runway to stay calm, adapt, and even take advantage of lower asset prices."
            ),
        },
        {
            "chapter_title": "Risk Management & Margin Of Safety",
            "headline": "Building Real Room For Error",
            "visual_query": "savings money jar",
            "narration_segment": (
                "Legendary investors often repeat one phrase: margin of safety. It is not a complicated Wall Street formula; it is simply the discipline of building a buffer between what you expect to happen and what you can survive if things go wrong. "
                "In business, margin of safety looks like conservative debt levels, diversified customer bases, and healthy cash reserves. "
                "In personal finance, it means holding several months of essential living expenses in safe, accessible cash, avoiding high-interest revolving debt, and never betting money you need soon on volatile short-term speculation. "
                "Leaving room for error may feel boring during a booming market, yet it is the exact foundation that keeps compounding alive over twenty or thirty years."
            ),
        },
        {
            "chapter_title": "Practical Takeaway & Next Steps",
            "headline": "Simple Systems Win Long Term",
            "visual_query": "notebook writing desk",
            "narration_segment": (
                f"To wrap up our breakdown of {clean_title}, let us boil everything down to three actionable principles you can review this week. "
                "First, always look past surface headlines and ask how the underlying cash flow and incentives actually work. "
                "Second, protect your downside before chasing higher returns — keep fixed costs flexible, pay down expensive debt aggressively, and maintain a real cash buffer. "
                "Third, automate your good financial habits so consistency does the heavy lifting instead of relying on willpower or market predictions. "
                "Remember, this breakdown is strictly for educational purposes and not personalized financial advice. If you found this deep dive useful, drop your biggest takeaway in the comments and subscribe for more calm, clear explainers on finance, economics, and business."
            ),
        },
    ]
    return {
        "pillar": research["pillar"],
        "story_format": "Documentary Deep Dive",
        "topic": clean_title,
        "title": _trim_words(random.choice([
            f"Why {clean_title} Actually Matters",
            f"The Truth Behind {clean_title}",
            f"How {clean_title} Quietly Affects You",
            f"What Nobody Tells You About {clean_title}",
            clean_title,
        ]), 68),
        "description": (
            f"A complete educational breakdown of {clean_title}. "
            f"Source: {research['source_label']}. "
            "Educational content only — not financial or investment advice."
        ),
        "tags": [
            "personal finance", "economics explained", "financial history", "business strategy",
            "wealth building", "money management", "financial literacy", clean_title.lower()[:30],
        ],
        "hashtags": ["#PersonalFinance", "#Economics", "#FinancialLiteracy", "#BusinessExplained"],
        "youtube_category": "Education",
        "pinned_comment": f"What lesson stood out most to you from '{clean_title}'? Share your thoughts below.",
        "thumbnail": {
            "text": _trim_words(clean_title, 22).upper(),
            "visual_concept": "Clean widescreen 16:9 dark financial publication thumbnail with emerald/gold data motif",
            "main_subject": "High-contrast 3-word bold headline beside clean financial chart graphic",
            "composition": "Rule-of-thirds split: bold text left, visual focal graphic right",
        },
        "scenes": chapters,
        "_is_fallback": True,
    }


def _fallback_short_script(research: dict, story_format: str) -> dict:
    """Research-driven Short fallback: extracts unique factual sentences from raw_notes so no two videos repeat lines."""
    print("      [WARN] Primary AI scriptwriter unavailable; building unique research-grounded Short...")
    clean_title = _trim_words(research["raw_title"].split(" - ")[0].strip(), 60)
    raw_body = re.sub(
        r"^(Topic|Category|Source URL|Reference Summary|Headline|Publication Date|Fact/Opinion Guidance|Summary|Article Excerpt):.*$",
        "",
        research.get("raw_notes", ""),
        flags=re.M,
    ).strip()
    fact_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw_body) if len(s.strip()) > 35 and not _is_boilerplate(s)]

    s1 = fact_sents[0] if len(fact_sents) > 0 else f"{clean_title} reveals how incentives quietly shape real financial outcomes."
    s2 = fact_sents[1] if len(fact_sents) > 1 else f"Looking closely at {clean_title} shows why cash flow matters more than surface headlines."
    s3 = fact_sents[2] if len(fact_sents) > 2 else f"When conditions tighten around {clean_title}, hidden balance-sheet risks show up fast."
    s4 = fact_sents[3] if len(fact_sents) > 3 else f"That pattern in {clean_title} is why disciplined risk management beats short-term hype."

    hook_line = random.choice([
        f"Here is the real story behind {clean_title}.",
        f"What actually happened with {clean_title}? Let us look at the facts.",
        f"Most headlines miss the real mechanism inside {clean_title}.",
        f"There is a sharp financial lesson inside {clean_title}.",
    ])
    payoff_line = random.choice([
        f"Keep that lesson from {clean_title} in mind next time you evaluate risk.",
        f"That is why studying {clean_title} pays off over the long run.",
        f"Follow the incentives behind {clean_title}, not the noise.",
    ])

    scenes = [
        {"act": "HOOK", "headline": _trim_words(clean_title, 28), "narration_segment": hook_line, "visual_query": "stock market graph", "layout": "hook_hero"},
        {"act": "CONTEXT", "headline": _trim_words(s1, 26), "narration_segment": _trim_words(s1, 180), "visual_query": "city skyline night", "layout": "context_card"},
        {"act": "STORY", "headline": "Core Mechanism", "narration_segment": _trim_words(s2, 180), "visual_query": "dollar bills cash", "layout": "bar_chart"},
        {"act": "STORY", "headline": "Key Turning Point", "narration_segment": _trim_words(s3, 180), "visual_query": "wall street", "layout": "comparison_split"},
        {"act": "STORY", "headline": "Why It Matters", "narration_segment": _trim_words(s4, 180), "visual_query": "digital data network", "layout": "quote_spotlight"},
        {"act": "PAYOFF", "headline": _trim_words(clean_title, 26), "narration_segment": payoff_line, "visual_query": "gold bars", "layout": "payoff_takeaway"},
    ]
    return {
        "pillar": research["pillar"],
        "story_format": story_format,
        "topic": clean_title,
        "title": clean_title,
        "description": f"1-minute breakdown of {clean_title}. Source: {research['source_label']}. Educational content only — not financial advice.",
        "tags": ["personal finance", "money tips", "financial literacy", "business explained", "finance shorts"],
        "hashtags": ["#PersonalFinance", "#MoneyExplained", "#FinancialLiteracy", "#Shorts"],
        "youtube_category": "Education",
        "pinned_comment": f"What stands out most to you about {clean_title}?",
        "thumbnail": {"text": clean_title[:22].upper(), "visual_concept": "Dark editorial finance graphic", "main_subject": "Bold 3-word hook", "composition": "Centered upper-third mobile layout"},
        "scenes": scenes,
        "_is_fallback": True,
    }


def _normalize_script_scenes(data: dict) -> Optional[dict]:
    """Normalizes AI-returned scene keys (e.g. narration/voiceover/text -> narration_segment) so KeyError never crashes a run."""
    if not isinstance(data, dict):
        return None
    raw_scenes = data.get("scenes") or data.get("chapters")
    if not isinstance(raw_scenes, list):
        return None
    clean_scenes = []
    for idx, s in enumerate(raw_scenes):
        if not isinstance(s, dict):
            continue
        nar = ""
        for k in ("narration_segment", "narration", "voiceover", "script", "text", "content", "spoken_text"):
            val = s.get(k)
            if isinstance(val, str) and val.strip():
                nar = val.strip()
                break
        if not nar:
            continue
        s["narration_segment"] = nar
        s.setdefault("headline", s.get("chapter_title") or f"Section {idx + 1}")
        s.setdefault("chapter_title", s.get("headline") or f"Chapter {idx + 1}")
        s.setdefault("visual_query", "stock market graph")
        clean_scenes.append(s)
    if len(clean_scenes) < 4:
        return None
    data["scenes"] = clean_scenes
    data.setdefault("title", clean_scenes[0]["headline"])
    return data


def generate_script(research: dict, history: Optional[List[dict]] = None) -> dict:
    archetype_note = ""
    analytics_note = ""
    if HAS_EXCELLENCE_MODULES:
        arch = pick_fresh_archetype(history or [])
        recent_titles = get_recent_openings(history or [], limit=6)
        archetype_note = (
            f"NARRATIVE ARCHETYPE FOR THIS VIDEO: '{arch['name']}' — {arch['hook_rule']} "
            f"(Structure: {arch['arc']}). Avoid repeating these recent titles: {recent_titles}."
        )
        ci = analyze_performance_and_recommend(Path("analytics_history.json"))
        if ci.get("confident") and ci.get("prompt_guidance"):
            analytics_note = f"CHANNEL PERFORMANCE INSIGHT: {ci['prompt_guidance']}"

    anti_slop = (
        "BANNED AI CLICHES (NEVER USE): 'In today\'s fast-paced world', 'Let\'s dive in', 'Buckle up', "
        "'Wait until the end', 'Most people don\'t realize', 'Here\'s the secret', 'Game-changer', "
        "'Unlock the power', 'At the end of the day', 'Picture this'. "
        "Write crisp, punchy spoken sentences (under 16 words each on average) with specific numbers, dates, and real mechanisms from the research."
    )
    if IS_LONG_FORM:
        sys_msg = (
            "You are a sharp investigative finance & economics documentary writer (Morning Brew meets Johnny Harris). "
            "Write vivid, grounded, entertaining scripts with zero robotic AI filler. Return ONLY valid JSON."
        )
        user_msg = f"""
Write ONE deep, engaging, high-retention 8-to-10 minute YouTube Long-Form video script (target 1,250 to 1,500 spoken words total) broken into 6 well-paced chapters.

SOURCE: {research["source_label"]}
PILLAR: {research["pillar"]}
FACT GUIDANCE: {research["fact_note"]}
RESEARCH NOTES:
{research["raw_notes"]}

STRICT RULES:
- Total narration across all 6 chapters MUST be roughly 1,250 to 1,500 words (~200-250 words per chapter).
- Chapter 1 opens immediately with a surprising concrete fact, number, or real event from the notes (never "Hey guys, welcome back").
- {anti_slop}
- {archetype_note}
- {analytics_note}
- Include concrete math examples, real-world comparisons, and practical takeaways grounded in the notes or indisputable math.
- NEVER invent fake statistics, fake studies, or fake quotes not in the research notes.
- Educational only — never personalized investment advice.
- For EACH chapter, provide a creative `chart_data` object — NEVER repeat the same `type` in consecutive chapters! Rotate across all 5 visual styles:
  * type "artwork": {{"type":"artwork","title":"Visual Scene","prompt":"Vivid editorial 3D illustration of the exact concept in this chapter, moody dark cinematic lighting, text-free"}}
  * type "flow": {{"type":"flow","title":"How It Works","steps":["1. Trigger Event","2. Chain Reaction","3. Final Impact"]}} (3 concise steps, max 24 chars each)
  * type "bars": {{"type":"bars","title":"Short Chart Title","items":[{{"label":"Label1","value":40,"display":"40%"}},{{"label":"Label2","value":85,"display":"85%"}}]}} (2 to 4 items)
  * type "compare": {{"type":"compare","title":"Comparison Title","left_label":"Option A","left_val":"$1,200","right_label":"Option B","right_val":"$4,800"}}
  * type "stat": {{"type":"stat","title":"Key Metric","big_number":"3.4x","caption":"Short 5-word explanation"}}
- Provide 3 to 5 hashtags (do NOT include #Shorts) and 8 to 12 SEO YouTube tags.

Return ONLY valid JSON:
{{
  "pillar": "{research["pillar"]}",
  "story_format": "Documentary Deep Dive",
  "topic": "Short topic label",
  "title": "Clickable, honest SEO YouTube title under 70 chars",
  "description": "Engaging 3-sentence description with natural keywords + source attribution + educational disclaimer.",
  "tags": ["tag 1", "tag 2", "tag 3", "tag 4", "tag 5", "tag 6", "tag 7", "tag 8"],
  "hashtags": ["#PersonalFinance", "#FinancialLiteracy", "#WealthEducation"],
  "youtube_category": "Education",
  "pinned_comment": "One thoughtful discussion question for viewers.",
  "thumbnail": {{
    "text": "2-4 punchy thumbnail words",
    "visual_concept": "16:9 widescreen thumbnail concept",
    "main_subject": "Primary focal object",
    "composition": "Rule-of-thirds composition"
  }},
  "scenes": [
    {{
      "chapter_title": "Chapter 1 Title (for YouTube Timestamps)",
      "headline": "3-5 word on-screen chapter card",
      "narration_segment": "Full spoken chapter narration (~200-250 words).",
      "visual_query": "2 landscape stock video keywords",
      "chart_data": {{"type": "stat", "title": "Key Metric", "big_number": "100%", "caption": "Grounded takeaway"}}
    }}
  ]
}}
""".strip()
        data = _normalize_script_scenes(_call_github_models_json(sys_msg, user_msg, max_tokens=6000, stage="SCRIPT_GENERATION", invocation_id="script-gen-1", reason="initial_generation"))
        if data:
            wc = sum(len(s["narration_segment"].split()) for s in data["scenes"])
            print(f"      Generated Long-Form script: {len(data['scenes'])} chapters | {wc} words | Title: {data['title']}")
            return data
        return _fallback_long_script(research)

    # Short (1-Min) mode
    story_format = random.choice(STORY_FORMATS)
    sys_msg = (
        "You are a sharp, witty YouTube Shorts creator who makes money and economics genuinely entertaining "
        "with crisp pacing and zero AI clichés. Return ONLY valid JSON."
    )
    user_msg = f"""
Create ONE original 1-minute YouTube Short script (140 to 165 words total, ~55-60s) using format "{story_format}".
SOURCE: {research["source_label"]} | PILLAR: {research["pillar"]} | GUIDANCE: {research["fact_note"]}
RESEARCH NOTES:
{research["raw_notes"]}

Use 4 acts (HOOK -> CONTEXT -> STORY -> PAYOFF) across 6-8 scenes.
{anti_slop}
No fabricated stats, no financial advice. Keep each scene's `headline` to 3-5 punchy words.
Return ONLY valid JSON with keys: pillar, story_format, topic, title, description, tags, hashtags (3-5 incl #Shorts), youtube_category, pinned_comment, thumbnail {{text, visual_concept, main_subject, composition}}, scenes [{{act, headline, narration_segment, visual_query, layout}}].
""".strip()
    min_short_sec = float(os.getenv("SHORT_MIN_DURATION_SEC", "38"))
    safety_margin_sec = float(os.getenv("SHORT_DURATION_SAFETY_MARGIN_SEC", "6"))
    min_target_words = int(math.ceil((min_short_sec + safety_margin_sec) * 2.65))  # default (38+6)*2.65 = 117 words (~45s)

    data = _normalize_script_scenes(
        _call_github_models_json(sys_msg, user_msg, max_tokens=2600, stage="SCRIPT_GENERATION", invocation_id="script-gen-1", reason="initial_generation")
    )
    if data:
        for regen_idx in range(1, 3):
            wc = sum(len(s["narration_segment"].split()) for s in data["scenes"])
            if wc >= min_target_words:
                break
            reason_str = f"underlength_regeneration_{regen_idx} (wc={wc} < target={min_target_words})"
            print(f"      [WARN] Short script too brief ({wc} words < {min_target_words} target for {min_short_sec + safety_margin_sec:.0f}s); regenerating ({regen_idx}/2)...")
            deeper_msg = (
                user_msg
                + f"\nCRITICAL LENGTH REQUIREMENT: Your previous draft was only {wc} words (~{wc/2.6:.1f}s), which fails our {min_short_sec:.0f}s minimum."
                + f" Write 6 scenes of 22-26 words each (total {min_target_words + 15} to 160 words) with concrete historical/economic mechanisms and examples — ZERO fluff or filler."
            )
            retry_data = _normalize_script_scenes(
                _call_github_models_json(sys_msg, deeper_msg, max_tokens=2600, stage="SCRIPT_GENERATION", invocation_id=f"script-gen-{regen_idx + 1}", reason=reason_str)
            )
            if retry_data and sum(len(s["narration_segment"].split()) for s in retry_data["scenes"]) > wc:
                data = retry_data
        data.setdefault("story_format", story_format)
        return data
    return _fallback_short_script(research, story_format)




# ---------------------------------------------------------------------------
# 2nd Conscious Mind: Independent Pre-Render Script Critic + Post-Render Vision QA
# ---------------------------------------------------------------------------
def _call_critic_ai_json(system_msg: str, user_msg: str, max_tokens: int = 2400) -> Optional[dict]:
    """Uses GitHub Models (GPT-4o-mini) as an independent 2nd AI brain; falls back to Gemini Flash-Lite."""
    if GITHUB_TOKEN:
        for url, model_id in (
            ("https://models.github.ai/inference/chat/completions", "openai/gpt-4o-mini"),
            ("https://models.inference.ai.azure.com/chat/completions", "gpt-4o-mini"),
        ):
            try:
                print(f"[2.5/6] 2nd Conscious Mind auditing via {model_id}...")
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
                        "temperature": 0.25,
                        "max_tokens": max_tokens,
                    },
                    timeout=60,
                )
                if resp.status_code == 200 and resp.text.strip():
                    return _extract_json_object(resp.json()["choices"][0]["message"]["content"])
            except Exception as exc:
                print(f"      Critic {model_id} failed ({exc}); trying fallback...")
    return _call_gemini_json(system_msg, user_msg, max_tokens=max_tokens, stage="SCRIPT_CRITIC", invocation_id="script-critic-1", reason="second_mind_audit")


def second_mind_script_audit(script: dict, research: dict) -> dict:
    """Cross-checks title, facts, tone, and Pixabay visual queries before voice/video rendering."""
    scenes_brief = [
        {"idx": i, "headline": s.get("headline", ""), "visual_query": s.get("visual_query", ""), "narration_preview": s.get("narration_segment", "")[:180]}
        for i, s in enumerate(script.get("scenes", []))
    ]
    sys_msg = (
        "You are a strict Executive Producer & Fact-Checker (2nd Conscious Mind) for a Finance, Business & Economics channel. "
        "Catch off-topic stock-video queries (never allow vague words like 'virus', 'crisis', 'crash', 'danger' that return medical/weird clips), "
        "AI clichés, or clickbait/overlong titles. Return ONLY valid JSON."
    )
    user_msg = f"""
Audit this script before rendering:
TITLE: {script.get("title", "")}
SOURCE: {research.get("source_label", "")}
SCENES: {json.dumps(scenes_brief, ensure_ascii=False)}

Check:
1. Is the title punchy, honest, and under 68 chars? If it needs improvement, provide `fixed_title` AND an explicit `title_change_reason`. If it is already strong, leave `fixed_title` empty.
2. For each scene, is `visual_query` concrete and strictly safe for Finance/Business/Economics stock video? Replace any ambiguous or off-topic query in `fixed_queries` (map of string index -> 2-3 safe keywords).
3. List any minor issues in `notes`.

Return ONLY valid JSON:
{{"approved": true, "fixed_title": "", "title_change_reason": "", "fixed_queries": {{"0": "stock market chart"}}, "notes": ["..."]}}
""".strip()

    audit = _call_critic_ai_json(sys_msg, user_msg, max_tokens=900)
    if not isinstance(audit, dict):
        RUN_TRACE["second_mind_script"] = {"status": "SKIPPED_API_UNAVAILABLE", "provider": "none", "changes": []}
        return script
    sm_changes = []

    orig_title = str(script.get("title") or "").strip()
    fixed_title = str(audit.get("fixed_title") or "").strip()
    change_reason = str(audit.get("title_change_reason") or "").strip()
    title_changed = bool(fixed_title and fixed_title != orig_title and 12 <= len(fixed_title) <= 72)
    title_approved = True
    if title_changed:
        if not change_reason:
            change_reason = "Script Critic editorial polish for clarity/accuracy"
        print(f"      [2nd Mind] Polished title -> {fixed_title} (Reason: {change_reason})")
        sm_changes.append(f"title -> {fixed_title} ({change_reason})")
        script["title"] = fixed_title
    script["_title_lineage"] = {
        "initial_generated_title": orig_title,
        "critic_proposed_title": fixed_title or orig_title,
        "title_changed": title_changed,
        "title_change_reason": change_reason if title_changed else "No change requested",
        "title_change_approved": title_approved,
        "final_approved_title": script["title"],
    }

    fixed_q = audit.get("fixed_queries")
    if isinstance(fixed_q, dict):
        for k, v in fixed_q.items():
            try:
                idx = int(k)
                if 0 <= idx < len(script["scenes"]) and isinstance(v, str) and v.strip():
                    sm_changes.append(f"scene[{idx}].query -> {v.strip()}")
                    script["scenes"][idx]["visual_query"] = v.strip()
            except Exception:
                pass
    if audit.get("notes"):
        print(f"      [2nd Mind] Script audit notes: {'; '.join(str(x) for x in audit['notes'][:3])}")
    RUN_TRACE["second_mind_script"] = {"status": "EXECUTED", "provider": "github-models/gemini", "changes": sm_changes[:6]}
    return script


def second_mind_visual_audit(output_mp4: Path, script: dict, work_dir: Path, duration: float, total_clips: int = 0) -> bool:
    """Extracts 3 frames from the finished MP4 and verifies them with Gemini 3.x Vision (with GPT-4o-mini Vision fallback)."""
    qa_block_file = OUTPUT_DIR / ".qa_blocked"
    if qa_block_file.exists():
        qa_block_file.unlink()
    if not output_mp4.exists() or duration <= 2.0:
        RUN_TRACE["second_mind_vision"] = {"status": "SKIPPED_NO_MP4", "frames_sent": 0, "reason": "Missing MP4 or too short"}
        return False

    import base64 as _b64
    prompt_txt = (
        f"You are the final Visual QA Director for FBE Brief (Finance, Business & Economics YouTube channel). "
        f"Video title: '{script.get('title', '')}'. Inspect these 5 frames sampled across the finished MP4. "
        'Reply ONLY valid JSON: {"pass": true, "reason": "ok"}. '
        f"Set pass=false ONLY for severe defects: bizarre off-topic imagery (like viruses, medical cells, cartoons, animals), "
        f"solid black/corrupted frames, or completely unreadable garbled text."
    )

    frame_b64s: List[str] = []
    sample_fracs = (0.03, 0.16, 0.30, 0.44, 0.58, 0.72, 0.85, 0.96) if duration > 120.0 else (0.08, 0.30, 0.52, 0.74, 0.92)
    for idx, frac in enumerate(sample_fracs):
        frame_jpg = work_dir / f"qa_frame_{idx}.jpg"
        ts = max(0.5, min(duration - 0.5, duration * frac))
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(output_mp4), "-vframes", "1", "-q:v", "4", str(frame_jpg)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            )
            if frame_jpg.exists() and frame_jpg.stat().st_size > 2000:
                frame_b64s.append(_b64.b64encode(frame_jpg.read_bytes()).decode("ascii"))
        except Exception:
            continue

    if not frame_b64s:
        RUN_TRACE["second_mind_vision"] = {"status": "FAILED_FRAME_EXTRACT", "frames_sent": 0, "reason": "FFmpeg could not extract frames"}
        return False

    verdict = None
    used_vision_model = ""
    last_err = ""

    # 1. Try Gemini 3.x Vision models (generous maxOutputTokens so thinking models never truncate JSON)
    if GEMINI_API_KEY:
        parts = [{"text": prompt_txt}] + [
            {"inline_data": {"mime_type": "image/jpeg", "data": b}} for b in frame_b64s
        ]
        for v_model in ("gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash"):
            try:
                print(f"[6/6] 2nd Conscious Mind inspecting {len(frame_b64s)} frames via {v_model}...")
                resp = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{v_model}:generateContent",
                    params={"key": GEMINI_API_KEY},
                    headers={"Content-Type": "application/json"},
                    json={
                        "contents": [{"parts": parts}],
                        "generationConfig": {"maxOutputTokens": 2048, "responseMimeType": "application/json"},
                    },
                    timeout=45,
                )
                if resp.status_code != 200:
                    last_err = f"{v_model}: HTTP {resp.status_code}"
                    continue
                cands = resp.json().get("candidates") or []
                rparts = (cands[0].get("content") or {}).get("parts") or [] if cands else []
                txt = "".join(p.get("text", "") for p in rparts if not p.get("thought"))
                parsed = _extract_json_object(txt)
                if isinstance(parsed, dict) and "pass" in parsed:
                    verdict = parsed
                    used_vision_model = v_model
                    break
                last_err = f"{v_model}: unparseable JSON"
            except Exception as exc:
                last_err = f"{v_model}: {exc}"

    # 2. Fallback to GitHub Models GPT-4o-mini Vision if Gemini had a 503 spike
    if verdict is None and GITHUB_TOKEN:
        try:
            print(f"[6/6] 2nd Conscious Mind Vision fallback via openai/gpt-4o-mini...")
            content_list = [{"type": "text", "text": prompt_txt}] + [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}} for b in frame_b64s
            ]
            resp = requests.post(
                "https://models.github.ai/inference/chat/completions",
                headers={"Authorization": f"Bearer {GITHUB_TOKEN}", "Content-Type": "application/json"},
                json={
                    "model": "openai/gpt-4o-mini",
                    "messages": [{"role": "user", "content": content_list}],
                    "response_format": {"type": "json_object"},
                    "max_tokens": 300,
                },
                timeout=45,
            )
            if resp.status_code == 200:
                txt = resp.json()["choices"][0]["message"]["content"]
                parsed = _extract_json_object(txt)
                if isinstance(parsed, dict) and "pass" in parsed:
                    verdict = parsed
                    used_vision_model = "openai/gpt-4o-mini"
            else:
                last_err += f" | gpt-4o-mini: HTTP {resp.status_code}"
        except Exception as exc:
            last_err += f" | gpt-4o-mini: {exc}"

    if verdict is None:
        RUN_TRACE["second_mind_vision"] = {
            "status": "SKIPPED_ALL_VISION_APIS_BUSY",
            "frames_sent": len(frame_b64s),
            "reason": last_err[:160] or "All vision models busy",
        }
        print(f"      [2nd Mind] Vision QA unavailable ({last_err[:120]}); relying on FFmpeg + Script QA.")
        return True

    if verdict.get("pass") is False:
        reason = str(verdict.get("reason", "Visual QA failed"))
        print(f"      [2nd Mind BLOCKED by {used_vision_model}] {reason}")
        qa_block_file.write_text(reason, encoding="utf-8")
        gh_sum = os.getenv("GITHUB_STEP_SUMMARY")
        if gh_sum:
            with open(gh_sum, "a", encoding="utf-8") as f:
                f.write(f"\n> ⚠️ **2nd Mind Visual QA Blocked Upload ({used_vision_model}):** {reason}\n")
        RUN_TRACE["second_mind_vision"] = {
            "status": f"EXECUTED_BLOCKED ({used_vision_model})",
            "frames_sent": len(frame_b64s),
            "reason": reason,
        }
        return False

    RUN_TRACE["second_mind_vision"] = {
        "status": f"EXECUTED_PASS ({used_vision_model})",
        "frames_sent": len(frame_b64s),
        "reason": str(verdict.get("reason", "sampled frames verified clean")),
        "coverage_note": f"Sampled {len(frame_b64s)} frames across {total_clips or 'unknown'} clips (sample QA, not full frame-by-frame scan)",
    }
    print(f"      [2nd Mind] Visual frame inspection PASSED ({used_vision_model}).")
    return True


# ---------------------------------------------------------------------------
# Step 3: Narration, SRT Subtitles, Chapter Timestamps & ASS Captions
# ---------------------------------------------------------------------------
def _ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hrs, rem = divmod(int(seconds), 3600)
    mins, secs = divmod(rem, 60)
    cs = min(99, int(round((seconds - int(seconds)) * 100)))
    return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"


def _srt_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hrs, rem = divmod(int(seconds), 3600)
    mins, secs = divmod(rem, 60)
    ms = min(999, int(round((seconds - int(seconds)) * 1000)))
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _yt_timestamp(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    mins, secs = divmod(seconds, 60)
    return f"{mins:02d}:{secs:02d}"


def build_ass_subtitles(word_timings: List[dict], ass_path: Path, max_words: int = 3) -> None:
    """Word-by-word active-highlight Shorts captions (neon mint active word + crisp white context)."""
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VIDEO_WIDTH}
PlayResY: {VIDEO_HEIGHT}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Shorts,DejaVu Sans,60,&H00FFFFFF,&H009DFF00,&H00000000,&HB0000000,-1,0,0,0,100,100,0,0,1,6,2,2,90,140,600,1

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
        if len(current) >= max_words or cur_chars >= 20 or (ends_sentence and len(current) >= 2):
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)

    for chunk in chunks:
        for active_idx, active_word in enumerate(chunk):
            w_start = active_word["start"]
            if active_idx + 1 < len(chunk):
                w_end = max(chunk[active_idx + 1]["start"], w_start + 0.08)
            else:
                w_end = max(active_word["end"], w_start + 0.14)

            styled_words = []
            for j, w in enumerate(chunk):
                clean_w = w["text"].strip().replace("{", "").replace("}", "").upper()
                if not clean_w:
                    continue
                if j == active_idx:
                    styled_words.append(r"{\c&H009DFF00&\fscx112\fscy112}" + clean_w + r"{\c&H00FFFFFF&\fscx100\fscy100}")
                else:
                    styled_words.append(clean_w)
            if not styled_words:
                continue
            line_text = " ".join(styled_words)
            lines.append(f"Dialogue: 0,{_ass_time(w_start)},{_ass_time(w_end)},Shorts,,0,0,0,,{line_text}\n")
    ass_path.write_text("".join(lines), encoding="utf-8")


def build_srt_subtitles(word_timings: List[dict], srt_path: Path, max_words: int = 9) -> None:
    """Clean YouTube Closed Captions (.srt) for Long-Form 16:9 videos."""
    chunks, current = [], []
    for item in word_timings:
        current.append(item)
        text = item["text"].strip()
        ends_sentence = bool(re.search(r"[.!?]$", text))
        if len(current) >= max_words or (ends_sentence and len(current) >= 4):
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)

    out = []
    for i, chunk in enumerate(chunks, start=1):
        s_t = chunk[0]["start"]
        e_t = max(chunk[-1]["end"], s_t + 0.4)
        phrase = " ".join(w["text"].strip() for w in chunk)
        out.append(f"{i}\n{_srt_time(s_t)} --> {_srt_time(e_t)}\n{phrase}\n\n")
    srt_path.write_text("".join(out), encoding="utf-8")


def clamp_and_sanitize_srt(srt_path: Path, actual_duration: float) -> None:
    """Post-render SRT sanitizer: guarantees 0 <= start < end <= actual_duration with zero overlaps."""
    if not srt_path or not srt_path.exists() or actual_duration <= 0.2:
        return
    raw = srt_path.read_text(encoding="utf-8")
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw) if b.strip()]
    cue_re = re.compile(r"(\d+):(\d+):(\d+),(\d+)\s*-->\s*(\d+):(\d+):(\d+),(\d+)")
    parsed = []
    for blk in blocks:
        lines = blk.splitlines()
        if len(lines) < 2:
            continue
        m = cue_re.search(lines[1])
        if not m:
            continue
        sh, sm, ss, sms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
        eh, em, es, ems = int(m.group(5)), int(m.group(6)), int(m.group(7)), int(m.group(8))
        st = sh * 3600 + sm * 60 + ss + sms / 1000.0
        et = eh * 3600 + em * 60 + es + ems / 1000.0
        text = "\n".join(lines[2:]).strip()
        if text:
            parsed.append([st, et, text])
    if not parsed:
        return
    max_end = max(p[1] for p in parsed)
    target_max = max(0.2, actual_duration - 0.08)
    scale = (target_max / max_end) if max_end > target_max else 1.0
    out_lines = []
    prev_end = 0.0
    for idx, (st, et, text) in enumerate(parsed, start=1):
        st = max(prev_end, min(target_max - 0.06, st * scale))
        et = min(target_max, max(st + 0.05, et * scale))
        if et <= st:
            continue
        prev_end = et
        out_lines.append(f"{idx}\n{_srt_time(st)} --> {_srt_time(et)}\n{text}\n\n")
    srt_path.write_text("".join(out_lines), encoding="utf-8")


def _sanitize_tts_text(text: str) -> str:
    clean = (text or "").replace("&", " and ").replace("<", "").replace(">", "")
    clean = clean.replace("—", ", ").replace("–", ", ")
    return re.sub(r"\s+", " ", clean).strip()


async def _synthesize_single_chunk(text: str, voice: str, out_mp3: Path, rate: str) -> List[dict]:
    voices_to_try = [voice, "en-US-GuyNeural", "en-US-AriaNeural"]
    last_err = None
    for v in voices_to_try:
        for attempt in range(3):
            try:
                communicate = edge_tts.Communicate(text=text, voice=v, rate=rate)
                timings = []
                with open(out_mp3, "wb") as af:
                    async for chunk in communicate.stream():
                        if chunk["type"] == "audio":
                            af.write(chunk["data"])
                        elif chunk["type"] == "WordBoundary":
                            start_s = chunk["offset"] / 10_000_000.0
                            dur_s = chunk["duration"] / 10_000_000.0
                            timings.append({"text": chunk["text"], "start": start_s, "end": start_s + dur_s})
                if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                    return timings
            except Exception as exc:
                last_err = exc
                await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"edge-tts failed after retries: {last_err}")


async def _synthesize_edge_tts(scenes_or_text, voice: str, audio_path: Path, work_dir: Path) -> Tuple[List[dict], List[float]]:
    rate = "+0%" if IS_LONG_FORM else "+2%"
    segments = scenes_or_text if isinstance(scenes_or_text, list) else [str(scenes_or_text)]
    chunk_mp3s, all_timings, exact_durs = [], [], []
    offset_s = 0.0

    for idx, seg in enumerate(segments):
        clean_seg = _sanitize_tts_text(seg)
        if not clean_seg:
            continue
        part_mp3 = work_dir / f"tts_part_{idx:02d}.mp3"
        part_timings = await _synthesize_single_chunk(clean_seg, voice, part_mp3, rate)
        part_dur = get_media_duration(part_mp3)
        if not part_timings:
            words = clean_seg.split()
            step = part_dur / max(len(words), 1)
            part_timings = [{"text": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(words)]
        for wt in part_timings:
            all_timings.append({"text": wt["text"], "start": wt["start"] + offset_s, "end": wt["end"] + offset_s})
        chunk_mp3s.append(part_mp3)
        exact_durs.append(round(part_dur, 3))
        offset_s += part_dur

    if len(chunk_mp3s) == 1:
        shutil.copy(chunk_mp3s[0], audio_path)
    else:
        lst = work_dir / "tts_concat.txt"
        lst.write_text("\n".join(f"file '{p.resolve()}'" for p in chunk_mp3s) + "\n", encoding="utf-8")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-ar", "44100", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "192k", str(audio_path)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
    return all_timings, exact_durs


def get_media_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True,
    ).strip()
    return float(out)


def compute_synced_scene_durations(scenes: List[dict], word_timings: List[dict], total_duration: float) -> List[float]:
    counts = [max(1, len(s["narration_segment"].split())) for s in scenes]
    total_words = sum(counts)
    if len(word_timings) >= len(scenes) * 2:
        durs, cursor, prev_t = [], 0, 0.0
        for idx, cnt in enumerate(counts):
            if idx == len(counts) - 1:
                dur = max(2.2, total_duration - prev_t + 0.30)
            else:
                t_idx = min(len(word_timings) - 1, int(round((cursor + cnt) / total_words * len(word_timings))) - 1)
                end_t = max(prev_t + 2.0, word_timings[max(0, t_idx)]["end"])
                dur = end_t - prev_t
                prev_t = end_t
            durs.append(round(dur, 3))
            cursor += cnt
        return durs
    return [round(max(2.0, (cnt / total_words) * (total_duration + 0.30)), 3) for cnt in counts]


def generate_voiceover(scenes: List[dict], work_dir: Path) -> Tuple[Path, Optional[Path], Optional[Path], float, List[float]]:
    seg_texts = [s["narration_segment"].strip() for s in scenes]
    print(f"[3/6] Generating {'Long-Form' if IS_LONG_FORM else 'Short'} narration chapter-by-chapter via edge-tts ({VOICE})...")
    audio_path = work_dir / "voiceover.mp3"
    word_timings, exact_durs = asyncio.run(_synthesize_edge_tts(seg_texts, VOICE, audio_path, work_dir))
    duration = get_media_duration(audio_path)
    scene_durations = exact_durs if len(exact_durs) == len(scenes) else compute_synced_scene_durations(scenes, word_timings, duration)
    ass_path = None
    srt_path = None
    # Scale/clamp subtitle timestamps strictly within actual rendered audio duration
    if word_timings and duration > 0.5:
        max_wt = max(w["end"] for w in word_timings)
        scale_f = (duration - 0.10) / max_wt if max_wt > duration - 0.05 else 1.0
        for w in word_timings:
            w["start"] = round(min(duration - 0.15, w["start"] * scale_f), 3)
            w["end"] = round(min(duration - 0.05, max(w["start"] + 0.05, w["end"] * scale_f)), 3)
    if IS_LONG_FORM:
        srt_path = OUTPUT_DIR / "subtitles.srt"
        build_srt_subtitles(word_timings, srt_path)
    else:
        ass_path = work_dir / "captions.ass"
        build_ass_subtitles(word_timings, ass_path)

    print(f"      Duration: {duration:.2f}s ({duration/60:.1f} min) | Scenes: {len(scene_durations)}")
    return audio_path, ass_path, srt_path, duration, scene_durations


def generate_transition_sfx_wav(duration: float, cut_times: List[float], out_wav: Path) -> None:
    """
    Generate crisp, subtle whoosh + soft pop accents at major scene/chapter cuts
    so viewers get a natural audio pattern-interrupt (100% procedural, copyright-free).
    """
    sample_rate = 22050
    total_samples = int((duration + 0.5) * sample_rate)
    samples = [0.0] * total_samples

    for ct in cut_times:
        if ct <= 0.2 or ct >= duration - 0.5:
            continue
        start_i = int(ct * sample_rate)
        # 0.28s soft filtered sweep + subtle 660Hz->440Hz pop
        sfx_len = int(0.28 * sample_rate)
        for j in range(sfx_len):
            idx = start_i + j
            if idx >= total_samples:
                break
            t = j / sample_rate
            env = math.sin(math.pi * (j / sfx_len)) ** 2
            tone = math.sin(2.0 * math.pi * (520.0 - 240.0 * (j / sfx_len)) * t)
            noise = random.uniform(-0.35, 0.35)
            samples[idx] += (tone * 0.14 + noise * 0.08) * env

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        for start in range(0, total_samples, 8192):
            end = min(start + 8192, total_samples)
            buf = bytearray()
            for i in range(start, end):
                s = int(max(-1.0, min(1.0, samples[i])) * 32767)
                buf += struct.pack("<h", s)
            wf.writeframes(buf)


def generate_ambient_music_wav(duration: float, out_wav: Path) -> None:
    sample_rate = 22050
    total_samples = int((duration + 0.5) * sample_rate)
    chords = [
        (130.81, 164.81, 196.00, 246.94),
        (110.00, 130.81, 164.81, 196.00),
        (87.31,  130.81, 164.81, 174.61),
        (98.00,  146.83, 196.00, 246.94),
    ]
    chord_len = 5.0 if IS_LONG_FORM else 4.0
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        for start in range(0, total_samples, 8192):
            end = min(start + 8192, total_samples)
            buf = bytearray()
            for i in range(start, end):
                t = i / sample_rate
                chord = chords[int(t // chord_len) % len(chords)]
                local_t = t % chord_len
                env = min(local_t / 0.5, 1.0) * min((chord_len - local_t) / 0.5, 1.0)
                fade = min(t / 1.2, 1.0) * min((duration - t) / 1.5, 1.0) if t < duration else 0.0
                val = sum(math.sin(2.0 * math.pi * f * t) for f in chord) / len(chord)
                sample = int(max(-1.0, min(1.0, val * env * max(0.0, fade) * 0.11)) * 32767)
                buf += struct.pack("<h", sample)
            wf.writeframes(buf)


# ---------------------------------------------------------------------------
# Step 4: Dual-Format Visual Engine (16:9 Widescreen OR 9:16 Vertical)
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


def _generate_chapter_artwork(prompt: str, visual_query: str = "finance") -> Optional[Image.Image]:
    """Generates a custom editorial illustration via Gemini Image API (or Pixabay photo fallback) for creative chapter cards."""
    if GEMINI_API_KEY and prompt:
        try:
            r = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-3-pro-image:generateContent",
                headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
                json={"contents": [{"parts": [{"text": f"{prompt}. Dark obsidian & emerald editorial magazine style, dramatic lighting, strictly text-free, no letters, no watermarks."}]}]},
                timeout=35,
            )
            if r.status_code == 200:
                for pt in r.json().get("candidates", [{}])[0].get("content", {}).get("parts", []):
                    b64 = (pt.get("inlineData") or {}).get("data")
                    if b64:
                        from io import BytesIO
                        return Image.open(BytesIO(base64.b64decode(b64))).convert("RGB")
        except Exception:
            pass
    if PIXABAY_API_KEY:
        try:
            rp = requests.get(
                "https://pixabay.com/api/",
                params={"key": PIXABAY_API_KEY, "q": visual_query or "stock market", "image_type": "photo", "per_page": 10, "safesearch": "true"},
                timeout=15,
            )
            if rp.status_code == 200:
                hits = [h for h in rp.json().get("hits", []) if _is_valid_pixabay_hit(h)]
                if hits:
                    u = random.choice(hits[:5]).get("largeImageURL")
                    if u:
                        from io import BytesIO
                        ir = requests.get(u, timeout=15)
                        if ir.status_code == 200:
                            return Image.open(BytesIO(ir.content)).convert("RGB")
        except Exception:
            pass
    return None


def create_widescreen_chapter_slide(
    scene_idx: int,
    total_scenes: int,
    pillar: str,
    chapter_title: str,
    headline: str,
    out_png: Path,
    channel_name: str = "",
    chart_data: Optional[dict] = None,
) -> None:
    """Clean 1920x1080 dark editorial chapter card with dynamic story-grounded data visuals."""
    pal = SCENE_PALETTES[scene_idx % len(SCENE_PALETTES)]
    accent = pal["accent"]
    img = Image.new("RGB", (VIDEO_WIDTH, VIDEO_HEIGHT), pal["bg_top"])
    draw = ImageDraw.Draw(img)

    r1, g1, b1 = pal["bg_top"]
    r2, g2, b2 = pal["bg_bot"]
    for y in range(0, VIDEO_HEIGHT, 4):
        t = y / VIDEO_HEIGHT
        draw.rectangle([(0, y), (VIDEO_WIDTH, y + 4)], fill=(int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t)))

    ov = Image.new("RGBA", (VIDEO_WIDTH, VIDEO_HEIGHT), (0, 0, 0, 0))
    g = ImageDraw.Draw(ov)
    g.rectangle([(0, 0), (VIDEO_WIDTH, 12)], fill=(*accent, 255))

    for x in range(120, VIDEO_WIDTH, 160):
        g.line([(x, 0), (x, VIDEO_HEIGHT)], fill=(255, 255, 255, 12), width=2)
    for y in range(120, VIDEO_HEIGHT, 160):
        g.line([(0, y), (VIDEO_WIDTH, y)], fill=(255, 255, 255, 12), width=2)

    pf = _load_font(28, bold=True)
    pt = f"CHAPTER {scene_idx + 1} OF {total_scenes}  •  {pillar.upper()[:22]}"
    pb = g.textbbox((0, 0), pt, font=pf)
    pw = pb[2] - pb[0] + 54
    g.rounded_rectangle([(120, 120), (120 + pw, 176)], radius=28, fill=(*accent, 38), outline=(*accent, 200), width=2)
    g.text((147, 133), pt, font=pf, fill=(255, 255, 255, 240))

    if channel_name:
        bf = _load_font(28, bold=True)
        bb = g.textbbox((0, 0), channel_name.upper(), font=bf)
        g.text((VIDEO_WIDTH - 120 - (bb[2] - bb[0]), 133), channel_name.upper(), font=bf, fill=(203, 213, 225, 200))

    cf = _load_font(38, bold=True)
    g.text((120, 270), chapter_title[:56], font=cf, fill=(*accent, 255))

    hf = _load_font(76, bold=True)
    wrapped = textwrap.wrap(headline, width=22)[:3]
    for idx, line in enumerate(wrapped):
        g.text((120, 350 + idx * 94), line, font=hf, fill=(248, 250, 252, 255))

    # Right-side data panel container
    g.rounded_rectangle([(1170, 260), (1820, 860)], radius=28, fill=(8, 15, 28, 215), outline=(*accent, 140), width=2)
    title_f = _load_font(24, bold=True)
    val_f = _load_font(32, bold=True)
    lbl_f = _load_font(22, bold=False)

    cd = chart_data if isinstance(chart_data, dict) else {}
    ctype = str(cd.get("type", "")).lower()
    ctitle = _trim_words(str(cd.get("title", chapter_title)).upper(), 28)
    while g.textbbox((0, 0), ctitle, font=title_f)[2] > 565 and len(ctitle) > 10:
        ctitle = ctitle[:-2].rstrip() + "…"
    g.text((1210, 298), ctitle, font=title_f, fill=(226, 232, 240, 235))

    if ctype == "artwork":
        art_img = _generate_chapter_artwork(str(cd.get("prompt") or headline), visual_query=str(cd.get("visual_query") or headline))
        if art_img is not None:
            # Fit & center-crop artwork into right magazine frame (1195, 360) -> (1795, 835)
            fw, fh = 600, 475
            aw, ah = art_img.size
            scale = max(fw / max(1, aw), fh / max(1, ah))
            resized = art_img.resize((int(aw * scale), int(ah * scale)), Image.Resampling.LANCZOS)
            left = (resized.width - fw) // 2
            top = (resized.height - fh) // 2
            cropped = resized.crop((left, top, left + fw, top + fh)).convert("RGBA")
            # Rounded mask
            mask = Image.new("L", (fw, fh), 0)
            ImageDraw.Draw(mask).rounded_rectangle([(0, 0), (fw, fh)], radius=20, fill=255)
            ov.paste(cropped, (1195, 360), mask)
            g.rounded_rectangle([(1195, 360), (1795, 835)], radius=20, outline=(*accent, 200), width=3)
        else:
            ctype = "flow"

    if ctype == "flow":
        steps = cd.get("steps") if isinstance(cd.get("steps"), list) and len(cd["steps"]) >= 2 else [
            "1. Hidden Incentive", "2. Structural Pressure", "3. Market Impact"
        ]
        steps = [str(s)[:28] for s in steps[:3]]
        step_f = _load_font(28, bold=True)
        for si, stxt in enumerate(steps):
            y0 = 385 + si * 150
            g.rounded_rectangle([(1215, y0), (1775, y0 + 102)], radius=18, fill=(15, 25, 44, 235), outline=(*accent, 190 if si == len(steps) - 1 else 115), width=2)
            g.ellipse([(1240, y0 + 28), (1286, y0 + 74)], fill=(*accent, 235))
            g.text((1254, y0 + 35), str(si + 1), font=_load_font(26, True), fill=(8, 15, 28, 255))
            g.text((1310, y0 + 35), stxt, font=step_f, fill=(248, 250, 252, 255))
            if si < len(steps) - 1:
                g.line([(1495, y0 + 104), (1495, y0 + 144)], fill=(*accent, 220), width=4)
                g.polygon([(1484, y0 + 134), (1506, y0 + 134), (1495, y0 + 148)], fill=(*accent, 220))
    elif ctype == "bars" and isinstance(cd.get("items"), list) and len([x for x in cd["items"] if isinstance(x, dict)]) >= 2:
        items = [x for x in cd["items"] if isinstance(x, dict)][:4]
        def _safe_num(v) -> float:
            try:
                return max(1.0, float(re.sub(r"[^0-9.\-]", "", str(v)) or 10.0))
            except Exception:
                return 10.0
        vals = [_safe_num(it.get("value", 10)) for it in items]
        max_v = max(vals) or 1.0
        base_y = 770
        max_h = 340
        slot_w = 560 // len(items)
        for i, it in enumerate(items):
            bh = int((vals[i] / max_v) * max_h)
            bx0 = 1225 + i * slot_w
            bx1 = bx0 + min(92, slot_w - 28)
            g.rounded_rectangle([(bx0, base_y - bh), (bx1, base_y)], radius=14, fill=(*accent, min(255, 130 + i * 35)))
            max_lbl_w = max(72, slot_w - 18)
            disp_f = _load_font(22, bold=True)
            disp = str(it.get("display", int(vals[i])))[:10]
            while g.textbbox((0, 0), disp, font=disp_f)[2] > max_lbl_w and len(disp) > 3:
                disp = disp[:-2].rstrip() + "…"
            g.text((bx0, base_y - bh - 36), disp, font=disp_f, fill=(255, 255, 255, 245))
            lbl_s_f = _load_font(19, bold=False)
            lbl = str(it.get("label", ""))[:10]
            while g.textbbox((0, 0), lbl, font=lbl_s_f)[2] > max_lbl_w and len(lbl) > 3:
                lbl = lbl[:-2].rstrip() + "…"
            g.text((bx0, base_y + 16), lbl, font=lbl_s_f, fill=(148, 163, 184, 230))
        g.line([(1205, base_y + 4), (1785, base_y + 4)], fill=(255, 255, 255, 90), width=3)
    elif ctype == "compare" and cd.get("left_val") and cd.get("right_val"):
        g.rounded_rectangle([(1210, 380), (1480, 810)], radius=22, fill=(255, 255, 255, 18), outline=(255, 255, 255, 70), width=2)
        g.rounded_rectangle([(1510, 380), (1780, 810)], radius=22, fill=(*accent, 38), outline=(*accent, 220), width=3)
        g.text((1240, 420), str(cd.get("left_label", "BASELINE"))[:14].upper(), font=lbl_f, fill=(203, 213, 225, 220))
        g.text((1540, 420), str(cd.get("right_label", "OPTIMIZED"))[:14].upper(), font=lbl_f, fill=(*accent, 255))
        big_f = _load_font(54, bold=True)
        g.text((1240, 560), str(cd.get("left_val", ""))[:10], font=big_f, fill=(244, 63, 94, 240))
        g.text((1540, 560), str(cd.get("right_val", ""))[:10], font=big_f, fill=(*accent, 255))
    elif ctype == "stat" and cd.get("big_number"):
        big_f = _load_font(124, bold=True)
        num_str = str(cd["big_number"])[:10]
        nb = g.textbbox((0, 0), num_str, font=big_f)
        nx = 1495 - (nb[2] - nb[0]) // 2
        g.text((nx, 440), num_str, font=big_f, fill=(*accent, 255))
        cap = textwrap.wrap(str(cd.get("caption", "")), width=28)[:2]
        for ci, cline in enumerate(cap):
            cb = g.textbbox((0, 0), cline, font=title_f)
            g.text((1495 - (cb[2] - cb[0]) // 2, 650 + ci * 42), cline, font=title_f, fill=(226, 232, 240, 230))
    else:
        # Rotate 3 distinct clean visuals kept strictly below y=390 so they NEVER overlap the card title
        vmode = scene_idx % 3
        if vmode == 0:
            pts = [(1230 + i * 68, int(790 - (i ** 1.65) * 11)) for i in range(9)]
            g.line([(1215, 800), (1785, 800)], fill=(255, 255, 255, 90), width=3)
            g.line(pts, fill=(*accent, 235), width=9)
            for px, py in pts[::2]:
                g.ellipse([(px - 10, py - 10), (px + 10, py + 10)], fill=(255, 255, 255, 240), outline=(*accent, 255), width=4)
        elif vmode == 1:
            bars = [130, 210, 175, 285, 360]
            base_y = 800
            for i, bh in enumerate(bars):
                bx0 = 1230 + i * 110
                g.rounded_rectangle([(bx0, base_y - bh), (bx0 + 72, base_y)], radius=14, fill=(*accent, min(255, 110 + i * 36)))
            g.line([(1210, base_y + 4), (1785, base_y + 4)], fill=(255, 255, 255, 95), width=3)
        else:
            g.rounded_rectangle([(1210, 390), (1480, 810)], radius=20, fill=(255, 255, 255, 16), outline=(255, 255, 255, 65), width=2)
            g.rounded_rectangle([(1510, 390), (1780, 810)], radius=20, fill=(*accent, 34), outline=(*accent, 215), width=3)
            g.text((1245, 430), "SHORT-TERM", font=lbl_f, fill=(203, 213, 225, 220))
            g.text((1545, 430), "LONG-TERM", font=lbl_f, fill=(*accent, 255))
            g.rounded_rectangle([(1250, 620), (1440, 765)], radius=14, fill=(244, 63, 94, 170))
            g.rounded_rectangle([(1550, 500), (1740, 765)], radius=14, fill=(*accent, 225))

    bar_w = VIDEO_WIDTH - 240
    g.rounded_rectangle([(120, 960), (120 + bar_w, 972)], radius=6, fill=(255, 255, 255, 40))
    g.rounded_rectangle([(120, 960), (120 + int(bar_w * (scene_idx + 1) / total_scenes), 972)], radius=6, fill=(*accent, 255))

    Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB").save(out_png, "PNG")


def create_short_editorial_png(
    scene_idx: int, total_scenes: int, pillar: str, headline: str, layout: str, out_png: Path, channel_name: str = ""
) -> None:
    pal = SCENE_PALETTES[scene_idx % len(SCENE_PALETTES)]
    accent = pal["accent"]
    img = Image.new("RGB", (VIDEO_WIDTH, VIDEO_HEIGHT), pal["bg_top"])
    draw = ImageDraw.Draw(img)
    r1, g1, b1 = pal["bg_top"]
    r2, g2, b2 = pal["bg_bot"]
    for y in range(0, VIDEO_HEIGHT, 4):
        t = y / VIDEO_HEIGHT
        draw.rectangle([(0, y), (VIDEO_WIDTH, y + 4)], fill=(int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t)))

    ov = Image.new("RGBA", (VIDEO_WIDTH, VIDEO_HEIGHT), (0, 0, 0, 0))
    g = ImageDraw.Draw(ov)
    g.rectangle([(0, 0), (VIDEO_WIDTH, 14)], fill=(*accent, 255))

    if channel_name:
        bf = _load_font(30, bold=True)
        bb = g.textbbox((0, 0), channel_name.upper(), font=bf)
        g.text(((VIDEO_WIDTH - (bb[2] - bb[0])) // 2, 95), channel_name.upper(), font=bf, fill=(226, 232, 240, 210))

    pf = _load_font(28, bold=True)
    pt = pillar.upper()[:24]
    pb = g.textbbox((0, 0), pt, font=pf)
    pw = pb[2] - pb[0] + 54
    px0 = (VIDEO_WIDTH - pw) // 2
    g.rounded_rectangle([(px0, 180), (px0 + pw, 238)], radius=29, fill=(*accent, 38), outline=(*accent, 190), width=2)
    g.text((px0 + 27, 193), pt, font=pf, fill=(255, 255, 255, 240))

    head_font = _load_font(62, bold=True)
    layouts = ["hook_hero", "context_card", "bar_chart", "comparison_split", "quote_spotlight", "payoff_takeaway"]
    mode = layout if layout in layouts else layouts[scene_idx % len(layouts)]

    if mode == "bar_chart":
        for idx, line in enumerate(textwrap.wrap(headline, width=18)[:3]):
            lb = g.textbbox((0, 0), line, font=head_font)
            g.text(((VIDEO_WIDTH - (lb[2] - lb[0])) // 2, 330 + idx * 78), line, font=head_font, fill=(248, 250, 252, 255))
        for i, bh in enumerate((150, 235, 200, 315, 420)):
            bx0 = 160 + i * 162
            g.rounded_rectangle([(bx0, 1160 - bh), (bx0 + 102, 1160)], radius=18, fill=(*accent, min(255, 95 + i * 38)))
    elif mode == "payoff_takeaway":
        g.rounded_rectangle([(85, 375), (VIDEO_WIDTH - 85, 930)], radius=36, fill=(*accent, 238))
        g.text((140, 425), "KEY TAKEAWAY", font=_load_font(32, True), fill=(10, 17, 32, 210))
        for idx, line in enumerate(textwrap.wrap(headline, width=17)[:4]):
            g.text((140, 505 + idx * 82), line, font=head_font, fill=(10, 17, 32, 255))
    else:
        g.rounded_rectangle([(85, 390), (VIDEO_WIDTH - 85, 910)], radius=32, fill=(15, 23, 42, 215), outline=(*accent, 165), width=3)
        g.rounded_rectangle([(115, 435), (127, 865)], radius=6, fill=(*accent, 255))
        wrapped = textwrap.wrap(headline, width=17)[:4]
        start_y = 390 + (520 - len(wrapped) * 82) // 2
        for idx, line in enumerate(wrapped):
            g.text((165, start_y + idx * 82), line, font=head_font, fill=(248, 250, 252, 255))

    bar_w = VIDEO_WIDTH - 180
    g.rounded_rectangle([(90, 1780), (90 + bar_w, 1792)], radius=6, fill=(255, 255, 255, 45))
    g.rounded_rectangle([(90, 1780), (90 + int(bar_w * (scene_idx + 1) / total_scenes), 1792)], radius=6, fill=(*accent, 255))
    Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB").save(out_png, "PNG")


_BANNED_PIXABAY_TAGS = {
    "virus", "coronavirus", "covid", "covid-19", "bacteria", "microbe", "germ",
    "blood", "surgery", "hospital", "vaccine", "syringe", "skeleton", "skull",
    "zombie", "anime", "cartoon", "confetti", "wedding", "baby", "puppy", "kitten",
}


def _is_valid_pixabay_hit(hit: dict) -> bool:
    tags_str = str(hit.get("tags", "")).lower()
    tag_words = {t.strip() for t in re.split(r"[,\s]+", tags_str) if t.strip()}
    return not bool(tag_words & _BANNED_PIXABAY_TAGS)


def fetch_pixabay_broll(scenes: List[dict], work_dir: Path, used_media: Optional[set] = None) -> Optional[Tuple[List[Path], List[str], List[str]]]:
    if not PIXABAY_API_KEY:
        return None
    print(f"[4/6] Fetching {len(scenes)} HD {'landscape' if IS_LONG_FORM else 'vertical'} clips from Pixabay...")
    used_ids = set(used_media or set())
    new_media_ids, clips, credits = [], [], []
    fallbacks = ["stock market graph", "city skyline night", "gold bars", "dollar bills cash", "digital data network", "wall street"]

    for idx, scene in enumerate(scenes):
        queries = [scene.get("visual_query") or "finance", fallbacks[idx % len(fallbacks)]]
        got = False
        for q in queries:
            try:
                page_num = random.randint(1, 3)
                resp = requests.get(
                    "https://pixabay.com/api/videos/",
                    params={"key": PIXABAY_API_KEY, "q": q, "per_page": 20, "page": page_num, "safesearch": "true"},
                    timeout=25,
                )
                if resp.status_code != 200:
                    continue
                raw_hits = [h for h in resp.json().get("hits", []) if _is_valid_pixabay_hit(h) and f"pixvid:{h.get('id')}" not in used_ids]
                if not raw_hits and page_num != 1:
                    resp = requests.get("https://pixabay.com/api/videos/", params={"key": PIXABAY_API_KEY, "q": q, "per_page": 20, "page": 1, "safesearch": "true"}, timeout=25)
                    if resp.status_code == 200:
                        raw_hits = [h for h in resp.json().get("hits", []) if _is_valid_pixabay_hit(h) and f"pixvid:{h.get('id')}" not in used_ids]
                hits = raw_hits[:6]
                random.shuffle(hits)
                for h in hits:
                    hid = f"pixvid:{h.get('id')}"
                    if hid in used_ids:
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
                    used_ids.add(hid)
                    new_media_ids.append(hid)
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
    return clips, credits, new_media_ids


def fetch_stock_photos_pool(queries: List[str], work_dir: Path, max_photos: int = 6, used_media: Optional[set] = None) -> Tuple[List[Path], List[str], List[str]]:
    """
    Expands visual variety beyond Pixabay Videos using:
      1. Pixabay Images API (same PIXABAY_API_KEY, millions of high-res photos)
      2. Wikimedia Commons API (keyless, free public-domain/CC historical & finance photos)
    """
    photos, credits, new_media_ids = [], [], []
    seen_urls = set(used_media or set())

    # 1. Pixabay Photos API
    if PIXABAY_API_KEY:
        for q in queries:
            if len(photos) >= max_photos:
                break
            try:
                r = requests.get(
                    "https://pixabay.com/api/",
                    params={"key": PIXABAY_API_KEY, "q": q, "image_type": "photo", "per_page": 10, "safesearch": "true"},
                    timeout=15,
                )
                if r.status_code != 200:
                    continue
                for h in r.json().get("hits", [])[:8]:
                    hid = f"piximg:{h.get('id')}"
                    if not _is_valid_pixabay_hit(h) or hid in seen_urls:
                        continue
                    img_url = h.get("largeImageURL") or h.get("webformatURL")
                    if not img_url or img_url in seen_urls:
                        continue
                    ext_p = work_dir / f"photo_{len(photos):02d}.jpg"
                    ir = requests.get(img_url, timeout=20)
                    if ir.status_code == 200 and len(ir.content) > 15_000:
                        ext_p.write_bytes(ir.content)
                        seen_urls.add(img_url)
                        seen_urls.add(hid)
                        new_media_ids.append(hid)
                        photos.append(ext_p)
                        credits.append(f"- Photo by {h.get('user', 'Pixabay Creator')} on Pixabay ({h.get('pageURL', 'https://pixabay.com')})")
                        if len(photos) >= max_photos:
                            break
            except Exception:
                continue

    # 2. Wikimedia Commons Keyless Fallback (great for real-world landmarks & economic history)
    if len(photos) < max_photos:
        for q in queries[:3]:
            if len(photos) >= max_photos:
                break
            try:
                wr = requests.get(
                    "https://commons.wikimedia.org/w/api.php",
                    params={
                        "action": "query", "generator": "search", "gsrsearch": f"{q} filetype:bitmap",
                        "gsrnamespace": 6, "gsrlimit": 5, "prop": "imageinfo",
                        "iiprop": "url|mime|extmetadata", "iiurlwidth": 1280, "format": "json",
                    },
                    headers={"User-Agent": "FBEBriefBot/3.0 (educational finance channel)"},
                    timeout=15,
                )
                if wr.status_code != 200:
                    continue
                pages = (wr.json().get("query") or {}).get("pages", {}).values()
                for pg in pages:
                    info = (pg.get("imageinfo") or [{}])[0]
                    u = info.get("thumburl") or info.get("url")
                    mime = str(info.get("mime", ""))
                    if not u or u in seen_urls or "jpeg" not in mime.lower():
                        continue
                    ext_p = work_dir / f"photo_{len(photos):02d}.jpg"
                    ir = requests.get(u, headers={"User-Agent": "FBEBriefBot/3.0"}, timeout=20)
                    if ir.status_code == 200 and len(ir.content) > 15_000:
                        ext_p.write_bytes(ir.content)
                        seen_urls.add(u)
                        photos.append(ext_p)
                        credits.append(f"- Wikimedia Commons: {pg.get('title', 'File')} ({info.get('descriptionurl', 'https://commons.wikimedia.org')})")
                        if len(photos) >= max_photos:
                            break
            except Exception:
                continue

    return photos, credits, new_media_ids


def build_visual_clips(script: dict, scene_durations: List[float], work_dir: Path, channel_name: str = "", used_media: Optional[set] = None) -> Tuple[List[Path], List[str], List[float], List[str]]:
    """
    Retention Engine 3.0:
    - Never loops 1 clip for 60 seconds!
    - For Long-Form, splits each chapter into ~8-second visual beats, interleaving
      varied Pixabay HD stock clips with crisp 16:9 Capital Ledger infographic/chart cards.
    - Returns (clip_paths, credits, actual_beat_durations) for exact xfade + SFX sync.
    """
    scenes = script["scenes"]
    pillar = script.get("pillar", "PERSONAL FINANCE")

    if IS_LONG_FORM:
        # Expand each chapter into 8-second visual beats (1 chapter card + B-roll cuts)
        beats = []
        for ch_idx, (scene, ch_dur) in enumerate(zip(scenes, scene_durations)):
            ch_title = scene.get("chapter_title") or f"Chapter {ch_idx + 1}"
            hl = scene.get("headline") or ch_title
            q_base = scene.get("visual_query") or "finance"
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", scene["narration_segment"]) if s.strip()]
            num_beats = max(2, min(len(sents) if sents else 2, int(round(ch_dur / 8.5))))
            # Partition sentences sequentially across beats so on-screen text matches the exact spoken pace
            groups = []
            if sents:
                per_g = max(1, len(sents) / num_beats)
                for b in range(num_beats):
                    s0 = int(round(b * per_g))
                    s1 = int(round((b + 1) * per_g)) if b < num_beats - 1 else len(sents)
                    grp = sents[s0:s1] or [sents[min(s0, len(sents) - 1)]]
                    groups.append(" ".join(grp))
            else:
                groups = [hl] * num_beats
            word_weights = [max(1, len(g.split())) for g in groups]
            tot_w = sum(word_weights) or 1
            alloc_durs = [round(ch_dur * (w / tot_w), 3) for w in word_weights]
            # Absorb rounding remainder into final beat so sum(beat_durs) == ch_dur exactly
            alloc_durs[-1] = round(max(1.5, ch_dur - sum(alloc_durs[:-1])), 3)
            for b, (grp_txt, b_dur) in enumerate(zip(groups, alloc_durs)):
                phrase = _trim_words(grp_txt, 44)
                beats.append({
                    "ch_idx": ch_idx,
                    "beat_in_ch": b,
                    "is_card": (b == 0 or (b == num_beats - 1 and num_beats >= 4)),
                    "chapter_title": ch_title,
                    "headline": hl if b == 0 else phrase,
                    "visual_query": q_base if b % 2 == 0 else random.choice(["stock market graph", "city skyline night", "dollar bills cash", "wall street", "digital data network"]),
                    "dur": b_dur,
                })

        # Fetch a diverse pool of up to 14 unique Pixabay clips (fast, ~15s total download)
        pix_pool, credits, lf_media_ids = [], [], []
        if PIXABAY_API_KEY:
            print(f"[4/6] Building {len(beats)} fast-paced 16:9 documentary beats (B-roll + infographic cards)...")
            used_ids = {x.replace("pixvid:", "") for x in (used_media or set())}
            lf_queries = ["stock market graph", "city skyline night", "gold bars", "dollar bills cash", "digital data network", "wall street", "economy trade", "banking finance"]
            random.shuffle(lf_queries)
            for q in lf_queries:
                if len(pix_pool) >= 12:
                    break
                try:
                    pg = random.randint(1, 4)
                    resp = requests.get(
                        "https://pixabay.com/api/videos/",
                        params={"key": PIXABAY_API_KEY, "q": q, "per_page": 20, "page": pg, "safesearch": "true"},
                        timeout=20,
                    )
                    if resp.status_code != 200:
                        continue
                    raw_hits = [h for h in resp.json().get("hits", []) if _is_valid_pixabay_hit(h) and str(h.get("id")) not in used_ids]
                    hits = raw_hits[:5]
                    random.shuffle(hits)
                    for h in hits[:3]:
                        if h.get("id") in used_ids:
                            continue
                        vids = h.get("videos", {})
                        dl_url = (vids.get("medium") or vids.get("small") or vids.get("large") or {}).get("url")
                        if not dl_url:
                            continue
                        cf = work_dir / f"pool_{len(pix_pool):02d}.mp4"
                        with requests.get(dl_url, stream=True, timeout=45) as r:
                            r.raise_for_status()
                            with open(cf, "wb") as f:
                                for chunk in r.iter_content(chunk_size=1024 * 256):
                                    f.write(chunk)
                        used_ids.add(str(h["id"]))
                        lf_media_ids.append(f"pixvid:{h['id']}")
                        pix_pool.append(cf)
                        credits.append(f"- Video by {h.get('user', 'Pixabay Creator')} on Pixabay ({h.get('pageURL', 'https://pixabay.com')})")
                except Exception:
                    continue

        norm_clips, beat_durs = [], []
        for idx, bt in enumerate(beats):
            clip_len = bt["dur"] + (XFADE_DURATION if idx < len(beats) - 1 else 0.0)
            norm = work_dir / f"beat_{idx:03d}.mp4"
            beat_durs.append(bt["dur"])

            # No xfade overlap needed when >14 beats (uses per-clip fade + fast concat)
            clip_len = bt["dur"]
            fade_out_st = max(0.3, clip_len - 0.18)
            if bt["is_card"] or not pix_pool:
                card_png = work_dir / f"card_{idx:03d}.png"
                create_widescreen_chapter_slide(
                    bt["ch_idx"], len(scenes), pillar, bt["chapter_title"], bt["headline"], card_png, channel_name,
                    chart_data=scenes[bt["ch_idx"]].get("chart_data"),
                )
                frames = max(int(math.ceil(clip_len * VIDEO_FPS)), 24)
                vf_card = (
                    f"zoompan=z='min(zoom+0.0004,1.05)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                    f"d={frames}:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:fps={VIDEO_FPS},setsar=1,"
                    f"fade=t=in:st=0:d=0.18,fade=t=out:st={fade_out_st:.3f}:d=0.18"
                )
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-i", str(card_png), "-vf", vf_card,
                        "-t", f"{clip_len:.3f}", "-c:v", "libx264", "-preset", "veryfast",
                        "-r", str(VIDEO_FPS), "-vsync", "cfr", "-pix_fmt", "yuv420p", "-video_track_timescale", "90000", str(norm),
                    ],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                )
            else:
                raw = pix_pool[idx % len(pix_pool)]
                callout = _trim_words(bt["headline"].replace("'", "").replace(":", ""), 38)
                ch_lbl = _trim_words(bt["chapter_title"].replace("'", "").replace(":", ""), 34)
                vf = (
                    f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:force_original_aspect_ratio=increase,"
                    f"crop={VIDEO_WIDTH}:{VIDEO_HEIGHT},setsar=1,fps={VIDEO_FPS},setpts=PTS-STARTPTS,"
                    f"eq=brightness=-0.10:contrast=1.08,"
                    f"drawbox=x=60:y=50:w=620:h=52:color=black@0.58:t=fill,"
                    f"drawtext=text='CH {bt['ch_idx']+1}  -  {ch_lbl}':fontcolor=0x34D399:fontsize=24:x=82:y=64,"
                    f"drawbox=x=60:y=ih-136:w=iw-120:h=82:color=black@0.65:t=fill,"
                    f"drawtext=text='{callout}':fontcolor=white:fontsize=30:x=95:y=h-108,"
                    f"fade=t=in:st=0:d=0.18,fade=t=out:st={fade_out_st:.3f}:d=0.18"
                )
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(raw),
                        "-t", f"{clip_len:.3f}", "-vf", vf, "-an",
                        "-c:v", "libx264", "-preset", "veryfast", "-r", str(VIDEO_FPS), "-vsync", "cfr", "-pix_fmt", "yuv420p",
                        "-video_track_timescale", "90000", str(norm),
                    ],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                )
            norm_clips.append(norm)
        return norm_clips, credits, beat_durs, lf_media_ids

    # Shorts (9:16): already fast-paced 6-8s cuts; keep & mix 1 graphic card on payoff!
    pix = fetch_pixabay_broll(scenes, work_dir, used_media=used_media)
    if pix:
        raw_clips, credits, sh_media_ids = pix
        norm_clips = []
        for idx, (raw, scene, dur) in enumerate(zip(raw_clips, scenes, scene_durations)):
            clip_len = dur + (XFADE_DURATION if idx < len(scenes) - 1 else 0.0)
            norm = work_dir / f"norm_{idx:02d}.mp4"
            hl_raw = (scene.get("headline") or "").replace("'", "").replace(":", "")
            hl = _trim_words(hl_raw, 28)
            use_editorial_card = (idx == len(scenes) - 1) or (idx % 3 == 1)
            if use_editorial_card:
                card_png = work_dir / f"card_{idx:02d}.png"
                create_short_editorial_png(idx, len(scenes), pillar, scene.get("headline") or hl, scene.get("layout", ""), card_png, channel_name)
                frames = max(int(math.ceil(clip_len * VIDEO_FPS)), 30)
                vf_card = f"zoompan=z='min(zoom+0.0005,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:fps={VIDEO_FPS},setsar=1"
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-i", str(card_png), "-vf", vf_card,
                        "-t", f"{clip_len:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-r", str(VIDEO_FPS), "-vsync", "cfr", "-pix_fmt", "yuv420p",
                        "-video_track_timescale", "90000", str(norm),
                    ],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                )
            else:
                vf = (
                    f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:force_original_aspect_ratio=increase,"
                    f"crop={VIDEO_WIDTH}:{VIDEO_HEIGHT},setsar=1,fps={VIDEO_FPS},setpts=PTS-STARTPTS,"
                    f"eq=brightness=-0.08:contrast=1.10:saturation=0.82,"
                    f"drawbox=x=0:y=0:w=iw:h=240:color=black@0.58:t=fill,"
                    f"drawtext=text='{hl}':fontcolor=white:fontsize=46:x=(w-text_w)/2:y=120"
                )
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(raw),
                        "-t", f"{clip_len:.3f}", "-vf", vf, "-an",
                        "-c:v", "libx264", "-preset", "veryfast", "-r", str(VIDEO_FPS), "-vsync", "cfr", "-pix_fmt", "yuv420p",
                        "-video_track_timescale", "90000", str(norm),
                    ],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                )
            norm_clips.append(norm)
        return norm_clips, credits, scene_durations, sh_media_ids

    # Try Pixabay Photos + Wikimedia Commons with Ken Burns zoompan before pure cards
    photo_queries = [s.get("visual_query") or "stock market graph" for s in scenes[:4]]
    photo_pool, photo_credits, ph_media_ids = fetch_stock_photos_pool(photo_queries, work_dir, max_photos=len(scenes), used_media=used_media)
    if photo_pool:
        print(f"[4/6] Rendering {len(scenes)} 9:16 scenes mixing Pixabay/Wikimedia photos + editorial cards...")
        clips = []
        for idx, (scene, dur) in enumerate(zip(scenes, scene_durations)):
            clip_len = dur + (XFADE_DURATION if idx < len(scenes) - 1 else 0.0)
            clip_mp4 = work_dir / f"norm_{idx:02d}.mp4"
            headline = scene.get("headline") or " ".join(scene["narration_segment"].split()[:5])
            use_card = (idx == len(scenes) - 1) or (idx % 3 == 1)
            if use_card:
                card_png = work_dir / f"card_{idx:02d}.png"
                create_short_editorial_png(idx, len(scenes), pillar, headline, scene.get("layout", ""), card_png, channel_name)
                src_img = card_png
            else:
                src_img = photo_pool[idx % len(photo_pool)]
            frames = max(int(math.ceil(clip_len * VIDEO_FPS)), 30)
            vf = (
                f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:force_original_aspect_ratio=increase,"
                f"crop={VIDEO_WIDTH}:{VIDEO_HEIGHT},setsar=1,"
                f"zoompan=z='min(zoom+0.0006,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d={frames}:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:fps={VIDEO_FPS},setsar=1"
            )
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(src_img), "-vf", vf,
                    "-t", f"{clip_len:.3f}", "-c:v", "libx264", "-preset", "veryfast",
                    "-r", str(VIDEO_FPS), "-vsync", "cfr", "-pix_fmt", "yuv420p", "-video_track_timescale", "90000", str(clip_mp4),
                ],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            )
            clips.append(clip_mp4)
        return clips, photo_credits, scene_durations, ph_media_ids

    print(f"[4/6] Rendering {len(scenes)} 9:16 vertical editorial scenes...")
    clips = []
    for idx, (scene, dur) in enumerate(zip(scenes, scene_durations)):
        clip_len = dur + (XFADE_DURATION if idx < len(scenes) - 1 else 0.0)
        card_png = work_dir / f"card_{idx:02d}.png"
        headline = scene.get("headline") or " ".join(scene["narration_segment"].split()[:5])
        clip_mp4 = work_dir / f"norm_{idx:02d}.mp4"
        create_short_editorial_png(idx, len(scenes), pillar, headline, scene.get("layout", ""), card_png, channel_name)
        frames = max(int(math.ceil(clip_len * VIDEO_FPS)), 30)
        vf = f"zoompan=z='min(zoom+0.0005,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:fps={VIDEO_FPS},setsar=1"
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(card_png), "-vf", vf,
                "-t", f"{clip_len:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-r", str(VIDEO_FPS), "-vsync", "cfr", "-pix_fmt", "yuv420p", "-video_track_timescale", "90000", str(clip_mp4),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        clips.append(clip_mp4)
    return clips, [], scene_durations, []


def render_final_video(
    normalized_clips: List[Path],
    scene_durations: List[float],
    audio_path: Path,
    ass_path: Optional[Path],
    duration: float,
    work_dir: Path,
    output_mp4: Path,
) -> None:
    print(f"[5/6] Compositing final {VIDEO_WIDTH}x{VIDEO_HEIGHT} video with xfade + loudnorm (-14 LUFS)...")
    merged_video = work_dir / "merged.mp4"

    if len(normalized_clips) == 1:
        shutil.copy(normalized_clips[0], merged_video)
    elif len(normalized_clips) > 14:
        # High-beat Long-Form path: concat demuxer with strict CFR 30fps re-encode prevents fast/slow timebase drift!
        c_list = work_dir / "long_concat.txt"
        c_list.write_text("\n".join(f"file '{p.resolve()}'" for p in normalized_clips) + "\n", encoding="utf-8")
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(c_list),
                "-vf", f"fps={VIDEO_FPS},setpts=PTS-STARTPTS",
                "-r", str(VIDEO_FPS), "-vsync", "cfr",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                str(merged_video),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
    else:
        cmd_inputs = []
        for p in normalized_clips:
            cmd_inputs += ["-i", str(p)]
        filter_parts = []
        prev_label = "[0:v]"
        offset = 0.0
        for i in range(1, len(normalized_clips)):
            offset += max(0.5, scene_durations[i - 1])
            out_label = f"[v{i}]" if i < len(normalized_clips) - 1 else "[vout]"
            filter_parts.append(f"{prev_label}[{i}:v]xfade=transition=fade:duration={XFADE_DURATION:.2f}:offset={offset:.3f}{out_label}")
            prev_label = out_label
        subprocess.run(
            [
                "ffmpeg", "-y", *cmd_inputs, "-filter_complex", ";".join(filter_parts),
                "-map", "[vout]", "-r", str(VIDEO_FPS), "-vsync", "cfr", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(merged_video),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )

    mastered_audio = work_dir / "mastered.m4a"
    cut_times = []
    acc_t = 0.0
    for d in scene_durations[:-1]:
        acc_t += d
        cut_times.append(acc_t)
    sfx_wav = work_dir / "sfx.wav"
    generate_transition_sfx_wav(duration, cut_times[::2] if len(cut_times) > 12 else cut_times, sfx_wav)

    if ADD_BG_MUSIC:
        bg_wav = work_dir / "ambient.wav"
        generate_ambient_music_wav(duration, bg_wav)
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(audio_path), "-i", str(bg_wav), "-i", str(sfx_wav),
                "-filter_complex", "[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[v];[1:a]aresample=48000,volume=0.18[m];[2:a]aresample=48000,volume=0.35[s];[v][m][s]amix=inputs=3:duration=first:dropout_transition=2,aresample=48000[aout]",
                "-map", "[aout]", "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(mastered_audio),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
    else:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(audio_path), "-i", str(sfx_wav),
                "-filter_complex", "[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[v];[1:a]aresample=48000,volume=0.35[s];[v][s]amix=inputs=2:duration=first:dropout_transition=2,aresample=48000[aout]",
                "-map", "[aout]", "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(mastered_audio),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )

    if ass_path and not IS_LONG_FORM:
        ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(merged_video), "-i", str(mastered_audio),
                "-vf", f"ass='{ass_escaped}'", "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "copy", "-shortest", "-movflags", "+faststart", str(output_mp4),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
    else:
        # Long-form: clean video stream copy + mastered audio (captions via subtitles.srt!)
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(merged_video), "-i", str(mastered_audio),
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "copy",
                "-shortest", "-movflags", "+faststart", str(output_mp4),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
    print(f"      Rendered: {output_mp4} ({output_mp4.stat().st_size / (1024 * 1024):.2f} MB)")


def generate_ai_thumbnail(script: dict, research: dict, out_jpg: Path) -> Path:
    """
    Generate a high-contrast Capital Ledger thumbnail (1280x720 Long-Form or 1080x1920 Short):
      1. Try Gemini 2.5 Flash Image (`gemini-3-pro-image`) for a custom visual backdrop
      2. Fallback to Pixabay high-res photo if available
      3. Fallback to Capital Ledger obsidian-gold-emerald editorial graphic
      4. Overlay crisp bold 2-4 word hook text via Pillow so text is always razor-sharp.
    """
    tw, th = (1280, 720) if IS_LONG_FORM else (1080, 1920)
    thumb_info = script.get("thumbnail") or {}
    thumb_text = _trim_words((thumb_info.get("text") or script["title"]).upper(), 26)
    visual_subject = thumb_info.get("main_subject") or script.get("topic") or "finance wealth concept"
    bg_img = None

    # 1. Try Gemini 2.5 Flash Image
    if GEMINI_API_KEY:
        try:
            print("[5.5/6] Generating custom AI thumbnail backdrop via Gemini Image API...")
            img_prompt = (
                f"Dramatic, cinematic editorial photography/3D illustration representing {visual_subject}. "
                "Moody dark midnight obsidian and emerald green lighting with subtle warm champagne gold highlights. "
                "Clean uncluttered composition with dark negative space on the left for text. "
                "Strictly text-free, no letters, no numbers, no watermarks."
            )
            r = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-3-pro-image:generateContent",
                headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
                json={"contents": [{"parts": [{"text": img_prompt}]}]},
                timeout=45,
            )
            if r.status_code == 200:
                for pt in r.json().get("candidates", [{}])[0].get("content", {}).get("parts", []):
                    b64 = (pt.get("inlineData") or {}).get("data")
                    if b64:
                        from io import BytesIO
                        bg_img = Image.open(BytesIO(base64.b64decode(b64))).convert("RGB")
                        break
        except Exception as exc:
            print(f"      Gemini image fallback ({exc})")

    # 2. Fallback to Pixabay Photo API
    if bg_img is None and PIXABAY_API_KEY:
        try:
            q = (script["scenes"][0].get("visual_query") or "finance money") if script.get("scenes") else "finance"
            rp = requests.get(
                "https://pixabay.com/api/",
                params={"key": PIXABAY_API_KEY, "q": q, "image_type": "photo", "orientation": "horizontal" if IS_LONG_FORM else "vertical", "per_page": 10},
                timeout=20,
            )
            if rp.status_code == 200 and rp.json().get("hits"):
                hit = random.choice(rp.json()["hits"][:6])
                img_url = hit.get("largeImageURL") or hit.get("webformatURL")
                if img_url:
                    from io import BytesIO
                    ir = requests.get(img_url, timeout=20)
                    if ir.status_code == 200:
                        bg_img = Image.open(BytesIO(ir.content)).convert("RGB")
        except Exception:
            pass

    # 3. Resize/crop or build Capital Ledger obsidian-gold-emerald backdrop
    if bg_img is not None:
        src_ratio = bg_img.width / max(1, bg_img.height)
        tgt_ratio = tw / th
        if src_ratio > tgt_ratio:
            nh = th
            nw = int(nh * src_ratio)
        else:
            nw = tw
            nh = int(nw / src_ratio)
        bg_img = bg_img.resize((nw, nh), Image.Resampling.LANCZOS)
        left = (nw - tw) // 2
        top = (nh - th) // 2
        bg_img = bg_img.crop((left, top, left + tw, top + th))
    else:
        bg_img = Image.new("RGB", (tw, th), (10, 15, 26))
        d0 = ImageDraw.Draw(bg_img)
        for y in range(0, th, 4):
            t = y / th
            d0.rectangle([(0, y), (tw, y + 4)], fill=(int(10 + 10 * t), int(15 + 16 * t), int(26 + 24 * t)))

    # 4. Dark editorial vignette + crisp bold Capital Ledger text overlay
    ov = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    g = ImageDraw.Draw(ov)
    # Darken left/bottom for high-contrast text legibility
    g.rectangle([(0, 0), (tw, th)], fill=(8, 12, 22, 135))
    accent = (16, 185, 129)
    gold = (245, 185, 66)
    g.rectangle([(0, 0), (tw, 12)], fill=(*gold, 255))

    if IS_LONG_FORM:
        pill_f = _load_font(28, bold=True)
        pill_t = (script.get("pillar") or "CAPITAL LEDGER").upper()[:22]
        pb_t = g.textbbox((0, 0), pill_t, font=pill_f)
        pw_t = (pb_t[2] - pb_t[0]) + 56
        g.rounded_rectangle([(70, 80), (70 + pw_t, 132)], radius=26, fill=(*accent, 230))
        g.text((96, 91), pill_t, font=pill_f, fill=(10, 15, 26, 255))

        hf = _load_font(88, bold=True)
        lines = textwrap.wrap(thumb_text, width=14)[:3]
        y_pos = 185
        for ln in lines:
            # Drop shadow + crisp white/gold text
            g.text((74, y_pos + 4), ln, font=hf, fill=(0, 0, 0, 220))
            g.text((70, y_pos), ln, font=hf, fill=(255, 255, 255, 255))
            y_pos += 106
        g.rounded_rectangle([(70, y_pos + 18), (330, y_pos + 30)], radius=6, fill=(*gold, 255))
    else:
        hf = _load_font(92, bold=True)
        lines = textwrap.wrap(thumb_text, width=12)[:4]
        y_pos = 480
        for ln in lines:
            lb = g.textbbox((0, 0), ln, font=hf)
            x_pos = (tw - (lb[2] - lb[0])) // 2
            g.text((x_pos + 4, y_pos + 4), ln, font=hf, fill=(0, 0, 0, 220))
            g.text((x_pos, y_pos), ln, font=hf, fill=(255, 255, 255, 255))
            y_pos += 112

    final = Image.alpha_composite(bg_img.convert("RGBA"), ov).convert("RGB")
    final.save(out_jpg, "JPEG", quality=92)
    print(f"      Thumbnail saved: {out_jpg} ({tw}x{th})")
    return out_jpg


# ---------------------------------------------------------------------------
# Step 5: Mandatory youtube_upload_package.md & metadata.md
# ---------------------------------------------------------------------------
def _trim_words(text: str, max_chars: int) -> str:
    text = (text or "").strip()
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars].rsplit(" ", 1)[0].rstrip(",.;:- ")
    return cut or text[:max_chars]


def _slugify(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")[:60] or "finance-video"


def write_upload_package_and_metadata(
    script: dict, research: dict, credits: List[str], duration: float, scene_durations: List[float], output_mp4: Path
) -> Tuple[Path, Path]:
    full_narration = " ".join(s["narration_segment"].strip() for s in script["scenes"])

    norm_hashtags = []
    for h in script.get("hashtags", ["#PersonalFinance", "#FinancialLiteracy"]):
        tag = h.strip() if h.strip().startswith("#") else f"#{h.strip()}"
        if IS_LONG_FORM and tag.lower() == "#shorts":
            continue
        if tag not in norm_hashtags:
            norm_hashtags.append(tag)
    if not IS_LONG_FORM and "#Shorts" not in norm_hashtags:
        norm_hashtags.append("#Shorts")
    hashtags_str = " ".join(norm_hashtags[:5])

    tags_csv = ", ".join([t.strip() for t in script.get("tags", ["personal finance", "financial literacy", "wealth building"]) if t.strip()][:12])

    # Build YouTube Chapter Timestamps for Long-Form videos
    chapters_block = ""
    if IS_LONG_FORM:
        t_cursor = 0.0
        ch_lines = ["\n**Chapters:**"]
        for i, (s, d) in enumerate(zip(script["scenes"], scene_durations)):
            ch_name = s.get("chapter_title") or s.get("headline") or f"Part {i + 1}"
            ch_lines.append(f"{_yt_timestamp(t_cursor)} {ch_name}")
            t_cursor += d
        chapters_block = "\n".join(ch_lines) + "\n"

    thumb = script.get("thumbnail") or {}
    book_attr = f"Inspired by *{research['book_title']}* by {research['book_author']}." if research.get("book_title") else "Not applicable."
    source_url = research.get("source_url") or "Unverified / Not applicable (book or custom topic)"
    pub_date = research.get("published_date") or "Unverified / Not provided by source"

    upload_pkg_path = OUTPUT_DIR / "youtube_upload_package.md"
    upload_pkg_text = f"""# YouTube Upload Package ({'Long-Form 16:9' if IS_LONG_FORM else 'Short 9:16'})

## A. VIDEO TITLE
{script["title"]}

## B. VIDEO DESCRIPTION
{script["description"]}
{chapters_block}
**Source Attribution:** {research["source_label"]}
**Book Reference:** {book_attr}

*Disclaimer: This video is for educational and informational purposes only and is not personalized financial, investment, or tax advice.*

{hashtags_str}

## C. YOUTUBE TAGS
{tags_csv}

## D. HASHTAGS
{hashtags_str}

## E. VIDEO CATEGORY
{script.get("youtube_category", "Education")}

## F. PINNED COMMENT
{script.get("pinned_comment", f"What is your biggest takeaway from '{script['title']}'?")}

## G. THUMBNAIL INFORMATION
- **Suggested Thumbnail Text:** {thumb.get("text", script["title"][:24].upper())}
- **Visual Concept:** {thumb.get("visual_concept", "High-contrast dark editorial finance graphic")}
- **Main Subject:** {thumb.get("main_subject", "Bold headline + clean financial chart motif")}
- **Recommended Composition:** {thumb.get("composition", "Rule-of-thirds layout with strong mobile legibility")}

## H. SOURCE INFORMATION
- **Original Article URL / Book Reference:** {source_url}
- **Source Attribution:** {research["source_label"]}
- **Publication Date:** {pub_date}
- **Verification Notes:** {research["fact_note"]}

## I. UPLOAD CHECKLIST
- **Video Filename:** `{output_mp4.name}`{' (+ `subtitles.srt` for YouTube CC)' if IS_LONG_FORM else ''}
- **Video Duration:** {duration:.1f} seconds ({duration/60:.1f} min)
- **Video Resolution:** {VIDEO_WIDTH} x {VIDEO_HEIGHT} ({'16:9 widescreen' if IS_LONG_FORM else '9:16 vertical'}, H.264 / AAC)
- **Recommended Audience Setting:** No, it's not made for kids
- **Suggested Publishing Time:** 7:00 PM or 10:00 PM Bangladesh Time (US morning / afternoon)
- **Visibility Recommendation:** Upload as **Private** first, review thoroughly, then **Schedule**
- **Synthetic-Content Disclosure Reminder:** Review YouTube Studio's altered/synthetic media rules before publishing.
"""
    upload_pkg_path.write_text(upload_pkg_text, encoding="utf-8")

    credits_md = "\n".join(credits) if credits else "- Original generated editorial graphics + procedural ambient underscore (100% copyright-free)"
    metadata_path = OUTPUT_DIR / "metadata.md"
    metadata_path.write_text(
        f"# {script['title']}\n\n- **Format:** {VIDEO_FORMAT}\n- **Duration:** {duration:.1f}s\n- **Voice:** {VOICE}\n- **Source:** {research['source_label']}\n\n## Full Narration\n{full_narration}\n\n## Attribution\n{credits_md}\n",
        encoding="utf-8",
    )

    gh_out = os.getenv("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"video_title={script['title']}\n")
            f.write(f"artifact_slug={_slugify(script['title'])}\n")

    gh_sum = os.getenv("GITHUB_STEP_SUMMARY")
    if gh_sum:
        with open(gh_sum, "a", encoding="utf-8") as f:
            f.write(f"## 🎬 {script['title']} ({VIDEO_FORMAT})\n\n")
            f.write(f"- **Duration:** {duration:.1f}s ({duration/60:.1f} min) | **Resolution:** {VIDEO_WIDTH}×{VIDEO_HEIGHT}\n")
            f.write(f"- **Source:** {research['source_label']}\n")

    return upload_pkg_path, metadata_path


# ---------------------------------------------------------------------------
# Step 6: Strict QA Validator
# ---------------------------------------------------------------------------
def run_qa_checks(
    output_mp4: Path, ass_path: Optional[Path], srt_path: Optional[Path],
    upload_pkg_path: Path, metadata_path: Path, history_out_path: Path, research: dict, script: dict
) -> Dict[str, str]:
    print("[6/6] Running automated Quality Assurance (QA) checks...")
    errors = []
    if not research.get("source_label"):
        errors.append("Missing source attribution.")
    if not script.get("scenes") or len(script["scenes"]) < 4:
        errors.append("Insufficient scenes/chapters.")
    if IS_LONG_FORM:
        if not srt_path or not srt_path.exists() or "-->" not in srt_path.read_text(encoding="utf-8"):
            errors.append("Long-form subtitles.srt missing or empty.")
    else:
        if not ass_path or not ass_path.exists() or "Dialogue:" not in ass_path.read_text(encoding="utf-8"):
            errors.append("Shorts captions.ass missing or empty.")

    if not output_mp4.exists() or output_mp4.stat().st_size < 10_000:
        errors.append("Output MP4 missing or corrupted.")
    else:
        probe = json.loads(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(output_mp4)], text=True
        ))
        vs = [s for s in probe.get("streams", []) if s.get("codec_type") == "video"]
        as_ = [s for s in probe.get("streams", []) if s.get("codec_type") == "audio"]
        if not vs or (vs[0].get("width"), vs[0].get("height")) != (VIDEO_WIDTH, VIDEO_HEIGHT):
            errors.append(f"Invalid video dimensions (expected {VIDEO_WIDTH}x{VIDEO_HEIGHT}).")
        if not as_:
            errors.append("Missing audio stream.")

    pkg_text = upload_pkg_path.read_text(encoding="utf-8") if upload_pkg_path.exists() else ""
    for h in ("## A. VIDEO TITLE", "## B. VIDEO DESCRIPTION", "## C. YOUTUBE TAGS", "## D. HASHTAGS", "## E. VIDEO CATEGORY", "## F. PINNED COMMENT", "## G. THUMBNAIL INFORMATION", "## H. SOURCE INFORMATION", "## I. UPLOAD CHECKLIST"):
        if h not in pkg_text:
            errors.append(f"youtube_upload_package.md missing {h}")

    if not metadata_path.exists() or not history_out_path.exists():
        errors.append("Missing metadata.md or output/history.json.")

    if errors:
        raise RuntimeError("QA VALIDATION FAILED:\n- " + "\n- ".join(errors))
    print(f"      [PASS] All QA checks passed ({VIDEO_WIDTH}x{VIDEO_HEIGHT} H.264+AAC, upload package A-I, history).")
    return {"status": "PASS", "resolution": f"{VIDEO_WIDTH}x{VIDEO_HEIGHT}"}


def main() -> int:
    stages: Dict[str, Any] = {}
    if HAS_EXCELLENCE_MODULES:
        env_chk = check_required_env([], ["GEMINI_API_KEY", "PIXABAY_API_KEY", "GITHUB_TOKEN"])
        log_event("INIT", "INFO", "Environment check complete", missing_optional=env_chk["missing_optional"])

    history = load_history()

    # Stage 1: TOPIC DISCOVERY
    research = research_fresh_material(history)
    stages["TOPIC_DISCOVERY"] = {"status": "PASS", "key": research.get("key"), "pillar": research.get("pillar")}

    # Stage 2: SCRIPT GENERATION
    script = generate_script(research, history=history)
    stages["SCRIPT_GENERATION"] = {"status": "PASS", "title": script.get("title"), "scenes": len(script.get("scenes", []))}

    # Stage 3: FINANCIAL VERIFICATION
    fact_ok = True
    if HAS_EXCELLENCE_MODULES:
        fc_report = verify_script_claims(script, research, OUTPUT_DIR, allow_live_api=True)
        fact_ok = bool(fc_report.get("passed", True))
        if not fact_ok:
            log_event("FACT_CHECK", "WARN", "Critical claim failed verification; regenerating script once...")
            script = generate_script(research, history=history)
            fc_report = verify_script_claims(script, research, OUTPUT_DIR, allow_live_api=True)
            fact_ok = bool(fc_report.get("passed", False))
        stages["FINANCIAL_VERIFICATION"] = {
            "status": "PASS" if fact_ok else "FAIL",
            "counts": fc_report.get("counts", {}),
            "critical_issues": fc_report.get("critical_issues", []),
        }
    else:
        stages["FINANCIAL_VERIFICATION"] = {"status": "SKIP"}

    # Stage 4: DUAL-AI AUDIT & ORIGINALITY CHECK
    used_fallback = bool(script.get("_is_fallback", False))
    ai_model_used = str(script.get("_ai_model") or ("FALLBACK" if used_fallback else "github-models"))
    model_fallback_used = bool((not used_fallback) and ai_model_used != "gemini-3.8-flash")
    initial_title = script.get("title", "")
    script = second_mind_script_audit(script, research)
    if HAS_EXCELLENCE_MODULES and script.get("title", "") != initial_title:
        fc_after = verify_script_claims(script, research, OUTPUT_DIR, allow_live_api=False)
        fact_ok = bool(fact_ok and fc_after.get("passed", True))
        stages["FINANCIAL_VERIFICATION"]["title_rechecked"] = True
        if not fc_after.get("passed", True):
            stages["FINANCIAL_VERIFICATION"]["status"] = "FAIL"
            stages["FINANCIAL_VERIFICATION"]["critical_issues"] = fc_after.get("critical_issues", [])
    orig_res = check_script_originality(script, history) if HAS_EXCELLENCE_MODULES else {"passed": True}
    orig_ok = bool(orig_res.get("passed", True))
    stages["DUAL_AI_AUDIT"] = {
        "status": "PASS" if (orig_ok and not used_fallback) else "FAIL",
        "ai_model_used": ai_model_used,
        "model_fallback_used": model_fallback_used,
        "template_fallback_used": used_fallback,
        "originality_passed": orig_ok,
        "originality_details": orig_res,
    }

    full_narration = " ".join(s["narration_segment"].strip() for s in script["scenes"])
    qa_approved = False
    thumb_ok = False
    vision_ok = True

    with tempfile.TemporaryDirectory(prefix="finance_engine25_") as tmp:
        work_dir = Path(tmp)
        audio_path, ass_path, srt_path, duration, scene_durations = generate_voiceover(script["scenes"], work_dir)

        # Stage 5: VISUAL VALIDATION
        used_media = get_recent_used_media(history)
        norm_clips, credits, beat_durs, run_media_ids = build_visual_clips(script, scene_durations, work_dir, CHANNEL_NAME, used_media=used_media)
        stages["VISUAL_VALIDATION"] = {"status": "PASS" if norm_clips else "FAIL", "clips": len(norm_clips), "unique_credits": len(set(credits))}

        # Stage 6: VIDEO RENDERING
        output_mp4 = OUTPUT_DIR / ("finance_video.mp4" if IS_LONG_FORM else "finance_short.mp4")
        render_final_video(norm_clips, beat_durs, audio_path, ass_path, duration, work_dir, output_mp4)
        actual_mp4_dur = get_media_duration(output_mp4) if output_mp4.exists() else duration
        if IS_LONG_FORM and srt_path and srt_path.exists():
            clamp_and_sanitize_srt(srt_path, actual_mp4_dur)
        stages["VIDEO_RENDERING"] = {"status": "PASS" if output_mp4.exists() else "FAIL", "duration_sec": round(actual_mp4_dur, 2)}

        # Stage 8 (generate thumbnail before QA checks)
        thumb_path = OUTPUT_DIR / "thumbnail.jpg"
        generate_ai_thumbnail(script, research, thumb_path)
        upload_pkg, meta_path = write_upload_package_and_metadata(script, research, credits, duration, scene_durations, output_mp4)
        save_history_entry(history, research, script, actual_mp4_dur, full_narration, media_ids=run_media_ids)
        pkg_txt = upload_pkg.read_text(encoding="utf-8")
        meta_txt = meta_path.read_text(encoding="utf-8")
        pkg_ok_title = script["title"] in pkg_txt
        meta_ok_title = script["title"] in meta_txt
        lineage = script.get("_title_lineage") or {
            "initial_generated_title": initial_title,
            "critic_proposed_title": script["title"],
            "title_changed": script["title"] != initial_title,
            "title_change_reason": "No change requested" if script["title"] == initial_title else "",
            "title_change_approved": script["title"] == initial_title,
            "final_approved_title": script["title"],
        }
        lineage_ok = bool(
            pkg_ok_title and meta_ok_title
            and lineage.get("final_approved_title") == script["title"]
            and (not lineage.get("title_changed") or bool(lineage.get("title_change_reason") and lineage.get("title_change_approved")))
        )
        stages["TITLE_CONSISTENCY"] = {
            "status": "PASS" if lineage_ok else "FAIL",
            **lineage,
            "metadata_title": script["title"] if meta_ok_title else "MISMATCH",
            "upload_package_title": script["title"] if pkg_ok_title else "MISMATCH",
        }
        narration_wc = len(full_narration.split())
        stages["VIDEO_RENDERING"]["narration_word_count"] = narration_wc
        stages["VIDEO_RENDERING"]["estimated_speech_sec"] = round(narration_wc / 2.6, 2)
        stages["VIDEO_RENDERING"]["audio_duration_sec"] = round(duration, 2)
        stages["VIDEO_RENDERING"]["rendered_video_duration_sec"] = round(actual_mp4_dur, 2)

        # Stage 7 & 8: VIDEO QUALITY INSPECTION + THUMBNAIL VALIDATION
        run_qa_checks(output_mp4, ass_path, srt_path, upload_pkg, meta_path, OUTPUT_DIR / "history.json", research, script)
        vision_ok = second_mind_visual_audit(output_mp4, script, work_dir, actual_mp4_dur, total_clips=len(norm_clips))

        if HAS_EXCELLENCE_MODULES:
            q_rep = inspect_video_package(
                output_mp4=output_mp4,
                thumb_path=thumb_path,
                ass_path=ass_path,
                srt_path=srt_path,
                expected_width=VIDEO_WIDTH,
                expected_height=VIDEO_HEIGHT,
                is_long_form=IS_LONG_FORM,
                credits=credits,
                output_dir=OUTPUT_DIR,
            )
            qa_approved = bool(q_rep.get("approved", False))
            thumb_ok = bool(q_rep.get("thumbnail", {}).get("passed", False))
            stages["VIDEO_QUALITY_INSPECTION"] = {
                "status": "PASS" if (qa_approved and vision_ok) else "FAIL",
                "critical_failures": q_rep.get("critical_failures", []),
                "warnings": q_rep.get("warnings", []),
                "vision_ok": vision_ok,
            }
            stages["THUMBNAIL_VALIDATION"] = {"status": "PASS" if thumb_ok else "FAIL", "details": q_rep.get("thumbnail", {})}
        else:
            qa_approved = True
            thumb_ok = thumb_path.exists()
            stages["VIDEO_QUALITY_INSPECTION"] = {"status": "PASS" if vision_ok else "FAIL"}
            stages["THUMBNAIL_VALIDATION"] = {"status": "PASS" if thumb_ok else "FAIL"}

    # Stage 9: SEPARATE PRODUCTION APPROVAL & FACTUAL APPROVAL -> FINAL PUBLICATION APPROVAL
    title_ok = stages.get("TITLE_CONSISTENCY", {}).get("status") == "PASS"
    production_approval = bool((not used_fallback) and orig_ok and title_ok and qa_approved and thumb_ok and vision_ok)
    factual_approval = bool(fact_ok)
    final_approval = bool(production_approval and factual_approval)
    stages["FINAL_PUBLICATION_APPROVAL"] = {
        "status": "PASS" if final_approval else "BLOCKED",
        "production_approval": production_approval,
        "factual_approval": factual_approval,
        "approved": final_approval,
    }
    qa_block_file = OUTPUT_DIR / ".qa_blocked"
    if not final_approval and not qa_block_file.exists():
        reason_parts = []
        if not production_approval:
            reason_parts.append("production_approval=False")
        if not factual_approval:
            reason_parts.append("factual_approval=False")
        qa_block_file.write_text(f"Blocked by Final Publication Gate ({', '.join(reason_parts)}).", encoding="utf-8")

    gate_payload = {
        "evaluated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "title": script["title"],
        "video_format": VIDEO_FORMAT,
        "production_approval": production_approval,
        "factual_approval": factual_approval,
        "final_approval": final_approval,
        "trace": RUN_TRACE,
        "stages": stages,
    }
    diag_lines = [
        f"## 🩺 FBE Brief Black-Box Diagnostics — {script['title']}",
        f"- **Final Publication Gate:** `{'APPROVED' if final_approval else 'BLOCKED'}` (Production: `{production_approval}` | Factual: `{factual_approval}`)",
        f"- **Script AI Winner:** `{ai_model_used}` (Model fallback: `{model_fallback_used}` | Template fallback: `{used_fallback}`)",
        f"- **AI Attempts Log:** `{json.dumps(RUN_TRACE.get('script_attempts', []))}`",
        f"- **2nd Mind (Script Critic):** `{RUN_TRACE['second_mind_script'].get('status')}` | Changes: `{RUN_TRACE['second_mind_script'].get('changes')}`",
        f"- **2nd Mind (Vision QA):** `{RUN_TRACE['second_mind_vision'].get('status')}` (Frames: {RUN_TRACE['second_mind_vision'].get('frames_sent')}) — {RUN_TRACE['second_mind_vision'].get('reason')}",
        "",
        "| Stage | Status | Details |",
        "| :--- | :--- | :--- |",
    ]
    for st_name, st_val in stages.items():
        st_status = st_val.get("status", "UNKNOWN") if isinstance(st_val, dict) else str(st_val)
        st_brief = json.dumps({k: v for k, v in st_val.items() if k != "status"}, default=str)[:140] if isinstance(st_val, dict) else ""
        diag_lines.append(f"| `{st_name}` | **{st_status}** | `{st_brief}` |")
    diag_md = "\n".join(diag_lines) + "\n"
    (OUTPUT_DIR / "run_diagnostics.md").write_text(diag_md, encoding="utf-8")
    gh_sum_diag = os.getenv("GITHUB_STEP_SUMMARY")
    if gh_sum_diag:
        with open(gh_sum_diag, "a", encoding="utf-8") as f:
            f.write("\n" + diag_md)
    if HAS_EXCELLENCE_MODULES:
        atomic_write_json(OUTPUT_DIR / "publication_gate.json", gate_payload, keep_backup=False)
        update_system_health_report(
            OUTPUT_DIR,
            stage_results=stages,
            video_format=VIDEO_FORMAT,
            title=script["title"],
            qa_approved=final_approval,
        )
    else:
        (OUTPUT_DIR / "publication_gate.json").write_text(json.dumps(gate_payload, indent=2), encoding="utf-8")

    print(f"\nSUCCESS! Generated {VIDEO_FORMAT}: {script['title']} | Publication Gate: {'APPROVED' if final_approval else 'BLOCKED'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as _fatal_exc:
        import traceback
        tb = traceback.format_exc()
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "run_diagnostics.md").write_text(
            f"## ❌ Fatal Crash Before Publication Gate\n\n```text\n{tb[-2500:]}\n```\n",
            encoding="utf-8",
        )
        raise
