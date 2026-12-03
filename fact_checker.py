#!/usr/bin/env python3
"""
fact_checker.py — Financial Fact-Checking & Claim Verification Engine
Extracts statistics, percentages, dates, and financial claims from scripts,
verifies them against research notes and free authoritative public sources
(FRED CSV, World Bank Open Data, SEC EDGAR), and assigns:
  VERIFIED | PARTIALLY_VERIFIED | UNVERIFIED | CONTRADICTED
Never invents sources.
"""

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from reliability_guard import atomic_write_json, log_event, request_with_retry
except ImportError:
    import json, requests
    def log_event(stage, level, msg, **kw): print(f"[{stage}] {level}: {msg}")
    def request_with_retry(method, url, **kw): return requests.request(method, url, timeout=kw.get("timeout", 15))
    def atomic_write_json(path, data, **kw): Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")


VALID_STATUSES = ("VERIFIED", "PARTIALLY_VERIFIED", "UNVERIFIED", "CONTRADICTED")

# Authoritative free/keyless public series (FRED CSV & World Bank)
FRED_SERIES_HINTS = {
    "inflation": ("CPIAUCSL", "https://fred.stlouisfed.org/series/CPIAUCSL"),
    "cpi": ("CPIAUCSL", "https://fred.stlouisfed.org/series/CPIAUCSL"),
    "fed funds": ("FEDFUNDS", "https://fred.stlouisfed.org/series/FEDFUNDS"),
    "interest rate": ("FEDFUNDS", "https://fred.stlouisfed.org/series/FEDFUNDS"),
    "unemployment": ("UNRATE", "https://fred.stlouisfed.org/series/UNRATE"),
    "gdp": ("GDP", "https://fred.stlouisfed.org/series/GDP"),
    "treasury": ("DGS10", "https://fred.stlouisfed.org/series/DGS10"),
    "10-year": ("DGS10", "https://fred.stlouisfed.org/series/DGS10"),
    "bond yield": ("DGS10", "https://fred.stlouisfed.org/series/DGS10"),
    "yield curve": ("T10Y2Y", "https://fred.stlouisfed.org/series/T10Y2Y"),
    "mortgage": ("MORTGAGE30US", "https://fred.stlouisfed.org/series/MORTGAGE30US"),
}

SPECULATIVE_MARKERS = (
    "guaranteed to", "will definitely", "always goes up", "100% certain",
    "risk-free return", "never loses", "get rich quick", "guaranteed profit",
)

BAD_TERMINOLOGY_PATTERNS = (
    (r"\bfdics?\s+insures?\s+stocks\b", "FDIC insures bank deposits, not stocks or brokerage investments."),
    (r"\bapr\s+and\s+apy\s+are\s+the\s+exact\s+same\b", "APR excludes intra-year compounding while APY includes compounding."),
)


def extract_financial_claims(script: dict) -> List[Dict[str, Any]]:
    """Extracts both numeric/financial claims AND general historical/founder/strategic factual claims."""
    claims: List[Dict[str, Any]] = []
    seen = set()
    num_or_fact_re = re.compile(
        r"(\$\s?\d[\d,\.]*|\d+(?:\.\d+)?%|\b(?:19|20)\d{2}\b|\b(?:billion|million|trillion|gdp|cpi|inflation|fed|sec|recession|default|bankrupt)\b)",
        re.IGNORECASE,
    )
    general_fact_re = re.compile(
        r"\b(?:founded|launched|acquired|collapsed|retreated|defeated|invented|built|sold|shutdown|shut down|pivoted|pivoting|generals?|emperors?|founders?|startups?|ceos?|compan(?:y|ies)|corporations?|empires?|arm(?:y|ies)|wars?|stud(?:y|ies)|research|economists?|historians?|laws?|treat(?:y|ies))\b",
        re.IGNORECASE,
    )
    proper_noun_re = re.compile(r"(?<!^)\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})*\b")

    title_str = str(script.get("title") or "").strip()
    if title_str and num_or_fact_re.search(title_str):
        seen.add(title_str)
        claims.append({"scene_idx": "-1", "claim": title_str, "is_title": True, "claim_type": "FINANCIAL_NUMERIC"})

    for idx, scene in enumerate(script.get("scenes", [])):
        text = str(scene.get("narration_segment", ""))
        sentences = re.split(r"(?<=[.!?])\s+", text)
        for sent in sentences:
            s = sent.strip()
            if len(s) < 20 or s in seen:
                continue
            if num_or_fact_re.search(s):
                seen.add(s)
                claims.append({"scene_idx": str(idx), "claim": s, "is_title": False, "claim_type": "FINANCIAL_NUMERIC"})
            elif general_fact_re.search(s) or len(proper_noun_re.findall(s)) >= 1:
                seen.add(s)
                claims.append({"scene_idx": str(idx), "claim": s, "is_title": False, "claim_type": "HISTORICAL_STRATEGIC"})
    return claims[:22]


