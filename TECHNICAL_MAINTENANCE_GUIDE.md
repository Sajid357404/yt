# FBE Brief (`@FBEBriefHQ`) — Technical Maintenance Guide

**Repository:** `https://github.com/Sajid357404/yt`  
**Live Studio:** `https://sajid357404.github.io/yt/`  
**Cloudflare Worker:** `https://finance-shorts-studio-api.sajidpro2010.workers.dev`

---

## 1. Architecture Overview (11-Stage Publication Gate)

Every automated or manual run executes through a strict 11-stage pipeline:

1. **TOPIC DISCOVERY** (`generate_short.py`) — Selects fresh material from 10 live RSS feeds, 20,000+ Wikipedia topics (ranked by `_ai_pick_most_interesting`), 60 Classic Finance Book lessons, 12 Long-Form deep dives, or `[STUDY_BOOK]` input, while deduplicating against `history.json` (11,000-entry / 5+ year capacity).
2. **SCRIPT GENERATION** (`generate_short.py` + `storytelling_engine.py`) — Rotates narrative archetypes (`Micro-History Mystery`, `Contrarian Math Breakdown`, `Follow-the-Money Chain`, `Case-Study Autopsy`, `Everyday Paradox`) and applies `content_intelligence.py` guidance when >= 10 tracked videos exist.
3. **FINANCIAL VERIFICATION** (`fact_checker.py`) — Extracts numeric, date, and indicator claims, cross-checks against retrieved notes and free keyless public APIs (FRED CSV & World Bank Open Data), and assigns `VERIFIED`, `PARTIALLY_VERIFIED`, `UNVERIFIED`, or `CONTRADICTED` (`output/fact_check_report.json`). Regenerates once or blocks on critical contradictions.
4. **DUAL-AI AUDIT** (`generate_short.py` + `storytelling_engine.py`) — GitHub Models (`openai/gpt-4o-mini` via built-in `GITHUB_TOKEN`, Gemini Flash-Lite fallback) audits the title, clichés, and Pixabay `visual_query`s before rendering.
5. **VISUAL VALIDATION** (`generate_short.py`) — Filters Pixabay hits via `_BANNED_PIXABAY_TAGS`, shuffles only top-5 relevant clips, renders dynamic story-grounded `chart_data` cards (`bars`, `compare`, `stat`), and preserves Pixabay creator credits.
6. **VIDEO RENDERING** (`generate_short.py`) — Synthesizes chunked `edge-tts` audio, builds neon-highlighted Shorts `.ass` captions (`MarginV=600`, `MarginR=140`) or Long-Form `.srt`, mixes `-14 LUFS` audio with transition SFX, and renders H.264 + AAC MP4.
7. **VIDEO QUALITY INSPECTION** (`quality_inspector.py` + `second_mind_visual_audit`) — Runs `ffprobe`, FFmpeg `volumedetect`, `silencedetect`, `blackdetect`, subtitle sync/margin checks (`output/quality_report.json`), and Gemini 2.5 Flash Vision inspection on 3 rendered frames.
8. **THUMBNAIL VALIDATION** (`quality_inspector.py`) — Confirms `output/thumbnail.jpg` exists, is valid JPEG >= 10 KB, and meets minimum dimensions (`>= 640px` wide; landscape for Long-Form).
9. **FINAL PUBLICATION APPROVAL** (`generate_short.py`) — Writes `output/publication_gate.json` (`final_approval: true/false`) and `output/system_health_report.json`. Any critical failure writes `output/.qa_blocked`.
10. **YOUTUBE SCHEDULING** (`upload_youtube.py`) — Refuses upload if `[STUDY_BOOK]`, `.qa_blocked`, `final_approval != true`, or `is_already_uploaded()` detects a duplicate in `history.json`. Otherwise schedules `+2 hours` via `videos.insert` + `thumbnails.set`.
11. **ANALYTICS COLLECTION** (`youtube_analytics.py`) — Collects `videos.list` stats (and YouTube Analytics API v2 metrics if `yt-analytics.readonly` is granted) into `analytics_history.json`.

---

## 2. File Inventory & Dependencies

| File | Role |
| :--- | :--- |
| `generate_short.py` | Main research, scriptwriting, TTS, rendering, thumbnail, and 11-stage gate orchestrator |
| `upload_youtube.py` | Safe YouTube +2h auto-scheduler with duplicate-upload & gate protection |
| `fact_checker.py` | Claim extractor + FRED/World Bank verification (`fact_check_report.json`) |
| `storytelling_engine.py` | Narrative archetype rotation & anti-cliché originality checker |
| `quality_inspector.py` | FFmpeg audio/black-screen/subtitle/thumbnail QA (`quality_report.json`) |
| `reliability_guard.py` | Exponential-backoff HTTP retries, atomic JSON + `.bak` recovery, health report |
| `youtube_analytics.py` | YouTube Data v3 & Analytics v2 metrics collector (`analytics_history.json`) |
| `content_intelligence.py` | Small-sample-guarded (>= 10 videos) performance analyzer |
| `test_pipeline.py` | Non-destructive unit & dry-run verification suite |
| `.github/workflows/main.yml` | GitHub Actions workflow (requires `contents: write`, `models: read`) |
| `worker.js` | Cloudflare Worker API proxy + 6-slot daily UTC Cron (`0 1,7,11,13,15,17 * * *`) |
| `docs/index.html` | Cyberpunk 3D Cyber-Earth Studio frontend (`finance-shorts-studio.html`) |

**New Python Dependencies:** **None.** All new modules use Python 3.11 standard library plus `requests` and `Pillow` already in `requirements.txt`, and `ffmpeg`/`ffprobe` already installed in `main.yml`.

---

## 3. API Permissions & Free vs. Paid Status

- **100% Free ($0/month):** GitHub Pages, GitHub Actions (public repo), GitHub Models (`GITHUB_TOKEN` with `models: read`), Gemini API free tier (`GEMINI_API_KEY`), Pixabay API (`PIXABAY_API_KEY`), `edge-tts`, FRED CSV, World Bank Open Data, Cloudflare Workers Free (100k req/day), and YouTube Data API v3 (100 `videos.insert`/day + 10,000 units/day).
- **Optional OAuth Scope Upgrade:** `videos.list` works with your existing YouTube upload OAuth token. To unlock full `watch_time_minutes`, `avg_view_percentage`, and `subscribers_gained` from the YouTube Analytics API v2, add `https://www.googleapis.com/auth/yt-analytics.readonly` when next regenerating `YOUTUBE_REFRESH_TOKEN`.

---

## 4. Routine Maintenance & Rollback

- **Weekly (5 min):** Check [GitHub Actions](https://github.com/Sajid357404/yt/actions) for green runs, inspect `system_health_report.json` in job artifacts if any run is `BLOCKED`, and link top Shorts' **Related Video** to Long-Form deep-dives in YouTube Studio.
- **Rollback:** Every new module is imported with `try/except ImportError` fallbacks in `generate_short.py` and `upload_youtube.py`. To revert any commit safely on GitHub, run `git revert <commit_sha>` or restore the previous file version via GitHub's file **History** button.
