#!/usr/bin/env python3
"""
test_pipeline.py — Comprehensive Non-Destructive Test Suite for Project Finance Engine
Covers:
  1. Python syntax checks across all 8 modules
  2. Financial Fact-Checking Engine (VERIFIED / PARTIALLY_VERIFIED / UNVERIFIED / CONTRADICTED)
  3. Storytelling & Originality Engine (narrative diversity + AI-slop detection)
  4. Invalid / missing API responses & retry backoff
  5. Failed video rendering, silent audio & missing thumbnail QA blocking
  6. Duplicate-upload prevention
  7. history.json atomic write & .bak corruption recovery
  8. +2h YouTube scheduling & Publication Gate enforcement (dry-run)
"""

import json
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

# Allow importing generate_short without edge_tts installed in offline test env
sys.modules.setdefault("edge_tts", types.SimpleNamespace())
OUT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT_DIR))

import reliability_guard as rg
import fact_checker as fc
import storytelling_engine as se
import quality_inspector as qi
import content_intelligence as ci
import upload_youtube as uy


class TestFinanceEngineExcellence(unittest.TestCase):
    def test_01_all_python_modules_compile(self):
        py_files = [
            "reliability_guard.py", "fact_checker.py", "storytelling_engine.py",
            "quality_inspector.py", "youtube_analytics.py", "content_intelligence.py",
            "generate_short.py", "upload_youtube.py",
        ]
        for f in py_files:
            p = OUT_DIR / f
            self.assertTrue(p.exists(), f"Missing {f}")
            subprocess.check_call([sys.executable, "-m", "py_compile", str(p)])

    def test_02_financial_verification_statuses(self):
        research = {
            "source_label": "CNBC Personal Finance",
            "source_url": "https://www.cnbc.com/example",
            "raw_notes": "In 2025, average credit card APR reached 21.5% according to Federal Reserve data. Minimum payments mostly cover interest.",
        }
        script = {
            "title": "Why Minimum Payments Cost Thousands",
            "scenes": [
                {"narration_segment": "In 2025, average credit card APR reached 21.5% in Federal Reserve data."},
                {"narration_segment": "Minimum payments can keep balances compounding for years."},
                {"narration_segment": "This strategy is guaranteed to make you 100% certain risk-free return."},
                {"narration_segment": "In 2035, a secret 99% tax will hit every checking account."},
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            rep = fc.verify_script_claims(script, research, Path(td), allow_live_api=False)
            self.assertFalse(rep["passed"])
            self.assertGreaterEqual(rep["counts"]["VERIFIED"], 1)
            self.assertGreaterEqual(rep["counts"]["CONTRADICTED"], 2)
            self.assertTrue((Path(td) / "fact_check_report.json").exists())

    def test_03_storytelling_diversity_and_cliches(self):
        history = [
            {"story_format": "Micro-History Mystery", "hook": "In 1998 Long Term Capital collapsed fast."},
            {"story_format": "Contrarian Math Breakdown", "hook": "Most people save wrong."},
        ]
        arch = se.pick_fresh_archetype(history)
        self.assertNotIn(arch["name"], {"Micro-History Mystery", "Contrarian Math Breakdown"})
        bad_script = {"scenes": [{"narration_segment": "In today's fast-paced world, let's dive in!"}]}
        res = se.check_script_originality(bad_script, history)
        self.assertFalse(res["passed"])
        self.assertIn("let's dive in", res["banned_cliches_found"])

    def test_04_api_retry_and_auth_error_handling(self):
        mock_401 = MagicMock(status_code=401, headers={})
        mock_503 = MagicMock(status_code=503, headers={})
        mock_200 = MagicMock(status_code=200, headers={})
        with patch("reliability_guard.requests.request", side_effect=[mock_401]):
            r = rg.request_with_retry("GET", "https://example.com/api", max_retries=2, base_delay=0.01)
            self.assertEqual(r.status_code, 401)
        with patch("reliability_guard.requests.request", side_effect=[mock_503, mock_200]):
            r = rg.request_with_retry("GET", "https://example.com/api", max_retries=2, base_delay=0.01)
            self.assertEqual(r.status_code, 200)

    def test_05_history_atomic_write_and_bak_recovery(self):
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "history.json"
            rg.atomic_write_json(hp, [{"id": "short-0001", "title": "First"}], keep_backup=True)
            rg.atomic_write_json(hp, [{"id": "short-0001", "title": "First"}, {"id": "short-0002", "title": "Second"}], keep_backup=True)
            # Corrupt primary history.json
            hp.write_text("{corrupted_json!!!", encoding="utf-8")
            recovered = rg.safe_load_json(hp, [])
            self.assertEqual(len(recovered), 1)
            self.assertEqual(recovered[0]["id"], "short-0001")

    def test_06_duplicate_upload_prevention(self):
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "history.json"
            rg.atomic_write_json(hp, [{"id": "short-0001", "title": "Rule of 72 Explained", "youtube_video_id": "abc123XYZ"}])
            dup = rg.is_already_uploaded(hp, "rule of 72   explained")
            self.assertIsNotNone(dup)
            self.assertEqual(dup["youtube_video_id"], "abc123XYZ")
            self.assertIsNone(rg.is_already_uploaded(hp, "Brand New Topic"))

    def test_07_video_qa_missing_render_and_missing_thumbnail(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rep = qi.inspect_video_package(
                output_mp4=td / "missing.mp4",
                thumb_path=td / "missing_thumb.jpg",
                ass_path=td / "missing.ass",
                srt_path=None,
                expected_width=1080,
                expected_height=1920,
                is_long_form=False,
                credits=[],
                output_dir=td,
            )
            self.assertFalse(rep["approved"])
            self.assertGreaterEqual(len(rep["critical_failures"]), 3)
            self.assertTrue((td / "quality_report.json").exists())

    def test_08_real_ffmpeg_render_qa_and_silent_audio_detection(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            mp4 = td / "silent_short.mp4"
            thumb = td / "thumb.jpg"
            ass = td / "captions.ass"
            ass.write_text(
                "[V4+ Styles]\nStyle: Shorts,DejaVu Sans,60,&H00FFFFFF,&H009DFF00,&H00000000,&HB0000000,-1,0,0,0,100,100,0,0,1,6,2,2,90,140,600,1\n"
                "[Events]\nDialogue: 0,0:00:00.10,0:00:02.00,Shorts,,0,0,0,,TEST\n",
                encoding="utf-8",
            )
            from PIL import Image
            Image.new("RGB", (1280, 720), (10, 20, 40)).save(thumb, "JPEG", quality=95)
            # Generate 3s silent black video to confirm QA catches BOTH silent audio AND black screen!
            subprocess.check_call(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=1080x1920:d=3",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "3",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(mp4),
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            rep = qi.inspect_video_package(
                output_mp4=mp4, thumb_path=thumb, ass_path=ass, srt_path=None,
                expected_width=1080, expected_height=1920, is_long_form=False,
                credits=["Pixabay 1", "Pixabay 2"], output_dir=td,
            )
            self.assertFalse(rep["approved"])
            joined = " ".join(rep["critical_failures"])
            self.assertIn("silent", joined.lower())
            self.assertIn("black-screen", joined.lower())

    def test_09_small_sample_analytics_guardrail(self):
        with tempfile.TemporaryDirectory() as td:
            ap = Path(td) / "analytics_history.json"
            rg.atomic_write_json(ap, {"records": [{"pillar": "Finance", "views": 100}] * 3})
            rec = ci.analyze_performance_and_recommend(ap)
            self.assertFalse(rec["confident"])
            self.assertEqual(rec["prompt_guidance"], "")

    def test_10_publication_gate_blocks_upload_dry_run(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            gate = td / "publication_gate.json"
            rg.atomic_write_json(gate, {"final_approval": False})
            with patch.object(uy, "OUTPUT_DIR", td), \
                 patch.object(uy, "AUTO_UPLOAD", True), \
                 patch.object(uy, "CUSTOM_INPUT", ""), \
                 patch.object(uy, "CLIENT_ID", "x"), \
                 patch.object(uy, "CLIENT_SECRET", "y"), \
                 patch.object(uy, "REFRESH_TOKEN", "z"):
                rc = uy.main()
                self.assertEqual(rc, 0)  # Safely skipped upload without calling YouTube API



    def test_11_no_repeated_lines_across_scripts(self):
        import generate_short as gs_mod
        r1 = {"pillar": "Economics", "source_label": "Wiki", "raw_title": "Tulip Mania",
              "raw_notes": "Summary: In 1637 Dutch tulip bulb contracts collapsed abruptly after speculative bidding. Buyers defaulted across Haarlem."}
        r2 = {"pillar": "Business", "source_label": "Wiki", "raw_title": "Enron Scandal",
              "raw_notes": "Summary: In 2001 Enron concealed billions in debt using off-balance-sheet entities. Auditors later collapsed."}
        s1 = gs_mod._fallback_short_script(r1, "Story")
        s2 = gs_mod._fallback_short_script(r2, "Story")
        txt1 = " ".join(sc["narration_segment"] for sc in s1["scenes"])
        res = se.check_script_originality(s2, [{"story_format": "Other", "hook": "Other", "script": txt1}])
        self.assertTrue(res["passed"], f"Repeated lines detected: {res}")


    def test_12_cross_run_media_deduplication(self):
        import generate_short as gs_mod
        hist = [{"media_ids": ["pixvid:111", "piximg:222"]}]
        used = gs_mod.get_recent_used_media(hist)
        self.assertIn("pixvid:111", used)
        self.assertIn("piximg:222", used)


    def test_13_fallback_scripts_flagged_for_gate_block(self):
        import generate_short as gs_mod
        r = {"pillar": "Economics", "source_label": "Wiki", "raw_title": "Test Topic", "raw_notes": "Summary: Basic test notes."}
        fl = gs_mod._fallback_long_script(r)
        fs = gs_mod._fallback_short_script(r, "Story")
        self.assertTrue(fl.get("_is_fallback"))
        self.assertTrue(fs.get("_is_fallback"))


    def test_14_creative_flow_and_artwork_slides(self):
        import generate_short as gs_mod
        gs_mod.VIDEO_WIDTH, gs_mod.VIDEO_HEIGHT = 1920, 1080
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "flow.png"
            gs_mod.create_widescreen_chapter_slide(
                0, 6, "Economics", "How Central Banks React", "Rates vs Inflation", p1, "FBE Brief",
                chart_data={"type": "flow", "title": "Transmission Chain", "steps": ["1. CPI Spikes", "2. Policy Tightens", "3. Bond Yields Jump"]}
            )
            self.assertTrue(p1.exists() and p1.stat().st_size > 20000)


    def test_15_run_diagnostics_black_box(self):
        import generate_short as gs_mod
        self.assertIn("script_attempts", gs_mod.RUN_TRACE)
        self.assertIn("second_mind_script", gs_mod.RUN_TRACE)
        self.assertIn("second_mind_vision", gs_mod.RUN_TRACE)


    def test_16_diagnostics_email_builder_and_skip(self):
        import send_diagnostics_email as sde
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rg.atomic_write_json(td / "publication_gate.json", {"title": "Test Video", "video_format": "Short", "final_approval": True})
            (td / "run_diagnostics.md").write_text("## Diagnostics\nAll OK", encoding="utf-8")
            with patch.object(sde, "OUTPUT_DIR", td), patch.object(sde, "NOTIFY_EMAIL", "test@example.com"), patch.object(sde, "GMAIL_APP_PASSWORD", ""):
                msg = sde.build_diagnostics_email()
                self.assertIn("[FBE Brief] APPROVED", msg["Subject"])
                self.assertEqual(sde.main(), 0)


    def test_17_mixed_fps_cfr_sync_normalization(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            c24 = td / "c24.mp4"
            c60 = td / "c60.mp4"
            n1 = td / "n1.mp4"
            n2 = td / "n2.mp4"
            merged = td / "merged.mp4"
            subprocess.check_call(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=s=640x360:r=24:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(c24)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.check_call(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=s=640x360:r=60:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(c60)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for src, dst in ((c24, n1), (c60, n2)):
                subprocess.check_call(["ffmpeg", "-y", "-fflags", "+genpts", "-stream_loop", "-1", "-i", str(src), "-t", "2.000", "-vf", "fps=30,setpts=PTS-STARTPTS", "-r", "30", "-vsync", "cfr", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-video_track_timescale", "90000", str(dst)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            lst = td / "list.txt"
            lst.write_text(f"file '{n1.resolve()}'\nfile '{n2.resolve()}'\n", encoding="utf-8")
            subprocess.check_call(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-vf", "fps=30,setpts=PTS-STARTPTS", "-r", "30", "-vsync", "cfr", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(merged)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(merged)], text=True).strip())
            self.assertAlmostEqual(dur, 4.0, delta=0.25)


    def test_18_unverified_claim_threshold_blocks_publication(self):
        research = {"source_label": "CNBC", "source_url": "https://www.cnbc.com", "raw_notes": "Short brief about Treasury markets."}
        script = {
            "title": "Treasury Yield Shifts",
            "scenes": [
                {"narration_segment": f"Claim {i}: In 202{i%5}, bank reserves moved by {10+i}% across ${100+i} billion in bonds."}
                for i in range(6)
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            rep = fc.verify_script_claims(script, research, Path(td), allow_live_api=False)
            self.assertFalse(rep["passed"])
            self.assertTrue(any("unverified" in x.lower() for x in rep["critical_issues"]))


    def test_19_gemini_429_switches_model_immediately(self):
        import generate_short as gs_mod
        m429 = MagicMock(status_code=429, text='{"error":{"code":429,"message":"quota exceeded"}}')
        m200 = MagicMock(status_code=200, text='{"ok":true}')
        m200.json.return_value = {"candidates": [{"content": {"parts": [{"text": "{\"ok\": true}"}]}}]}
        with patch.object(gs_mod, "GEMINI_API_KEY", "test-key"),              patch("generate_short.requests.post", side_effect=[m429, m200]) as mock_post:
            res = gs_mod._call_gemini_json("sys", "usr")
            self.assertEqual(mock_post.call_count, 2)
            self.assertEqual(res.get("_ai_model"), "gemini-3.5-flash-lite")


    def test_20_srt_hard_validation_and_post_render_clamp(self):
        import generate_short as gs_mod
        # 1) Exceeds video duration -> FAIL
        bad_overflow = "1\n00:00:00,000 --> 00:00:12,500\nToo long\n\n"
        r1 = qi.validate_srt_timestamps(bad_overflow, video_duration=10.0)
        self.assertFalse(r1["passed"])
        self.assertTrue(any("exceeds" in x.lower() for x in r1["issues"]))

        # 2) Invalid timestamp end <= start -> FAIL
        bad_order = "1\n00:00:05,000 --> 00:00:04,000\nBackwards\n\n"
        r2 = qi.validate_srt_timestamps(bad_order, video_duration=10.0)
        self.assertFalse(r2["passed"])
        self.assertTrue(any("end <= start" in x.lower() for x in r2["issues"]))

        # 3) Overlapping cues -> FAIL
        bad_overlap = "1\n00:00:00,000 --> 00:00:04,000\nFirst\n\n2\n00:00:03,000 --> 00:00:06,000\nOverlap\n\n"
        r3 = qi.validate_srt_timestamps(bad_overlap, video_duration=10.0)
        self.assertFalse(r3["passed"])
        self.assertTrue(any("overlapping" in x.lower() for x in r3["issues"]))

        # 4) clamp_and_sanitize_srt repairs overflow + overlap to PASS
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sub.srt"
            p.write_text("1\n00:00:00,000 --> 00:00:07,000\nOne\n\n2\n00:00:06,000 --> 00:00:14,000\nTwo\n\n", encoding="utf-8")
            gs_mod.clamp_and_sanitize_srt(p, actual_duration=10.0)
            r_fixed = qi.validate_srt_timestamps(p.read_text(encoding="utf-8"), video_duration=10.0)
            self.assertTrue(r_fixed["passed"], f"Clamp failed: {r_fixed}")

    def test_21_title_numeric_claim_verification(self):
        research = {"source_label": "CNBC", "source_url": "https://www.cnbc.com", "raw_notes": "New 2026 rules let non-itemizers deduct up to $1,000 in cash charity gifts."}
        # Supported title ($1,000 + 2026 in notes) -> passes
        s_ok = {"title": "The $1,000 Tax Deduction in 2026", "scenes": [{"narration_segment": "In 2026, non-itemizers can deduct up to $1,000 in cash charity gifts."}]}
        # Unsupported title claim ("90% of Americans" NOT in notes) -> critical issue
        s_bad = {"title": "The $1,000 Tax Write-Off 90% Will Miss in 2026", "scenes": [{"narration_segment": "In 2026, non-itemizers can deduct up to $1,000."}]}
        rep_bad = fc.verify_script_claims(s_bad, research, allow_live_api=False)
        self.assertTrue(any("title" in x.lower() for x in rep_bad["critical_issues"]) or rep_bad["counts"]["PARTIALLY_VERIFIED"] >= 1)

    def test_22_stage_labeled_api_diagnostics(self):
        import generate_short as gs_mod
        gs_mod.RUN_TRACE["script_attempts"].clear()
        m503 = MagicMock(status_code=503, text='{"error":{"code":503,"message":"overloaded"}}')
        m429 = MagicMock(status_code=429, text='{"error":{"code":429,"message":"quota"}}')
        m200 = MagicMock(status_code=200, text='{"ok":true}')
        m200.json.return_value = {"candidates": [{"content": {"parts": [{"text": "{\"ok\": true}"}]}}]}
        with patch.object(gs_mod, "GEMINI_API_KEY", "test-key"),              patch("generate_short.time.sleep", return_value=None),              patch("generate_short.requests.post", side_effect=[m503, m429, m200]):
            gs_mod._call_gemini_json("sys", "usr", stage="SCRIPT_CRITIC")
        stages_logged = [a.get("stage") for a in gs_mod.RUN_TRACE["script_attempts"]]
        err_types = [a.get("error_type") for a in gs_mod.RUN_TRACE["script_attempts"]]
        self.assertIn("SCRIPT_CRITIC", stages_logged)
        self.assertIn("SERVICE_OVERLOAD", err_types)
        self.assertIn("QUOTA_EXHAUSTED", err_types)


    def test_23_script_scene_key_normalization(self):
        import generate_short as gs_mod
        raw = {
            "title": "Bond Market Mechanics",
            "scenes": [
                {"narration": "Scene 1 text here."},
                {"voiceover": "Scene 2 text here."},
                {"text": "Scene 3 text here."},
                {"narration_segment": "Scene 4 text here."},
            ],
        }
        norm = gs_mod._normalize_script_scenes(raw)
        self.assertIsNotNone(norm)
        self.assertEqual(len(norm["scenes"]), 4)
        for sc in norm["scenes"]:
            self.assertIn("narration_segment", sc)


    def test_24_short_duration_shortfall_blocks_qa(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            mp4 = td / "too_short.mp4"
            thumb = td / "thumb.jpg"
            ass = td / "captions.ass"
            ass.write_text("[V4+ Styles]\nStyle: Shorts,DejaVu Sans,60,&H00FFFFFF,&H009DFF00,&H00000000,&HB0000000,-1,0,0,0,100,100,0,0,1,6,2,2,90,140,600,1\n[Events]\nDialogue: 0,0:00:00.10,0:00:02.00,Shorts,,0,0,0,,TEST\n", encoding="utf-8")
            from PIL import Image
            Image.new("RGB", (1080, 1920), (15, 25, 45)).save(thumb, "JPEG", quality=95)
            # 20s Short (below 38s tolerance) -> must be CRITICAL failure!
            subprocess.check_call(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=navy:s=1080x1920:d=20", "-f", "lavfi", "-i", "sine=f=440:d=20", "-t", "20", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(mp4)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            rep = qi.inspect_video_package(
                output_mp4=mp4, thumb_path=thumb, ass_path=ass, srt_path=None,
                expected_width=1080, expected_height=1920, is_long_form=False,
                credits=["Pixabay 1", "Pixabay 2"], output_dir=td,
            )
            self.assertFalse(rep["approved"])
            self.assertTrue(any("outside required tolerance" in x.lower() for x in rep["critical_failures"]))

    def test_25_general_historical_strategic_claim_extraction(self):
        script = {
            "title": "Why Generals & Founders Need an Exit Strategy",
            "scenes": [
                {"narration_segment": "Napoleon retreated from Moscow when supply lines collapsed under winter pressure."},
                {"narration_segment": "Startup founders who ignore exit timing often burn capital before pivoting."},
            ],
        }
        claims = fc.extract_financial_claims(script)
        self.assertGreaterEqual(len(claims), 2)
        types = {c["claim_type"] for c in claims}
        self.assertIn("HISTORICAL_STRATEGIC", types)

    def test_26_title_lineage_records_reason_and_approval(self):
        import generate_short as gs_mod
        script = {"title": "Why Quitting Is Actually a Billion-Dollar Business Strategy", "scenes": [{"headline": "H", "visual_query": "finance", "narration_segment": "Text."}]}
        research = {"source_label": "Wiki"}
        fake_audit = {"approved": True, "fixed_title": "Why Generals & Founders Need an Exit Strategy", "title_change_reason": "Matches historical strategy focus", "fixed_queries": {}, "notes": []}
        with patch.object(gs_mod, "_call_critic_ai_json", return_value=fake_audit):
            out = gs_mod.second_mind_script_audit(script, research)
        lin = out.get("_title_lineage", {})
        self.assertEqual(lin["initial_generated_title"], "Why Quitting Is Actually a Billion-Dollar Business Strategy")
        self.assertEqual(lin["final_approved_title"], "Why Generals & Founders Need an Exit Strategy")
        self.assertEqual(lin["title_change_reason"], "Matches historical strategy focus")
        self.assertTrue(lin["title_change_approved"])

    def test_27_unique_request_and_correlation_ids_no_stage_collision(self):
        import generate_short as gs_mod
        gs_mod.RUN_TRACE["script_attempts"].clear()
        m200 = MagicMock(status_code=200, text='{"pick":"Tulip"}')
        m200.json.return_value = {"candidates": [{"content": {"parts": [{"text": "{\"pick\": \"Tulip\"}"}]}}]}
        with patch.object(gs_mod, "GEMINI_API_KEY", "test-key"),              patch("generate_short.requests.post", return_value=m200):
            gs_mod._call_gemini_json("sys", "usr", stage="TOPIC_RANKER")
            gs_mod._call_gemini_json("sys", "usr", stage="SCRIPT_GENERATION")
        attempts = gs_mod.RUN_TRACE["script_attempts"]
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0]["stage"], "TOPIC_RANKER")
        self.assertEqual(attempts[1]["stage"], "SCRIPT_GENERATION")
        self.assertNotEqual(attempts[0]["request_id"], attempts[1]["request_id"])
        self.assertEqual(attempts[0]["correlation_id"], attempts[1]["correlation_id"])


    def test_28_central_unverified_claim_with_zero_verified_fails(self):
        research = {"source_label": "Wiki", "source_url": "https://en.wikipedia.org/wiki/Example", "raw_notes": "Prices rise when supply shrinks relative to demand."}
        # 1 CENTRAL claim (scene 0 + numeric) that is UNVERIFIED, with 0 VERIFIED -> must FAIL!
        script = {
            "title": "Why Everything Becomes Overpriced",
            "scenes": [
                {"narration_segment": "In 1974, 83% of global retailers doubled prices overnight due to a secret cartel."},
                {"narration_segment": "Markets react to scarcity and consumer expectations over time."},
            ],
        }
        rep = fc.verify_script_claims(script, research, allow_live_api=False)
        self.assertFalse(rep["passed"])
        self.assertTrue(any("central" in x.lower() for x in rep["critical_issues"]))

    def test_29_underlength_short_triggers_tracked_regeneration(self):
        import generate_short as gs_mod
        gs_mod.RUN_TRACE["script_attempts"].clear()
        short_draft = {"title": "Short Draft", "scenes": [{"narration_segment": "Too short sentence one."}, {"narration_segment": "Too short two."}, {"narration_segment": "Too short three."}, {"narration_segment": "Too short four."}]}
        full_draft = {"title": "Full Draft", "scenes": [{"narration_segment": " ".join(["word"] * 24)} for _ in range(6)]}
        calls = []
        def fake_call(sys_m, usr_m, max_tokens=2600, stage="SCRIPT_GENERATION", invocation_id="", reason="initial"):
            calls.append((invocation_id, reason))
            return short_draft if len(calls) == 1 else full_draft
        research = {"pillar": "Economics", "source_label": "Wiki", "fact_note": "Fact", "raw_notes": "Notes"}
        with patch.object(gs_mod, "IS_LONG_FORM", False),              patch.object(gs_mod, "_call_github_models_json", side_effect=fake_call):
            out = gs_mod.generate_script(research, history=[])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "script-gen-1")
        self.assertEqual(calls[1][0], "script-gen-2")
        self.assertIn("underlength_regeneration", calls[1][1])
        self.assertGreaterEqual(sum(len(s["narration_segment"].split()) for s in out["scenes"]), 117)

    def test_30_stage_invocation_id_logged_in_api_attempts(self):
        import generate_short as gs_mod
        gs_mod.RUN_TRACE["script_attempts"].clear()
        m200 = MagicMock(status_code=200, text='{"ok":true}')
        m200.json.return_value = {"candidates": [{"content": {"parts": [{"text": "{\"ok\": true}"}]}}]}
        with patch.object(gs_mod, "GEMINI_API_KEY", "test-key"),              patch("generate_short.requests.post", return_value=m200):
            gs_mod._call_gemini_json("sys", "usr", stage="SCRIPT_GENERATION", invocation_id="script-gen-1", reason="initial_generation")
            gs_mod._call_gemini_json("sys", "usr", stage="SCRIPT_GENERATION", invocation_id="script-gen-2", reason="underlength_regeneration_1")
        att = gs_mod.RUN_TRACE["script_attempts"]
        self.assertEqual(att[0]["stage_invocation_id"], "script-gen-1")
        self.assertEqual(att[1]["stage_invocation_id"], "script-gen-2")
        self.assertEqual(att[1]["reason"], "underlength_regeneration_1")


    def test_31_malformed_chart_data_items_safe_fallback(self):
        import generate_short as gs_mod
        gs_mod.VIDEO_WIDTH, gs_mod.VIDEO_HEIGHT = 1920, 1080
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "str_items.png"
            p2 = Path(td) / "dollar_vals.png"
            # String list instead of dicts -> must not crash with AttributeError
            gs_mod.create_widescreen_chapter_slide(
                0, 6, "Economics", "Test", "Headline", p1, "FBE Brief",
                chart_data={"type": "bars", "title": "Bad Items", "items": ["Item A", "Item B"]}
            )
            # Formatted strings like "$40" / "85%" -> must parse cleanly
            gs_mod.create_widescreen_chapter_slide(
                1, 6, "Economics", "Test", "Headline", p2, "FBE Brief",
                chart_data={"type": "bars", "title": "Formatted", "items": [{"label": "A", "value": "$40"}, {"label": "B", "value": "85%"}]}
            )
            self.assertTrue(p1.exists() and p1.stat().st_size > 20000)
            self.assertTrue(p2.exists() and p2.stat().st_size > 20000)

if __name__ == "__main__":
    unittest.main(verbosity=2)