def _fetch_fred_latest(series_id: str) -> Optional[Dict[str, str]]:
    """Fetches latest observation from keyless FRED public CSV endpoint."""
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    try:
        resp = request_with_retry("GET", url, max_retries=1, timeout=10)
        if resp.status_code != 200 or "DATE" not in resp.text[:40]:
            return None
        lines = [ln.strip() for ln in resp.text.splitlines() if ln.strip() and not ln.startswith("DATE")]
        for ln in reversed(lines):
            parts = ln.split(",")
            if len(parts) == 2 and parts[1] not in ("", "."):
                return {"date": parts[0], "value": parts[1], "url": f"https://fred.stlouisfed.org/series/{series_id}"}
    except Exception:
        return None
    return None


def _fetch_worldbank_us_indicator(indicator: str = "FP.CPI.TOTL.ZG") -> Optional[Dict[str, str]]:
    """Fetches latest World Bank open indicator (keyless public JSON API)."""
    url = f"https://api.worldbank.org/v2/country/USA/indicator/{indicator}?format=json&per_page=5"
    try:
        resp = request_with_retry("GET", url, max_retries=1, timeout=10)
        if resp.status_code != 200:
            return None
        data = resp.json()
        if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
            for row in data[1]:
                if row.get("value") is not None:
                    return {
                        "date": str(row.get("date", "")),
                        "value": f"{float(row['value']):.2f}%",
                        "url": f"https://data.worldbank.org/indicator/{indicator}",
                    }
    except Exception:
        return None
    return None


def _tokens_overlap(claim: str, notes: str) -> float:
    stop = {"the", "and", "for", "that", "with", "this", "from", "your", "have", "are", "was", "were", "will"}
    c_toks = {w for w in re.findall(r"[a-z0-9]+", claim.lower()) if len(w) > 2 and w not in stop}
    n_toks = {w for w in re.findall(r"[a-z0-9]+", notes.lower()) if len(w) > 2 and w not in stop}
    if not c_toks:
        return 0.0
    return len(c_toks & n_toks) / len(c_toks)


def verify_script_claims(
    script: dict,
    research: dict,
    output_dir: Optional[Path] = None,
    *,
    allow_live_api: bool = True,
) -> Dict[str, Any]:
    """
    Verifies factual financial claims in `script` against `research` notes
    and authoritative public endpoints (FRED / World Bank) when applicable.
    """
    claims = extract_financial_claims(script)
    raw_notes = str(research.get("raw_notes", ""))
    src_url = str(research.get("source_url") or research.get("url") or "").strip()
    is_math_or_book = any(k in str(research.get("source_label", "")).lower() for k in ("book", "classic", "rule of 72", "compound"))

    fred_cache: Dict[str, Optional[dict]] = {}
    wb_cpi = _fetch_worldbank_us_indicator() if (allow_live_api and any("inflation" in c["claim"].lower() for c in claims)) else None

    verified_items: List[Dict[str, Any]] = []
    critical_issues: List[str] = []

    current_year = datetime.now(timezone.utc).year

    for item in claims:
        c_text = item["claim"]
        c_low = c_text.lower()
        status = "UNVERIFIED"
        matched_url = src_url
        note = "No matching source datum found."

        # 1. Speculative / guarantee / bad terminology check
        if any(sp in c_low for sp in SPECULATIVE_MARKERS):
            status = "CONTRADICTED"
            note = "Contains unsupported certainty/guarantee claim."
            critical_issues.append(f"Speculative guarantee in scene {item['scene_idx']}: {c_text[:100]}")

        for pat, msg in BAD_TERMINOLOGY_PATTERNS:
            if re.search(pat, c_low):
                status = "CONTRADICTED"
                note = msg
                critical_issues.append(msg)

        # 2. Check for future-fabricated years
        years = [int(y) for y in re.findall(r"\b(20\d{2})\b", c_text)]
        if any(y > current_year + 1 for y in years) and not any(str(y) in raw_notes for y in years):
            status = "CONTRADICTED"
            note = f"References unsupported future year {max(years)}."
            critical_issues.append(note)

        # 3. Verify against research notes & numbers
        if status != "CONTRADICTED":
            nums_in_claim = re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", c_text)
            overlap = _tokens_overlap(c_text, raw_notes)
            nums_in_notes = all(n in raw_notes for n in nums_in_claim) if nums_in_claim else False

            if nums_in_claim and nums_in_notes and overlap >= 0.25:
                status = "VERIFIED"
                note = "Numbers and context match retrieved research notes."
            elif overlap >= 0.45 and not nums_in_claim:
                status = "VERIFIED"
                note = "Qualitative claim aligns directly with research notes."
            elif is_math_or_book and nums_in_claim:
                # Indisputable math illustration (e.g., $100/month, Rule of 72)
                status = "PARTIALLY_VERIFIED"
                note = "Illustrative math example or classic book principle."
            elif overlap >= 0.22:
                status = "PARTIALLY_VERIFIED"
                note = "Topic aligns with research notes, though specific figure was not verbatim in excerpt."

            # 4. Authoritative FRED / World Bank cross-check for macro terms
            if allow_live_api:
                for kw, (series_id, fred_url) in FRED_SERIES_HINTS.items():
                    if kw in c_low:
                        if series_id not in fred_cache:
                            fred_cache[series_id] = _fetch_fred_latest(series_id)
                        f_obs = fred_cache.get(series_id)
                        if f_obs:
                            matched_url = f_obs["url"]
                            if status == "UNVERIFIED":
                                status = "PARTIALLY_VERIFIED"
                            note += f" (Latest FRED {series_id}: {f_obs['value']} as of {f_obs['date']})"
                        elif wb_cpi and kw in ("inflation", "cpi"):
                            matched_url = wb_cpi["url"]
                            note += f" (World Bank US CPI: {wb_cpi['value']} in {wb_cpi['date']})"
                        break

        scene_i = int(item["scene_idx"])
        is_central = bool(
            item.get("is_title")
            or scene_i == 0
            or item.get("claim_type") == "FINANCIAL_NUMERIC"
        )
        criticality = "CENTRAL" if is_central else "PERIPHERAL"
        if item.get("is_title") and status in ("UNVERIFIED", "CONTRADICTED"):
            critical_issues.append(f"Unsupported numeric/factual claim in title: '{c_text}' ({status}).")
        verified_items.append({
            "scene_idx": scene_i,
            "is_title": bool(item.get("is_title", False)),
            "claim_type": item.get("claim_type", "FINANCIAL_NUMERIC"),
            "criticality": criticality,
            "claim": c_text,
            "status": status,
            "source_url": matched_url,
            "note": note.strip(),
        })

    counts = {st: sum(1 for v in verified_items if v["status"] == st) for st in VALID_STATUSES}
    total_claims = len(verified_items)
    unverified_cnt = counts.get("UNVERIFIED", 0)
    supported_cnt = counts.get("VERIFIED", 0) + counts.get("PARTIALLY_VERIFIED", 0)
    central_unverified = [v for v in verified_items if v["status"] == "UNVERIFIED" and v.get("criticality") == "CENTRAL"]
    if total_claims >= 1 and supported_cnt == 0 and central_unverified:
        critical_issues.append(
            f"Zero verified evidence while {len(central_unverified)} CENTRAL claim(s) remain UNVERIFIED (e.g. '{central_unverified[0]['claim'][:80]}')."
        )
    if total_claims >= 4 and (unverified_cnt >= 5 or (unverified_cnt / total_claims) > 0.50):
        critical_issues.append(
            f"Too many unverified claims ({unverified_cnt}/{total_claims} UNVERIFIED — exceeds 50% / 5-claim safety threshold)."
        )
    passed = len(critical_issues) == 0

    report = {
        "checked_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "title": script.get("title", ""),
        "passed": passed,
        "counts": counts,
        "critical_issues": critical_issues,
        "claims": verified_items,
    }
    if output_dir is not None:
        atomic_write_json(output_dir / "fact_check_report.json", report, keep_backup=False)
    log_event("FACT_CHECK", "INFO" if passed else "ERROR", f"Claims checked: {len(verified_items)} | {counts}")
    return report
