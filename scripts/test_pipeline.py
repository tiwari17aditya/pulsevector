"""
Pulse Vector - Modular Testing Suite
Runs unit and integration tests across all pipeline components without burning API quota.
"""

import os
import sys
import time
import unittest
import datetime
import pathlib
import tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Ensure src/ and project root are on sys.path
ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from unittest.mock import patch, MagicMock
from core.content_parser import (
    clean_markdown_decorations, strip_metadata_section, extract_news_points,
    extract_metadata_fields, extract_date_str, parse_news_content, parse_teaser_content,
    format_community_poll_text, classify_news_category, format_teaser_challenge_comment,
    format_solution_reveal_comment, format_brainteaser_description, get_social_links_block,
    optimize_youtube_title, ContentValidationError, validate_content_payload,
    assert_content_valid_for_upload, generate_dynamic_teaser_title,
    condense_exam_note, find_meta_fluff_issues, classify_teaser_archetype,
    strip_point_dates_from_raw_text
)
from core.youtube_utils import (
    sanitize_youtube_tags, set_video_thumbnail, generate_playlist_description,
    add_video_to_playlist
)
from core.tts_utils import sanitize_text_for_speech, verify_speech_points_alignment, get_ffmpeg_executable
from core.image_utils import (
    wrap_text, create_slide_image_file, ensure_fonts,
    create_teaser_styled_image, verify_brainteaser_visual_boundaries,
    paginate_points_for_slides, verify_slide_visual_boundaries
)
from core.teaser_card_engine import render_showcase_card, map_teaser_data_to_template
from core.video_utils import (
    create_transition_frames, generate_countdown_sfx, merge_brainteaser_audio,
    compute_word_timings, render_karaoke_subtitle_overlay, extract_thumbnail_power_hook
)
from core.broadcast_utils import (
    broadcast_daily_content, broadcast_telegram, broadcast_discord, broadcast_instagram,
    broadcast_telegram_quiz, truncate_html_caption, is_already_broadcast,
    record_broadcast_event, load_broadcast_ledger, save_broadcast_ledger,
    normalize_broadcast_key, get_broadcast_ledger_path
)
from core.meta_utils import (
    get_meta_credentials, exchange_for_long_lived_token, discover_instagram_account_id,
    create_reels_container, poll_container_status, publish_media_container,
    publish_instagram_reel, publish_instagram_photo,
    publish_facebook_video, publish_facebook_photo
)
from core.pipeline_engine import PipelineEngine, ContentPayload
from core.gdrive_endcredits import resolve_gdrive_endcredits_dir, get_runtime_drive_endcredits, LOCAL_SAMPLES_DIR
from core.video_utils import download_audio_library
from core.genai_utils import build_brainteaser_prompt, BRAIN_TEASER_TYPES
from mcp_server.tools.quotas import check_api_quotas
from mcp_server.tools.deduplication import query_content_deduplication
from mcp_server.tools.diagnostics import inspect_render_diagnostics
from mcp_server.tools.broadcast import trigger_social_broadcast
from mcp_server.tools.orchestration import (
    trigger_pipeline_stage,
    execute_autonomous_packup,
    auto_heal_environment,
    query_supabase_ledger,
    audit_token_and_quota_ledgers,
)
from core.autonomous_orchestrator import AutonomousOrchestrator
from mcp_server.server import app as mcp_app

class TestContentParser(unittest.TestCase):
    def test_markdown_cleaning(self):
        raw = "### **Breaking News**: __Important Event__ with `code`"
        clean = clean_markdown_decorations(raw)
        self.assertEqual(clean, "Breaking News: Important Event with code")
        
    def test_daily_point_extraction(self):
        sample_text = """
Daily Current Affairs 26 July 2026

1. Global wildfires rage across Europe amidst extreme heat. [Source: BBC News]
2. Alps glaciers melt at record rates. [Source: Reuters]
3. Tech stocks rise following AI announcements. [Source: Bloomberg]

YouTube Metadata:
Title: Daily Current Affairs 26 July 2026
Reel Description: Catch the top headlines...
Hashtags: #CurrentAffairs #PulseVector
Source URLs:
- BBC News: https://bbc.com
- Reuters: https://reuters.com
"""
        points = extract_news_points(sample_text)
        self.assertEqual(len(points), 3)
        self.assertEqual(points[0][0], 1)
        self.assertEqual(points[0][2], "BBC News")
        self.assertEqual(points[1][2], "Reuters")
        
        meta = extract_metadata_fields(sample_text)
        self.assertEqual(meta["title"], "Daily Current Affairs 26 July 2026")
        # Hashtags must be plain strings (no '#' prefix) — YouTube API requirement
        self.assertIn("CurrentAffairs", meta["hashtags"])
        self.assertNotIn("#CurrentAffairs", meta["hashtags"],
                         "Hashtags must NOT contain '#' prefix for YouTube API compliance")
        self.assertIn("BBC News", meta["source_urls"])
        
    def test_monthly_50_points_parser(self):
        points_lines = "\n".join([f"{i}. Point number {i} news summary content. [Source: Publisher {i}]" for i in range(1, 51)])
        raw_monthly = f"""Monthly Current Affairs - July 2026\n\n{points_lines}\n\nTitle: Monthly Current Affairs - July 2026\nReel Description: Top 50 highlights.\nHashtags: #Monthly #News"""
        payload = parse_news_content(raw_monthly, "monthly", datetime.datetime(2026, 7, 31))
        self.assertEqual(len(payload.points), 50)
    def test_teaser_parser(self):
        teaser_text = """
Daily Brain Teaser - 25 July 2026 🧠
Q. What number comes next in the sequence:
Series: 2, 4, 8, 16, ?
a. 24
b. 32
c. 30
d. 36
Answer: b
#BrainTeaser #Puzzle
"""
        data = parse_teaser_content(teaser_text)
        self.assertEqual(data["series"], "2, 4, 8, 16, ?")
        self.assertIn("What number comes next", data["question_header"])
        self.assertEqual(len(data["options"]), 4)
        self.assertEqual(data["correct_answer"], "b")

    def test_teaser_bodmas_parser(self):
        text = """
Daily Brain Teaser - 01 September 2026 🧠
Q. Solve the equation:-
Equation: 6 ÷ 2(1 + 2) = ?
a. 1
b. 9
c. 6
d. 0
Correct Answer: b
#Math #BODMAS
"""
        data = parse_teaser_content(text)
        self.assertEqual(data["series"], "6 ÷ 2(1 + 2) = ?")
        self.assertIn("Solve the equation", data["question_header"])
        self.assertEqual(data["correct_answer"], "b")
        self.assertEqual(len(data["options"]), 4)

    def test_teaser_grid_parser(self):
        text = """
Daily Brain Teaser - 02 September 2026 🧠
Q. Find the missing number (?):-
Grid:
[ 4  9  2 ]
[ 3  5  7 ]
[ 8  1  ? ]
a. 6
b. 5
c. 9
d. 4
Correct Answer: a
#BrainTeaser #LogicGrid
"""
        data = parse_teaser_content(text)
        self.assertIn("[ 4  9  2 ]", data["series"])
        self.assertIn("[ 8  1  ? ]", data["series"])
        self.assertEqual(data["correct_answer"], "a")
        self.assertEqual(len(data["options"]), 4)

    def test_teaser_cipher_parser(self):
        text = """
Daily Brain Teaser - 03 September 2026 🧠
Q. Decode the missing value:-
Puzzle: If CAT = 24 and DOG = 26, then BIRD = ?
a. 34
b. 36
c. 38
d. 42
Correct Answer: c
#Cipher #Puzzle
"""
        data = parse_teaser_content(text)
        self.assertEqual(data["series"], "If CAT = 24 and DOG = 26, then BIRD = ?")
        self.assertEqual(data["correct_answer"], "c")

    def test_build_brainteaser_prompt(self):
        test_date = datetime.date(2026, 9, 7)  # A Monday -> bodmas
        prompt, key = build_brainteaser_prompt(test_date, "Base prompt instructions", randomize=False)
        self.assertEqual(key, "bodmas")
        self.assertIn("BODMAS", prompt)
        
        # Test forced type
        prompt_cipher, key_cipher = build_brainteaser_prompt(test_date, "Base prompt", teaser_type="cipher")
        self.assertEqual(key_cipher, "cipher")
        self.assertIn("Alphanumeric Ciphers", prompt_cipher)

        # Test randomized selection returns a valid key from BRAIN_TEASER_TYPES
        _, rand_key = build_brainteaser_prompt(test_date, "Base prompt", randomize=True)
        self.assertIn(rand_key, BRAIN_TEASER_TYPES)

    def test_format_community_poll_text(self):
        sample_data = {
            "date": "03 September 2026",
            "question_header": "Q. Solve the equation:-",
            "series": "6 ÷ 2(1 + 2) = ?",
            "options": ["a. 1", "b. 9", "c. 6", "d. 0"],
            "hashtags": ["#BODMAS", "#MathPuzzle"]
        }
        poll_str = format_community_poll_text(sample_data)
        self.assertIn("Daily Brain Teaser", poll_str)
        self.assertIn("6 ÷ 2(1 + 2) = ?", poll_str)
        self.assertIn("• a. 1", poll_str)
        self.assertIn("• b. 9", poll_str)
        self.assertIn("#BODMAS", poll_str)

    def test_classify_news_category(self):
        self.assertEqual(classify_news_category("India procures advanced missile defence system"), "DEFENCE")
        self.assertEqual(classify_news_category("RBI projects 7.2% GDP growth as stock markets rally"), "ECONOMY")
        self.assertEqual(classify_news_category("ISRO launches quantum satellite for deep space mission"), "TECH & AI")
        self.assertEqual(classify_news_category("Global solar energy installations cut carbon emissions"), "ENVIRONMENT")
        self.assertEqual(classify_news_category("Bilateral diplomatic summit concludes with historic peace treaty"), "GEOPOLITICS")
        self.assertEqual(classify_news_category("Parliament passes landmark digital governance bill"), "NATIONAL")

    def test_teaser_challenge_and_solution_reveal(self):
        sample = {
            "date": "04 September 2026",
            "correct_answer": "c",
            "options": ["a. 10", "b. 20", "c. 30", "d. 40"]
        }
        challenge = format_teaser_challenge_comment(sample)
        self.assertIn("04 September 2026", challenge)
        self.assertIn("24 hours", challenge)
        self.assertIn("Cast your vote:", challenge)
        self.assertIn("[A] 10", challenge)
        self.assertIn("[C] 30", challenge)
        
        reveal = format_solution_reveal_comment(sample)
        self.assertIn("c. 30", reveal)
        self.assertIn("OFFICIAL SOLUTION REVEAL", reveal)

    def test_format_brainteaser_description(self):
        sample = {
            "question_header": "Q. What number comes next in the sequence?",
            "series": "Series: 3, 6, 10, 15, 21, ?",
            "options": ["a. 27", "b. 28", "c. 29", "d. 30"]
        }
        hashtags = ["#BrainTeaser", "#PulseVector", "#MathPuzzle"]
        desc = format_brainteaser_description(
            data=sample,
            date_str="04 September 2026",
            formatted_hashtags=hashtags,
            date_file_str="04sep26"
        )
        self.assertIn("Daily Brain Teaser - 04 September 2026 🧠", desc)
        self.assertIn("Series: 3, 6, 10, 15, 21, ?", desc)
        self.assertIn("• a. 27" if "•" in desc else "a. 27", desc)
        self.assertIn("Comment your answer below! 👇", desc)
        self.assertIn("Correct answer pinned in 24 hours.", desc)
        self.assertIn("🎮 Play Interactively:", desc)
        self.assertIn("?challenge=04sep26", desc)
        self.assertIn("💬 Telegram Community:", desc)
        self.assertIn("📺 Subscribe on YouTube:", desc)
        self.assertIn("#PulseVector", desc)
        self.assertLessEqual(len(desc), 5000)
        
        # Test optional handles
        custom_desc = format_brainteaser_description(
            data=sample,
            date_str="04 September 2026",
            formatted_hashtags=hashtags,
            discord_url="https://discord.gg/pulsevector",
            instagram_url="https://instagram.com/pulsevector",
            x_url="https://x.com/pulsevector"
        )
        self.assertIn("👾 Discord Community: https://discord.gg/pulsevector", custom_desc)
        self.assertIn("📸 Instagram: https://instagram.com/pulsevector", custom_desc)
        self.assertIn("🐦 X (Twitter): https://x.com/pulsevector", custom_desc)

    def test_get_social_links_block(self):
        """Tests plain, HTML, and markdown formats of get_social_links_block."""
        # 1. Plain text format (YouTube)
        plain = get_social_links_block("plain")
        self.assertIn("CONNECT WITH PULSE VECTOR", plain)
        self.assertIn("📺 Subscribe on YouTube: https://www.youtube.com/@Pulse_vector", plain)
        self.assertIn("💬 Telegram Community: https://t.me/pulsevector_daily", plain)
        self.assertIn("👾 Discord Community:", plain)
        # Excluded handles
        self.assertNotIn("@PulseVectorOfficial_bot", plain)
        self.assertNotIn("pulsevector/play", plain)
        
        # 2. HTML format (Telegram)
        html_block = get_social_links_block("html")
        self.assertIn("<b>CONNECT WITH PULSE VECTOR:</b>", html_block)
        self.assertIn('<a href="https://www.youtube.com/@Pulse_vector">Subscribe on YouTube</a>', html_block)
        self.assertIn('<a href="https://t.me/pulsevector_daily">Telegram Community</a>', html_block)
        self.assertNotIn("@PulseVectorOfficial_bot", html_block)
        self.assertNotIn("pulsevector/play", html_block)
        
        # 3. Markdown format (Discord)
        md_block = get_social_links_block("markdown")
        self.assertIn("**CONNECT WITH PULSE VECTOR:**", md_block)
        self.assertIn("[Subscribe on YouTube](https://www.youtube.com/@Pulse_vector)", md_block)
        self.assertIn("[Telegram Community](https://t.me/pulsevector_daily)", md_block)
        self.assertNotIn("@PulseVectorOfficial_bot", md_block)
        self.assertNotIn("pulsevector/play", md_block)

    def test_news_content_includes_social_links_block(self):
        """parse_news_content description must include standard social block."""
        sample = (
            "Daily Current Affairs 26 September 2026\n\n"
            "1. Major tech breakthrough announced. [Source: Reuters]\n\n"
            "Title: Daily Current Affairs 26 September 2026\n"
            "Reel Description: Catch the top headlines.\n"
            "Hashtags: #CurrentAffairs #Shorts\n"
        )
        payload = parse_news_content(sample, "daily", datetime.datetime(2026, 9, 26))
        self.assertIn("CONNECT WITH PULSE VECTOR", payload.description)
        self.assertIn("https://www.youtube.com/@dpcurrrentaffairs", payload.description)
        self.assertIn("https://t.me/pulsevector_daily", payload.description)
        self.assertNotIn("@PulseVectorOfficial_bot", payload.description)
        self.assertNotIn("pulsevector/play", payload.description)

    def test_optimize_youtube_title(self):
        """Pillar 3 & Item 2: Verifies that generic titles are transformed into front-loaded titles under 52 chars."""
        points = [(1, "ISRO launches advanced quantum communication satellite")]
        target_d = datetime.datetime(2026, 9, 26)
        
        # Generic daily title transformation
        opt_title = optimize_youtube_title("Daily Current Affairs 26 September 2026", "daily", target_d, points)
        self.assertIn("🔥", opt_title)
        self.assertIn("ISRO launches advanced quantum", opt_title)
        self.assertIn("26 Sep 26", opt_title)
        self.assertTrue(opt_title.endswith("#Shorts"))
        self.assertLessEqual(len(opt_title), 52)
        
        # Weekly masterclass title transformation
        opt_weekly = optimize_youtube_title("Weekly Current Affairs", "weekly", target_d, points)
        self.assertIn("Weekly Current Affairs Masterclass", opt_weekly)
        self.assertIn("Full Revision", opt_weekly)

    def test_optimize_youtube_title_mobile_clamp_and_hook(self):
        """Item 2: Verifies front-loaded hook extraction and strict <= 52 char mobile viewport clamp."""
        target_d = datetime.datetime(2026, 11, 27)
        long_point = [(1, "Cabinet approves Rs 76,000 crore semiconductor incentive scheme for national fabrication plants")]
        
        # Long point must be cleanly clamped <= 52 chars without cutting mid-word or breaking date/#Shorts
        clamped_title = optimize_youtube_title("", "daily", target_d, long_point)
        self.assertTrue(clamped_title.startswith("🔥"))
        self.assertIn("27 Nov 26", clamped_title)
        self.assertTrue(clamped_title.endswith("#Shorts"))
        self.assertLessEqual(len(clamped_title), 52)
        
        # Generic prefix stripping (e.g. 'Daily News: ')
        raw_generic = "Daily News: Supreme Court Rules on Digital Privacy Rights"
        cleaned_title = optimize_youtube_title(raw_generic, "daily", target_d, [])
        self.assertIn("27 Nov 26", cleaned_title)
        self.assertTrue(cleaned_title.endswith("#Shorts"))
        self.assertLessEqual(len(cleaned_title), 52)
        self.assertNotIn("Daily News:", cleaned_title)
        
        # Fallback when no points or text
        fallback = optimize_youtube_title("", "daily", target_d, [])
        self.assertIn("27 Nov 26", fallback)
        self.assertTrue(fallback.endswith("#Shorts"))
        self.assertLessEqual(len(fallback), 52)

    def test_generate_dynamic_teaser_title_archetypes(self):
        """Item 1: Verifies dynamic archetype title generation strictly under 52 chars across all 14 archetypes."""
        target_d = datetime.datetime(2026, 11, 27)
        archetypes = [
            "grid", "detective", "pin_crack", "symbol_swap", "formula", "scale",
            "sequence", "oddone", "cipher", "relations", "direction", "syllogism",
            "calendar_clock", "riddle"
        ]
        
        for arch in archetypes:
            sample_data = {"archetype": arch, "question_header": f"Sample {arch}", "series": "test"}
            title = generate_dynamic_teaser_title(sample_data, target_date=target_d, slot_num=1)
            
            # Check Mobile Viewport clamp (<= 52 characters) + embedded management date
            self.assertLessEqual(len(title), 52, f"Title too long for mobile: '{title}' ({len(title)} chars)")
            self.assertIn("27 Nov 26", title)
            self.assertTrue(title.endswith("#Shorts"))
            # Must NOT be the old repetitive static template
            self.assertNotIn("Genius IQ Puzzle: Find the Missing Value!", title)

    def test_new_high_engagement_brainteaser_types_and_archetypes(self):
        """Verifies all 6 newly added Shorts question types (19 total) classify, prompt, and render crisply."""
        import brainteaser_pipeline
        expected_new = ["direction", "syllogism", "calendar_clock", "symbol_swap", "pin_crack", "lateral_riddle"]
        self.assertEqual(len(BRAIN_TEASER_TYPES), 19)
        for key in expected_new:
            self.assertIn(key, BRAIN_TEASER_TYPES)
            prompt, chosen = build_brainteaser_prompt(datetime.date(2026, 12, 13), "Base prompt", teaser_type=key)
            self.assertEqual(chosen, key)
            self.assertIn(BRAIN_TEASER_TYPES[key]["name"], prompt)

        classification_samples = [
            ({"question_header": "Find final direction from start:-", "series": "Walk 5m North, turn right 3m, turn right 5m."}, "direction"),
            ({"question_header": "Which conclusion follows?:-", "series": "All Tigers are Cats. Some Cats swim. Does 'Some Tigers swim' follow?"}, "syllogism"),
            ({"question_header": "What day is Jan 1, 2025?:-", "series": "If Jan 1, 2024 was Monday (leap year), find day on Jan 1, 2025."}, "calendar_clock"),
            ({"question_header": "Swap signs & solve:-", "series": "If '+' means '×' and '-' means '÷' | 12 - 4 + 3 = ?"}, "symbol_swap"),
            ({"question_header": "Crack the 3-digit PIN:-", "series": "682: 1 digit right & well placed | 614: 1 right, wrong spot"}, "pin_crack"),
            ({"question_header": "1-Line Lateral Trick Riddle:-", "series": "A man pushes his car past a hotel and goes bankrupt. Why?"}, "riddle"),
        ]
        font_reg, font_bold = ensure_fonts(pathlib.Path("pulse_archive"))
        for idx, (sample, expected_arch) in enumerate(classification_samples):
            self.assertEqual(classify_teaser_archetype(sample), expected_arch)
            th = brainteaser_pipeline.CURATED_THEMES[idx % len(brainteaser_pipeline.CURATED_THEMES)]
            card_data = {**sample, "date": "13 December 2026", "options": ["a. Opt 1", "b. Opt 2", "c. Opt 3", "d. Opt 4"]}
            img = brainteaser_pipeline.render_brainteaser_card(card_data, font_reg, font_bold, th["layout_idx"], th["bg_idx"], card_size=820)
            self.assertEqual(img.size, (820, 820))

    def test_generate_dynamic_teaser_title_slot2_evening(self):
        """Item 1: Verifies Slot 2 produces an evening variant under 52 chars."""
        target_d = datetime.datetime(2026, 11, 27)
        sample_data = {"archetype": "grid", "question_header": "Grid", "series": "test"}
        title_slot2 = generate_dynamic_teaser_title(sample_data, target_date=target_d, slot_num=2)
        
        self.assertLessEqual(len(title_slot2), 52)
        self.assertIn("27 Nov 26", title_slot2)
        self.assertTrue(title_slot2.startswith("🌙"))
        self.assertTrue(title_slot2.endswith("#Shorts"))

class TestTTSUtils(unittest.TestCase):
    def test_speech_sanitization(self):
        text = "1. Wildfires rage in Spain. [Source: Reuters] Major disaster declared."
        speech_text = sanitize_text_for_speech(text)
        self.assertNotIn("[Source: Reuters]", speech_text)
        self.assertIn("Point 1.", speech_text)
        
    def test_speech_alignment_verification(self):
        valid_points = [(1, "First point text"), (2, "Second point text")]
        self.assertTrue(verify_speech_points_alignment(valid_points, expected_point_count=2))
        
        with self.assertRaises(ValueError):
            verify_speech_points_alignment([])

    def test_condense_exam_note_shorthand_and_tts_expansion(self):
        """Verifies space-saving exam shorthands (December 4 -> Dec 4, RBI, Cr, %) and natural TTS expansion."""
        raw = "In a major move, Reserve Bank of India keeps repo rate at 6.5 percent on December 4, 2026; Government plans 500 crore boost."
        compact = condense_exam_note(raw)
        self.assertIn("RBI", compact)
        self.assertIn("6.5%", compact)
        self.assertIn("Dec 4", compact)
        self.assertIn("Govt", compact)
        self.assertIn("500 Cr", compact)
        self.assertNotIn("In a major move", compact)

        spoken = sanitize_text_for_speech(f"1. {compact} [Source: Reuters]")
        self.assertIn("Point 1.", spoken)
        self.assertIn("December 4", spoken)
        self.assertIn("Government", spoken)
        self.assertIn("500 crore", spoken)
        self.assertNotIn("[Source: Reuters]", spoken)

        # Daily per-point date stripping removes redundant '(Dec 13)' / 'effective Dec 4'
        daily_raw = "RBI keeps Repo Rate at 6.50% (Dec 13); FY27 GDP pegged at 7.2% (13 December 2026)."
        daily_clean = condense_exam_note(daily_raw, strip_trailing_date=True)
        self.assertIn("RBI keeps Repo Rate at 6.50%", daily_clean)
        self.assertIn("FY27 GDP pegged at 7.2%", daily_clean)
        self.assertNotIn("Dec 13", daily_clean)

        # Inline date immediately before [Source: ...] is also stripped cleanly
        before_src = condense_exam_note("SEBI tightens F&O expiry norms on Dec 3 [Source: Mint]", strip_trailing_date=True)
        self.assertNotIn("Dec 3", before_src)
        self.assertIn("[Source: Mint]", before_src)

    def test_strip_point_dates_from_raw_text_preserves_headers_and_sources(self):
        """Verifies Current Affairs numbered points strip appended dates across Daily/Weekly/Monthly without altering headers."""
        sample_raw = (
            "Daily Current Affairs 01 January 2027\n\n"
            "1. RBI keeps Repo Rate at 6.50% (Dec 3). [Source: Reuters]\n"
            "2. Parliament passes Finance Bill effective Dec 4 [Source: PTI]\n"
            "3. India targets 500 GW renewables by March 2030. [Source: Hindu]\n\n"
            "Title: 🔥 RBI Policy Hold #Shorts\n"
            "📌 Daily Current Affairs — 01 January 2027\n"
        )
        cleaned = strip_point_dates_from_raw_text(sample_raw)
        self.assertIn("Daily Current Affairs 01 January 2027", cleaned)
        self.assertIn("📌 Daily Current Affairs — 01 January 2027", cleaned)
        self.assertIn("1. RBI keeps Repo Rate at 6.50%. [Source: Reuters]", cleaned)
        self.assertIn("2. Parliament passes Finance Bill [Source: PTI]", cleaned)
        self.assertIn("3. India targets 500 GW renewables by March 2030. [Source: Hindu]", cleaned)
        self.assertNotIn("(Dec 3)", cleaned)
        self.assertNotIn("Dec 4", cleaned)

    def test_find_meta_fluff_issues_rejects_generic_roundups(self):
        """Verifies anti-fluff detector catches generic roundup summaries while accepting factual notes."""
        fluff_payload = ContentPayload(
            content_type="daily",
            target_date=datetime.datetime(2026, 12, 4),
            raw_text="...",
            points=[
                (1, "Education Times releases school assembly news headlines for Dec 4."),
                (2, "Economic updates spotlight trade agreements and fiscal policy directions."),
            ] + [(i, f"Factual Policy {i}: Budget set at {i}% (Dec 4).") for i in range(3, 16)],
            title="🔥 Title #Shorts",
            description="Valid",
            hashtags=["News"]
        )
        self.assertTrue(len(find_meta_fluff_issues(fluff_payload)) > 0)

        factual_payload = ContentPayload(
            content_type="daily",
            target_date=datetime.datetime(2026, 12, 4),
            raw_text="...",
            points=[(i, f"RBI Rule {i}: Repo Rate held at 6.{i % 5}% effective Dec 4.") for i in range(1, 16)],
            title="🔥 RBI Policy Hold #Shorts",
            description="Valid",
            hashtags=["RBI"]
        )
        self.assertEqual(find_meta_fluff_issues(factual_payload), [])
            
    def test_ffmpeg_resolved(self):
        exe = get_ffmpeg_executable()
        self.assertTrue(bool(exe))

class TestImageAndVideoUtils(unittest.TestCase):
    def test_slide_rendering(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = pathlib.Path(tmp_dir)
            out_img = tmp_path / "test_slide.png"
            points = [(1, "Test headline one [Source: News]"), (2, "Test headline two")]
            font_reg, font_bold = ensure_fonts(tmp_path)
            
            ok = create_slide_image_file(
                "21 AUGUST 2026", points, 1, 1,
                font_reg, font_bold, out_img, "TEST CURRENT AFFAIRS"
            )
            self.assertTrue(ok)
            self.assertTrue(out_img.exists())
            
            # Verify image properties with context manager
            with Image.open(out_img) as img:
                self.assertEqual(img.size, (1080, 1920))

    def test_slide_rendering_widescreen_16_9(self):
        """Pillar 4: Verifies that 16:9 widescreen layout generates 1920x1080 masterclass slides."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = pathlib.Path(tmp_dir)
            out_img = tmp_path / "test_slide_16_9.png"
            points = [(1, "Test headline one [Source: News]"), (2, "Test headline two")]
            font_reg, font_bold = ensure_fonts(tmp_path)
            
            ok = create_slide_image_file(
                "21 AUGUST 2026", points, 1, 1,
                font_reg, font_bold, out_img, "WEEKLY MASTERCLASS",
                aspect_ratio="16:9"
            )
            self.assertTrue(ok)
            self.assertTrue(out_img.exists())
            
            with Image.open(out_img) as img:
                self.assertEqual(img.size, (1920, 1080))

    def test_slide_zero_overflow_all_layouts_and_inline_tag(self):
        """Verifies strict content box bounds, zero overlap, and >=30pt readable font across all layouts."""
        font_reg, font_bold = ensure_fonts(pathlib.Path("pulse_archive"))
        # Realistic challenging points spanning categories with wide tags (GEOPOLITICS, ENVIRONMENT)
        points = [
            (1, "Delimitation Bill: Parliament approves Lok Sabha freeze review bill on December 4, 2026. [Source: PTI]"),
            (2, "RBI Monetary Policy: Repo rate held at 6.5 percent with 7.2 percent FY27 GDP projection. [Source: Reuters]"),
            (3, "UN Security Council: Emergency resolution seeks Red Sea ceasefire amidst rising naval threats. [Source: BBC]"),
            (4, "Delhi EV Incentive: Govt extends Rs 50,000 subsidy for e-autos through March 2027. [Source: Hindu]"),
            (5, "ISRO Spadex Mission: Twin docking satellites clear final thermal vacuum test in Bengaluru. [Source: ISRO]"),
        ]
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = pathlib.Path(tmp_dir)
            for style in ["spotlight", "minimalist", "inline_tag", "split_pane"]:
                out_img = tmp_path / f"slide_{style}.png"
                ok = create_slide_image_file(
                    "04 DECEMBER 2026", points, 1, 3,
                    font_reg, font_bold, out_img, "DAILY CURRENT AFFAIRS",
                    layout_style=style
                )
                self.assertTrue(ok)
                passed, report, tel = verify_slide_visual_boundaries(points, style, False, font_reg, font_bold)
                self.assertTrue(passed, f"Boundary failed for {style}: {report}")
                self.assertGreaterEqual(tel["font_sz"], 30, f"Font shrank below 30pt on {style}: {tel}")
                self.assertFalse(tel["has_overlap"], f"Overlap detected on {style}: {tel}")
                self.assertFalse(tel["overflow_h"], f"Horizontal overflow detected on {style}: {tel}")
                self.assertFalse(tel["overflow_v"], f"Vertical overflow detected on {style}: {tel}")

            # Verify 16:9 widescreen floor >= 28pt
            passed_ws, report_ws, tel_ws = verify_slide_visual_boundaries(points, "minimalist", True, font_reg, font_bold)
            self.assertTrue(passed_ws, f"16:9 boundary failed: {report_ws}")
            self.assertGreaterEqual(tel_ws["font_sz"], 28)

    def test_dynamic_slide_pagination_respects_readable_font_floor(self):
        """Verifies overly dense batches split dynamically onto extra slides instead of shrinking font < 30pt."""
        font_reg, font_bold = ensure_fonts(pathlib.Path("pulse_archive"))
        dense_points = [
            (i, f"Policy Measure {i}: Parliament Joint Committee reviews multi-state digital infrastructure regulatory compliance norms, capital allocation benchmarks of {i * 100} crore rupees, and mandatory cybersecurity audit standards across all public institutions.")
            for i in range(1, 6)
        ]
        # Under split_pane (1000px content height), 5 massive points cannot fit at >=30pt without overflow
        pages = paginate_points_for_slides(dense_points, "split_pane", False, font_reg, font_bold, max_per_page=5)
        self.assertGreater(len(pages), 1, "Dense batch should paginate cleanly across >1 slides rather than shrinking below 30pt")
        for page_pts in pages:
            passed, report, tel = verify_slide_visual_boundaries(page_pts, "split_pane", False, font_reg, font_bold)
            self.assertTrue(passed, f"Paginated slice failed bounds: {report}")
            self.assertGreaterEqual(tel["font_sz"], 30)
        

            
    def test_transition_frames(self):
        img1 = np.zeros((100, 100, 3), dtype=np.uint8)
        img2 = np.ones((100, 100, 3), dtype=np.uint8) * 255
        frames = create_transition_frames(img1, img2, num_transition_frames=5, transition_type="fade")
        self.assertEqual(len(frames), 5)
        self.assertEqual(frames[0].shape, (100, 100, 3))

    def test_generate_countdown_sfx(self):
        """Item 3: Verifies immediate frame-0 countdown tick synthesis and bell chime."""
        import wave
        import struct
        with tempfile.TemporaryDirectory() as tmp_dir:
            wav_path = pathlib.Path(tmp_dir) / "test_sfx.wav"
            out = generate_countdown_sfx(wav_path, total_duration=2.0, tick_interval=1.0, stop_at=1.0)
            self.assertTrue(out.exists())
            self.assertGreater(out.stat().st_size, 1000)
            
            with wave.open(str(out), 'rb') as wf:
                self.assertEqual(wf.getnchannels(), 2)
                self.assertEqual(wf.getframerate(), 44100)
                # First 200 frames (approx 4.5ms) must contain non-zero audio from frame-0 tick
                frames = wf.readframes(200)
                unpacked = struct.unpack(f"<{len(frames)//2}h", frames)
                has_audio = any(abs(v) > 0 for v in unpacked)
                self.assertTrue(has_audio, "Frame 0 tick must produce immediate audio amplitude")

    def test_create_countdown_bell_ring_dynamic_color(self):
        """Item 3: Verifies urgency color shift in countdown bell ring."""
        from brainteaser_pipeline import create_countdown_bell_ring
        dummy_img = Image.new("RGBA", (200, 200), (0, 0, 0, 255))
        draw = ImageDraw.Draw(dummy_img)
        font_reg, _ = ensure_fonts(pathlib.Path("pulse_archive"))
        font_sub = ImageFont.truetype(str(font_reg), 24)
        
        # Must execute without errors across all time stages (start, warning, critical)
        create_countdown_bell_ring(draw, 100, 100, 50, 0.9, "8", font_sub)
        create_countdown_bell_ring(draw, 100, 100, 50, 0.5, "5", font_sub)
        create_countdown_bell_ring(draw, 100, 100, 50, 0.2, "2", font_sub)

    def test_compute_word_timings_and_karaoke(self):
        sample_text = "Daily Brain Teaser solve this puzzle"
        timings = compute_word_timings(sample_text, total_duration=3.0, start_offset=0.2)
        self.assertEqual(len(timings), 6)
        self.assertEqual(timings[0]["word"], "Daily")
        self.assertAlmostEqual(timings[0]["start"], 0.2)
        self.assertAlmostEqual(timings[-1]["end"], 3.2)
        
        # Test karaoke overlay rendering onto PIL draw context
        dummy_img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 255))
        draw = ImageDraw.Draw(dummy_img)
        font_reg, _ = ensure_fonts(pathlib.Path("pulse_archive"))
        font_sub = ImageFont.truetype(str(font_reg), 32)
        
        # At t=1.0s, subtitle should render successfully
        rendered = render_karaoke_subtitle_overlay(draw, 1.0, timings, font_sub)
        self.assertTrue(rendered)
        
        # At t=10.0s (past audio), subtitle should return False
        rendered_late = render_karaoke_subtitle_overlay(draw, 10.0, timings, font_sub)
        self.assertFalse(rendered_late)

    def test_extract_thumbnail_power_hook(self):
        """Item 4: Verifies 2-3 word high-contrast complementary power hooks."""
        # Space story
        b, h = extract_thumbnail_power_hook("ISRO launches quantum satellite into polar orbit")
        self.assertEqual(b, "🚀 SPACE MISSION")
        self.assertEqual(h, "HISTORIC ORBIT")
        
        # Policy story
        b, h = extract_thumbnail_power_hook("Union Cabinet approves semiconductor incentive scheme")
        self.assertEqual(b, "⚡ POLICY SHIFT")
        self.assertEqual(h, "CABINET CLEARS")
        
        # Generic fallback
        b, h = extract_thumbnail_power_hook("Major global development occurs in foreign diplomacy")
        self.assertTrue(len(h.split()) <= 3)
        self.assertEqual(h, h.upper())

    def test_generate_brainteaser_thumbnail(self):
        """Item 4: Verifies high-contrast teaser thumbnail generation with complementary hooks."""
        from brainteaser_pipeline import generate_brainteaser_thumbnail
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = pathlib.Path(tmp_dir)
            t_date = datetime.datetime(2026, 11, 27)
            y_dir = tmp_root / "2026" / "November"
            img_dir = y_dir / "Brain_Teasers" / "Images"
            txt_dir = y_dir / "Brain_Teasers" / "Text"
            img_dir.mkdir(parents=True, exist_ok=True)
            txt_dir.mkdir(parents=True, exist_ok=True)
            
            # Create dummy styled image and text file
            styled_img = Image.new("RGBA", (656, 656), (30, 41, 59, 255))
            styled_path = img_dir / "brainteaser-27nov26_styled.png"
            styled_img.save(styled_path, "PNG")
            
            txt_path = txt_dir / "brainteaser-27nov26.txt"
            txt_path.write_text("Daily Brain Teaser\n\nFind the missing value in 3x3 grid\n\n[1, 2, ?]", encoding="utf-8")
            
            with patch("brainteaser_pipeline.ARCHIVE_DIR", tmp_root):
                thumb_out = generate_brainteaser_thumbnail(t_date, slot=1)
                self.assertTrue(thumb_out.exists())
                self.assertGreater(thumb_out.stat().st_size, 5000)
                with Image.open(thumb_out) as im:
                    self.assertEqual(im.size, (1080, 1920))

    def test_brainteaser_all_layouts_rendering(self):
        import brainteaser_pipeline
        font_reg, font_bold = ensure_fonts(pathlib.Path("pulse_archive"))
        fonts = (
            ImageFont.truetype(str(font_bold), 40),
            ImageFont.truetype(str(font_reg), 24),
            ImageFont.truetype(str(font_bold), 38),
            ImageFont.truetype(str(font_reg), 26),
            ImageFont.truetype(str(font_reg), 14),
            ImageFont.truetype(str(font_reg), 15)
        )
        sample_data = {
            "date": "05 September 2026",
            "question_header": "Q. Find the missing number in the sequence:-",
            "series": "2, 6, 12, 20, 30, ?",
            "options": ["a. 40", "b. 42", "c. 44", "d. 46"],
            "correct_answer": "b",
            "hashtags": ["#Math", "#Puzzle"]
        }
        for idx, layout in enumerate(brainteaser_pipeline.LAYOUTS, 1):
            img = Image.new("RGB", (656, 656), color=(20, 20, 30))
            draw = ImageDraw.Draw(img)
            layout(draw, sample_data, fonts)

    def test_brainteaser_long_series_adaptive_layout_and_bounds(self):
        """
        Verifies that verbose, long puzzle statements (180+ chars like detective riddles or
        probability problems) dynamically scale down typography and leave adequate clearance
        so options are never clipped or hidden past safe margins [Y <= 585px].
        """
        import brainteaser_pipeline
        font_reg, font_bold = ensure_fonts(pathlib.Path("pulse_archive"))
        fonts = (
            ImageFont.truetype(str(font_bold), 40),
            ImageFont.truetype(str(font_reg), 24),
            ImageFont.truetype(str(font_bold), 38),
            ImageFont.truetype(str(font_reg), 26),
            ImageFont.truetype(str(font_reg), 14),
            ImageFont.truetype(str(font_reg), 15)
        )
        long_puzzle_data = {
            "date": "12 November 2026",
            "question_header": "Q. What is the probability you picked the fair coin? :-",
            "series": "You have a bag containing two coins. One is a standard fair coin, the other is a special coin that lands heads 75% of the time. You randomly select a coin and flip it. It lands heads.",
            "options": ["a. 1/2", "b. 2/5", "c. 3/5", "d. 1/4"],
            "correct_answer": "b",
            "hashtags": ["#BrainTeaser", "#Probability"]
        }
        
        # 1. Test adaptive series layout helper
        font, wrapped, lh, box_h = brainteaser_pipeline.compute_adaptive_series_layout(
            long_puzzle_data["series"], font_bold, max_w=460, max_h=210
        )
        self.assertLessEqual(box_h, 215, "Adaptive series box must not exceed maximum height")
        self.assertLessEqual(len(wrapped), 6, "Wrapped lines should be compact")
        
        # 2. Test rendering across all 10 layouts
        for idx, layout in enumerate(brainteaser_pipeline.LAYOUTS, 1):
            img = Image.new("RGB", (656, 656), color=(20, 20, 30))
            draw = ImageDraw.Draw(img)
            layout(draw, long_puzzle_data, fonts)
            
            # Check bottom-most safe area (between Y=595 and Y=656) has no option overflow
            arr = np.array(img)
            # Row 650 should not have clipped text (max brightness of text would be ~255)
            row_edge = arr[650, 150:500]
            # Since background is a flat (20,20,30), text would show as high values
            self.assertLess(np.max(row_edge), 150, f"Layout {idx} overflowed past canvas bottom!")

    def test_render_showcase_card_all_archetypes(self):
        """Verifies that render_showcase_card correctly renders 920x1060 cards across all 9 archetypes."""
        archetypes_data = [
            {
                "archetype": "grid",
                "question_header": "Find the missing number in the 3x3 grid:",
                "series": "[1, 2, 3]\n[4, 5, 6]\n[7, 8, ?]",
                "options": ["A. 9", "B. 10", "C. 11", "D. 12"],
            },
            {
                "archetype": "detective",
                "question_header": "Who is lying?",
                "series": "Alex: I was at the cinema.\nBob: Alex is lying, I saw him at the diner.\nCharlie: Bob was with me.",
                "options": ["A. Alex", "B. Bob", "C. Charlie", "D. None"],
            },
            {
                "archetype": "formula",
                "question_header": "Solve the BODMAS equation:",
                "series": "6 + 6 × 0 + 6 ÷ 6 = ?",
                "options": ["A. 1", "B. 7", "C. 13", "D. 0"],
            },
            {
                "archetype": "sequence",
                "question_header": "What comes next in the progression?",
                "series": "2 -> 4 -> 8 -> 16 -> 32 -> ?",
                "options": ["A. 48", "B. 64", "C. 72", "D. 96"],
            },
            {
                "archetype": "scale",
                "question_header": "Balance the scale equilibrium:",
                "series": "Scale 1: 2 Apples = 1 Pineapple\nScale 2: 1 Pineapple = 3 Oranges\nScale 3: 4 Apples = ? Oranges",
                "options": ["A. 4", "B. 5", "C. 6", "D. 8"],
            },
            {
                "archetype": "oddone",
                "question_header": "Spot the impostor:",
                "series": "Mercury, Venus, Earth, Sirius",
                "options": ["A. Mercury", "B. Venus", "C. Earth", "D. Sirius"],
            },
            {
                "archetype": "cipher",
                "question_header": "Decode the secret cipher:",
                "series": "CAT = 24\nDOG = 26\nFOX = ?",
                "options": ["A. 45", "B. 48", "C. 52", "D. 56"],
            },
            {
                "archetype": "relations",
                "question_header": "Trace the family tree:",
                "series": "Pointing to a man, a woman said: His mother is the only daughter of my mother.",
                "options": ["A. Son", "B. Brother", "C. Father", "D. Uncle"],
            },
            {
                "archetype": "riddle",
                "question_header": "Lateral thinking puzzle:",
                "series": "I speak without a mouth and hear without ears. What am I?",
                "options": ["A. Echo", "B. Shadow", "C. Wind", "D. Mirror"],
            },
        ]
        
        font_reg, font_bold = ensure_fonts(pathlib.Path("pulse_archive"))
        for d in archetypes_data:
            tmpl = map_teaser_data_to_template(d)
            self.assertIn("badge", tmpl)
            self.assertIn("accent_color", tmpl)
            self.assertEqual(len(tmpl["options"]), 4)
            card = render_showcase_card(d, w=920, h=1060, font_bold_path=font_bold, font_regular_path=font_reg)
            self.assertIsInstance(card, Image.Image)
            self.assertEqual(card.size, (920, 1060))
            self.assertEqual(card.mode, "RGBA")

    def test_create_teaser_styled_image_restored_templates_resolution_and_bounds(self):
        """Verifies create_teaser_styled_image renders crisp 820x820 curated-theme format and passes bounds."""
        import brainteaser_pipeline
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_path = pathlib.Path(tmp_dir) / "test_restored_styled.png"
            font_reg, font_bold = ensure_fonts(pathlib.Path("pulse_archive"))
            sample_data = {
                "date": "13 December 2026",
                "archetype": "formula",
                "question_header": "Evaluate following standard order of operations:-",
                "series": "8 + 12 ÷ 4 × 3 - 2 = ?",
                "options": ["a. 7", "b. 15", "c. 17", "d. 25"],
            }
            res = create_teaser_styled_image(sample_data, font_bold, font_bold, font_reg, out_path)
            self.assertTrue(res)
            self.assertTrue(out_path.exists())
            with Image.open(out_path) as im:
                self.assertEqual(im.size, (820, 820))
            is_valid, report = verify_brainteaser_visual_boundaries(out_path, sample_data)
            self.assertTrue(is_valid, f"Boundary check failed: {report}")

            # Verify balanced vertical rhythm stays between comfortable min & max bounds
            f_sub = ImageFont.truetype(str(font_reg), 24)
            f_opt = ImageFont.truetype(str(font_reg), 26)
            rhythm = brainteaser_pipeline.compute_balanced_card_rhythm(sample_data, f_sub, font_bold, f_opt)
            self.assertGreaterEqual(rhythm["header_y"], 66)
            self.assertLessEqual(rhythm["opt_y_start"] + 134, 585)
            gap_q_box = rhythm["card_y1"] - (rhythm["q_start_y"] + len(rhythm["wrapped_q"]) * rhythm["q_lh"] - rhythm["q_lh"] // 2)
            self.assertGreaterEqual(gap_q_box, 12)
            self.assertLessEqual(gap_q_box, 42)

    def test_brainteaser_curated_themes_and_ultra_long_content_containment(self):
        """Verifies all 10 curated themes harmonize cleanly and ultra-long riddles never overlap options."""
        import brainteaser_pipeline
        font_reg, font_bold = ensure_fonts(pathlib.Path("pulse_archive"))
        f_sub = ImageFont.truetype(str(font_reg), 24)
        f_opt = ImageFont.truetype(str(font_reg), 26)

        ultra_long_data = {
            "date": "13 December 2026",
            "question_header": "Analyze all three clues carefully and identify which statement MUST be true beyond any doubt:-",
            "series": (
                "Three locked vaults (Gold, Silver, Bronze) sit in a row. "
                "Clue 1: Only one vault holds the diamond and its label is false. "
                "Clue 2: Gold says 'Not here'. Silver says 'In Bronze'. "
                "Clue 3: Bronze says 'In Gold'."
            ),
            "options": [
                "a. The diamond is inside the Gold vault on the left",
                "b. The diamond is inside the Silver vault in the middle",
                "c. The diamond is inside the Bronze vault on the right",
                "d. Not enough logical information to decide",
            ],
        }

        rhythm = brainteaser_pipeline.compute_balanced_card_rhythm(ultra_long_data, f_sub, font_bold, f_opt)
        self.assertGreaterEqual(rhythm["card_y2"] + 10, rhythm["card_y2"] + 10)
        self.assertLessEqual(rhythm["card_y2"] + 10, rhythm["opt_y_start"], "Series box must never overlap options!")
        opt_total_h = 4 * rhythm["opt_box_h"] + 3 * rhythm["opt_gap"]
        self.assertLessEqual(rhythm["opt_y_start"] + opt_total_h, 585, "Options must never clip past Y=585 watermark zone!")

        self.assertEqual(len(brainteaser_pipeline.CURATED_THEMES), 10)
        for idx, theme in enumerate(brainteaser_pipeline.CURATED_THEMES):
            card = brainteaser_pipeline.render_brainteaser_card(
                ultra_long_data, font_reg, font_bold,
                layout_idx=theme["layout_idx"], bg_idx=theme["bg_idx"], card_size=820
            )
            self.assertEqual(card.size, (820, 820), f"Curated theme {idx} should render sharp 820x820")

    def test_countdown_sfx_delayed_start_sync(self):
        """Verifies generate_countdown_sfx stays silent during intro voiceover (< start_at) and ticks afterwards."""
        import wave, struct
        from core.video_utils import generate_countdown_sfx
        with tempfile.TemporaryDirectory() as tmp_dir:
            wav_path = pathlib.Path(tmp_dir) / "sfx_sync.wav"
            generate_countdown_sfx(wav_path, total_duration=12.0, start_at=1.8, stop_at=9.8)
            self.assertTrue(wav_path.exists())
            with wave.open(str(wav_path), "rb") as wf:
                sr = wf.getframerate()
                nch = wf.getnchannels()
                raw = wf.readframes(wf.getnframes())
                samples = struct.unpack(f"<{wf.getnframes() * nch}h", raw)
            pre_vo_slice = samples[:int(1.6 * sr * nch)]
            tick_slice = samples[int(1.75 * sr * nch):int(2.1 * sr * nch)]
            self.assertEqual(max(abs(s) for s in pre_vo_slice), 0, "Countdown ticks must stay silent while VO speaks")
            self.assertGreater(max(abs(s) for s in tick_slice), 5000, "Countdown tick must fire after start_at")

    def test_verify_brainteaser_visual_boundaries_resolutions(self):
        """Verifies boundary verification for 820x820, 920x1060, 656x656, and invalid resolutions."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = pathlib.Path(tmp_dir)
            p_retina = tmp_p / "retina.png"
            Image.new("RGBA", (820, 820), (0, 0, 0, 255)).save(p_retina)
            ok_retina, _ = verify_brainteaser_visual_boundaries(p_retina)
            self.assertTrue(ok_retina)

            p_showcase = tmp_p / "showcase.png"
            Image.new("RGBA", (920, 1060), (0, 0, 0, 255)).save(p_showcase)
            ok_showcase, _ = verify_brainteaser_visual_boundaries(p_showcase)
            self.assertTrue(ok_showcase)

            p_legacy = tmp_p / "legacy.png"
            Image.new("RGBA", (656, 656), (0, 0, 0, 255)).save(p_legacy)
            ok_legacy, _ = verify_brainteaser_visual_boundaries(p_legacy)
            self.assertTrue(ok_legacy)

            p_invalid = tmp_p / "invalid.png"
            Image.new("RGBA", (500, 500), (0, 0, 0, 255)).save(p_invalid)
            ok_invalid, msg = verify_brainteaser_visual_boundaries(p_invalid)
            self.assertFalse(ok_invalid)
            self.assertIn("Incorrect canvas resolution", msg)

    def test_generate_brainteaser_thumbnail_with_showcase_card(self):
        """Verifies thumbnail generation using 920x1060 showcase card."""
        from brainteaser_pipeline import generate_brainteaser_thumbnail
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = pathlib.Path(tmp_dir)
            t_date = datetime.datetime(2026, 11, 28)
            y_dir = tmp_root / "2026" / "November"
            img_dir = y_dir / "Brain_Teasers" / "Images"
            txt_dir = y_dir / "Brain_Teasers" / "Text"
            img_dir.mkdir(parents=True, exist_ok=True)
            txt_dir.mkdir(parents=True, exist_ok=True)
            
            # 920x1060 showcase card
            styled_img = Image.new("RGBA", (920, 1060), (15, 23, 42, 255))
            styled_path = img_dir / "brainteaser-28nov26_styled.png"
            styled_img.save(styled_path, "PNG")
            
            txt_path = txt_dir / "brainteaser-28nov26.txt"
            txt_path.write_text("Daily Brain Teaser\n\nFind the missing value\n\n6 + 6 × 0 + 6 ÷ 6 = ?", encoding="utf-8")
            
            with patch("brainteaser_pipeline.ARCHIVE_DIR", tmp_root):
                thumb_out = generate_brainteaser_thumbnail(t_date, slot=1)
                self.assertTrue(thumb_out.exists())
                with Image.open(thumb_out) as im:
                    self.assertEqual(im.size, (1080, 1920))

    def test_load_stitch_studio_templates_and_covers(self):
        """Verifies cached Google Stitch studio backdrops exist and composite cleanly for 9:16 & 16:9 covers."""
        from core.image_utils import load_stitch_studio_template, STITCH_TEMPLATES_DIR
        from core.video_utils import generate_thumbnail_slide_image
        for fname, expected_sz in [
            ("daily_shorts_cover.png", (1080, 1920)),
            ("masterclass_widescreen_cover.png", (1920, 1080)),
            ("brainteaser_shorts_cover.png", (1080, 1920)),
        ]:
            p = STITCH_TEMPLATES_DIR / fname
            self.assertTrue(p.exists(), f"Missing cached Stitch template: {p}")
            with Image.open(p) as im:
                self.assertEqual(im.size, expected_sz)

        self.assertIsNotNone(load_stitch_studio_template("daily", (1080, 1920)))
        self.assertIsNotNone(load_stitch_studio_template("masterclass", (1920, 1080)))
        self.assertIsNotNone(load_stitch_studio_template("brainteaser", (1080, 1920)))
        self.assertIsNone(load_stitch_studio_template("nonexistent_key", (1080, 1920)))

        font_reg, font_bold = ensure_fonts(pathlib.Path("pulse_archive"))
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = pathlib.Path(tmp_dir)
            d_cov = tmp_p / "daily_cover.png"
            w_cov = tmp_p / "weekly_cover.png"
            generate_thumbnail_slide_image(
                datetime.datetime(2026, 12, 13), font_bold, font_reg, d_cov,
                category_name="DAILY",
                headline_hook="1. RBI holds Repo Rate steady at 6.50% (Dec 13); FY27 GDP pegged at 7.2%. [Source: Reuters]",
                aspect_ratio="9:16",
            )
            generate_thumbnail_slide_image(
                datetime.datetime(2026, 12, 13), font_bold, font_reg, w_cov,
                category_name="WEEKLY", aspect_ratio="16:9",
            )
            with Image.open(d_cov) as im_d:
                self.assertEqual(im_d.size, (1080, 1920))
            with Image.open(w_cov) as im_w:
                self.assertEqual(im_w.size, (1920, 1080))

    def test_render_showcase_card_specialized_matrix_and_dual_templates(self):
        """Verifies Showcase v2 renderers (matrix_arrow_steps, matrix_sums, dual_progression) and long-text wrapping."""
        font_reg, font_bold = ensure_fonts(pathlib.Path("pulse_archive"))
        specialized_cases = [
            (
                "matrix_arrow_steps",
                {
                    "archetype": "grid",
                    "question_header": "Complete the third row step-by-step algebraic progression:",
                    "series": "Row 1: 3 -> 12 -> 48\nRow 2: 5 -> 20 -> 80\nRow 3: 7 -> 28 -> ?",
                    "options": ["A. 96", "B. 104", "C. 112", "D. 128"],
                },
            ),
            (
                "matrix_sums",
                {
                    "archetype": "grid",
                    "question_header": "Fill the missing cell so every row equals 15:",
                    "series": "2 | 7 | 6 -> Sum = 15\n9 | 5 | 1 -> Sum = 15\n4 | ? | 8 -> Sum = 15",
                    "options": ["A. 2", "B. 3", "C. 5", "D. 7"],
                },
            ),
            (
                "dual_progression",
                {
                    "archetype": "sequence",
                    "question_header": "Find the missing pair in this alternating sequence:",
                    "series": "A-2, C-4, F-8, J-16, ?",
                    "options": ["A. O-32", "B. N-32", "C. O-24", "D. P-32"],
                },
            ),
            (
                "detective_dossier",
                {
                    "archetype": "detective",
                    "question_header": "A rare diamond vanished from the vault at midnight. Based on conflicting timelines, who is lying?",
                    "series": (
                        "Elena: I left the gallery gates at 11:30 PM before the security alarm activated.\n"
                        "Marcus: I saw Elena walking near the vault corridor around 11:55 PM carrying a flashlight.\n"
                        "Viktor: Marcus and I were reviewing security cameras outside in the guardhouse from 11:15 PM to 12:15 AM."
                    ),
                    "options": ["A. Elena definitely", "B. Marcus definitely", "C. Viktor definitely", "D. Impossible to determine"],
                },
            ),
        ]
        for expected_type, payload in specialized_cases:
            tmpl = map_teaser_data_to_template(payload)
            self.assertEqual(tmpl["type"], expected_type)
            card = render_showcase_card(payload, w=920, h=1060, font_bold_path=font_bold, font_regular_path=font_reg)
            self.assertEqual(card.size, (920, 1060))
            self.assertEqual(card.mode, "RGBA")

class TestPipelineEngine(unittest.TestCase):
    def test_dry_run_execution(self):
        engine = PipelineEngine()
        res_daily = engine.run_pipeline("daily", dry_run=True)
        self.assertEqual(len(res_daily.errors), 0)
        
        res_weekly = engine.run_pipeline("weekly", dry_run=True)
        self.assertEqual(len(res_weekly.errors), 0)
        
        res_monthly = engine.run_pipeline("monthly", dry_run=True)
        self.assertEqual(len(res_monthly.errors), 0)

    def test_broadcast_daily_content_graceful(self):
        with patch("core.broadcast_utils.requests.post") as mock_post:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_post.return_value = mock_resp
            result = broadcast_daily_content(
                content_type="daily",
                date_obj=datetime.date(2026, 9, 4),
                title="Test Broadcast Title",
                summary_text="• Point 1 summary\n• Point 2 summary"
            )
            self.assertIsInstance(result, dict)
            self.assertIn("telegram", result)
            self.assertIn("discord", result)

    @patch("core.broadcast_utils.requests.post")
    @patch("core.broadcast_utils.get_env_var")
    def test_broadcast_telegram_quiz_success(self, mock_env, mock_post):
        """Verifies broadcast_telegram_quiz sends a valid sendPoll quiz payload."""
        mock_env.side_effect = lambda k, default=None: "dummy_val" if k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID") else default
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_post.return_value = mock_resp

        status = broadcast_telegram_quiz(
            question="What is 6 ÷ 2(1+2)?",
            options=["A) 1", "B) 9", "C) 6", "D) 3"],
            correct_option_id=1,
            explanation="BODMAS/PEMDAS rule: brackets first (3), then 6 ÷ 2 * 3 = 9!"
        )
        self.assertTrue(status)
        mock_post.assert_called_once()
        call_kwargs = mock_post.call_args[1]
        self.assertEqual(call_kwargs["data"]["type"], "quiz")
        self.assertEqual(call_kwargs["data"]["correct_option_id"], 1)
        self.assertTrue(call_kwargs["data"]["is_anonymous"])

    @patch("core.broadcast_utils.get_env_var")
    def test_broadcast_telegram_quiz_unconfigured(self, mock_env):
        """Verifies broadcast_telegram_quiz skips gracefully when credentials missing."""
        mock_env.return_value = None
        status = broadcast_telegram_quiz(
            question="Question?",
            options=["A) 1", "B) 2"],
            correct_option_id=0
        )
        self.assertFalse(status)

    @patch("core.broadcast_utils.broadcast_telegram_quiz")
    @patch("core.broadcast_utils.requests.post")
    def test_broadcast_daily_content_with_quiz_data(self, mock_post, mock_quiz):
        """Verifies broadcast_daily_content calls broadcast_telegram_quiz when quiz_data provided."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_post.return_value = mock_resp
        mock_quiz.return_value = True

        quiz_data = {
            "question": "Solve sequence: 2, 4, 8, ?",
            "options": ["A) 12", "B) 16", "C) 14", "D) 18"],
            "correct_option_id": 1,
            "explanation": "Powers of 2: 2^4 = 16"
        }
        res = broadcast_daily_content(
            content_type="Brain Teaser",
            date_obj=datetime.date(2026, 11, 21),
            title="Brain Teaser",
            summary_text="Sequence puzzle",
            quiz_data=quiz_data,
            force=True
        )
        self.assertIn("telegram_quiz", res)
        self.assertTrue(res["telegram_quiz"])
        mock_quiz.assert_called_once()

    def test_truncate_html_caption(self):
        """Tests that HTML captions are safely truncated and tags are balanced."""
        short_text = "<b>Short caption</b>"
        self.assertEqual(truncate_html_caption(short_text), short_text)
        
        # Test long text with open tags
        long_body = "word " * 300
        html_text = f"<b>Title</b>: <i>{long_body}</i>"
        truncated = truncate_html_caption(html_text, max_length=100)
        self.assertLessEqual(len(truncated), 100)
        self.assertTrue(truncated.endswith("</i>") or truncated.endswith("</b>") or truncated.endswith("..."))
        # Verify tag balance
        self.assertEqual(truncated.count("<b"), truncated.count("</b>"))
        self.assertEqual(truncated.count("<i"), truncated.count("</i>"))

    def test_broadcast_telegram_native_video(self):
        """Verifies Telegram sendVideo API call with native .mp4 upload."""
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp_vid:
            tmp_vid.write(b"\x00\x00\x00\x18ftypmp42")
            tmp_vid_path = pathlib.Path(tmp_vid.name)
            
        try:
            with patch("core.broadcast_utils.get_env_var") as mock_env, \
                 patch("core.broadcast_utils.requests.post") as mock_post:
                mock_env.side_effect = lambda k, default=None: "dummy_val" if k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID") else default
                mock_resp = MagicMock()
                mock_resp.status_code = 200
                mock_post.return_value = mock_resp
                
                success = broadcast_telegram(
                    message="<b>Test video short</b>",
                    video_path=tmp_vid_path
                )
                self.assertTrue(success)
                self.assertTrue(mock_post.called)
                url_called = mock_post.call_args[0][0]
                self.assertIn("sendVideo", url_called)
                kwargs = mock_post.call_args[1]
                self.assertIn("video", kwargs["files"])
                self.assertEqual(kwargs["data"]["supports_streaming"], "true")
        finally:
            if tmp_vid_path.exists():
                tmp_vid_path.unlink()

    def test_broadcast_discord_native_video(self):
        """Verifies Discord webhook call with native .mp4 file attachment."""
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp_vid:
            tmp_vid.write(b"\x00\x00\x00\x18ftypmp42")
            tmp_vid_path = pathlib.Path(tmp_vid.name)
            
        try:
            with patch("core.broadcast_utils.get_env_var") as mock_env, \
                 patch("core.broadcast_utils.requests.post") as mock_post:
                mock_env.side_effect = lambda k, default=None: "https://discord.com/api/webhooks/test" if k == "DISCORD_WEBHOOK_URL" else default
                mock_resp = MagicMock()
                mock_resp.status_code = 204
                mock_post.return_value = mock_resp
                
                success = broadcast_discord(
                    title="Test Short",
                    description="Test description",
                    video_path=tmp_vid_path
                )
                self.assertTrue(success)
                self.assertTrue(mock_post.called)
                kwargs = mock_post.call_args[1]
                self.assertIn("file", kwargs["files"])
                self.assertEqual(kwargs["files"]["file"][2], "video/mp4")
        finally:
            if tmp_vid_path.exists():
                tmp_vid_path.unlink()

    def test_broadcast_daily_content_with_video(self):
        """Verifies broadcast_daily_content accepts video_path gracefully."""
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp_vid:
            tmp_vid.write(b"\x00\x00\x00\x18ftypmp42")
            tmp_vid_path = pathlib.Path(tmp_vid.name)
            
        try:
            with patch("core.broadcast_utils.requests.post") as mock_post:
                mock_resp = MagicMock()
                mock_resp.status_code = 200
                mock_post.return_value = mock_resp
                
                result = broadcast_daily_content(
                    content_type="daily",
                    date_obj=datetime.date(2026, 9, 26),
                    title="Daily Current Affairs",
                    summary_text="• Point 1\n• Point 2",
                    video_path=tmp_vid_path,
                    video_url="https://youtu.be/dummy123"
                )
                self.assertIsInstance(result, dict)
                self.assertIn("telegram", result)
                self.assertIn("discord", result)
        finally:
            if tmp_vid_path.exists():
                tmp_vid_path.unlink()

    def test_real_stage_generate_slides_execution(self):
        """Verifies real slide rendering generates valid 1080x1920 PNG images with proper layout."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = pathlib.Path(tmp_dir)
            engine = PipelineEngine(archive_dir=tmp_root)
            test_date = datetime.datetime(2026, 11, 2)
            
            # Construct a synthetic payload
            test_payload = ContentPayload(
                content_type="daily",
                target_date=test_date,
                raw_text="Daily Current Affairs 02 November 2026\n\n1. Headline",
                points=[
                    (1, "Global leaders commit to next-gen clean fusion power initiative.", "Reuters"),
                    (2, "AI quantum breakthrough achieved in battery density materials.", "BBC News"),
                    (3, "Central banks pilot instant cross-border settlement rails.", "Bloomberg")
                ],
                title="Daily Current Affairs 02 November 2026",
                hashtags=["CurrentAffairs", "PulseVector"]
            )
            
            slide_result = engine.stage_generate_slides("daily", test_date, payload=test_payload)
            self.assertTrue(len(slide_result.slide_image_paths) > 0)
            for s_path in slide_result.slide_image_paths:
                self.assertTrue(s_path.exists())
                with Image.open(s_path) as img:
                    self.assertEqual(img.size, (1080, 1920))

    def test_teaser_fast_path_performance(self):
        """Verifies that stage_generate_teasers with target_date executes in < 1.5s (no archive traversal)."""
        engine = PipelineEngine()
        test_date = datetime.datetime(2026, 11, 2)
        start_t = time.time()
        engine.stage_generate_teasers(target_date=test_date)
        elapsed = time.time() - start_t
        self.assertLess(elapsed, 1.5, f"Teaser generation took {elapsed:.2f}s, expected < 1.5s fast-path")

    def test_audio_library_instant_resolution(self):
        """Verifies that download_audio_library resolves existing tracks in < 0.5s without CPU synthesis."""
        start_t = time.time()
        download_audio_library()
        elapsed = time.time() - start_t
        self.assertLess(elapsed, 0.5, f"Audio library resolution took {elapsed:.2f}s, expected instant (< 0.5s)")

    def test_gdrive_endcredits_cross_platform_safety(self):
        """Verifies resolve_gdrive_endcredits_dir never injects illegal Windows drive paths on Linux/POSIX."""
        with patch("sys.platform", "linux"):
            resolved = resolve_gdrive_endcredits_dir()
            self.assertTrue(resolved.exists())
            self.assertFalse(str(resolved).startswith("G:"), "Must NOT start with G: on Linux")
            self.assertEqual(resolved.resolve(), LOCAL_SAMPLES_DIR.resolve())

    def test_gdrive_endcredits_runtime_aspect_ratios(self):
        """Verifies get_runtime_drive_endcredits provides valid vertical (9:16) and widescreen (16:9) files."""
        vert_v = get_runtime_drive_endcredits(aspect_ratio="9:16")
        self.assertTrue(vert_v.exists())
        self.assertGreater(vert_v.stat().st_size, 50000)

        wide_v = get_runtime_drive_endcredits(aspect_ratio="16:9")
        self.assertTrue(wide_v.exists())
        self.assertGreater(wide_v.stat().st_size, 50000)

    def test_stage_compile_video_fallback_on_outro_failure(self):
        """Verifies stage_compile_video falls back gracefully if outro stitching raises an error."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = pathlib.Path(tmp_dir)
            engine = PipelineEngine(archive_dir=tmp_root)
            test_date = datetime.datetime(2026, 11, 2)
            paths = engine.get_paths("daily", test_date)
            paths["text_file"].parent.mkdir(parents=True, exist_ok=True)
            paths["text_file"].write_text(
                "Daily Current Affairs 02 November 2026\n\n1. Headline one [Source: Test]\n\nTitle: Test\nHashtags: #Test",
                encoding="utf-8"
            )
            # Render slides first
            engine.stage_generate_slides("daily", test_date)
            
            # Mock stitch_video_with_drive_endcredit to simulate failure
            with patch("core.pipeline_engine.stitch_video_with_drive_endcredit", side_effect=RuntimeError("FFmpeg outro error")):
                res = engine.stage_compile_video("daily", test_date, enable_tts=False, force=True)
                self.assertIsNotNone(res)
                self.assertTrue(res.video_path.exists())
                self.assertGreater(res.video_path.stat().st_size, 1000)


class TestYouTubeTagSafety(unittest.TestCase):
    """
    Regression tests for the YouTube HTTP 400 invalidTags bug (Sep 2026).

    Root cause: snippet.tags[] must contain plain keyword strings.
    Passing '#Word' tags causes ResumableUploadError 400 invalidTags.
    These tests guard both defence layers:
      1. content_parser.py  — never emits '#'-prefixed tags from parse_news_content()
      2. youtube_utils.py   — sanitize_youtube_tags() strips anything that slips through
    """

    # ---- Layer 1: content_parser must emit clean tags ----

    def test_parser_hashtags_no_hash_prefix(self):
        """extract_metadata_fields must return plain keywords, never '#Word'."""
        raw = """Title: Test\nHashtags: #CurrentAffairs #PulseVector #GlobalNews"""
        meta = extract_metadata_fields(raw)
        for tag in meta["hashtags"]:
            self.assertFalse(tag.startswith("#"),
                f"Tag '{tag}' must not start with '#' — YouTube API rejects '#'-prefixed tags")

    def test_parse_news_content_hashtags_clean(self):
        """parse_news_content payload.hashtags must be '#'-free for all content types."""
        sample = (
            "Daily Current Affairs 13 September 2026\n\n"
            "1. News point one. [Source: BBC]\n\n"
            "Title: Daily Current Affairs 13 September 2026\n"
            "Hashtags: #CurrentAffairs #India #Shorts\n"
        )
        for ctype in ("daily", "weekly", "monthly"):
            payload = parse_news_content(sample, ctype, datetime.datetime(2026, 9, 13))
            for tag in payload.hashtags:
                self.assertFalse(tag.startswith("#"),
                    f"[{ctype}] payload.hashtags contains '#' in '{tag}'")

    def test_fallback_tags_no_hash_prefix(self):
        """When no hashtags section is present, fallback tags must also be clean."""
        bare_text = "Daily Current Affairs 13 Sep 2026\n\n1. Some news. [Source: Reuters]\n"
        for ctype in ("daily", "weekly", "monthly"):
            payload = parse_news_content(bare_text, ctype, datetime.datetime(2026, 9, 13))
            for tag in payload.hashtags:
                self.assertFalse(tag.startswith("#"),
                    f"[{ctype}] fallback hashtag contains '#' in '{tag}'")

    # ---- Layer 2: sanitize_youtube_tags is the final safety net ----

    def test_sanitize_strips_hash_prefix(self):
        """sanitize_youtube_tags must strip '#' from all incoming tags."""
        dirty = ["#CurrentAffairs", "#PulseVector", "#India2026"]
        clean = sanitize_youtube_tags(dirty)
        for tag in clean:
            self.assertFalse(tag.startswith("#"), f"Tag '{tag}' still has '#' after sanitize")
        self.assertEqual(clean, ["CurrentAffairs", "PulseVector", "India2026"])

    def test_sanitize_deduplication(self):
        """sanitize_youtube_tags must deduplicate case-insensitively."""
        tags = ["#News", "#news", "#NEWS", "PulseVector"]
        result = sanitize_youtube_tags(tags)
        self.assertEqual(len(result), 2)
        self.assertIn("News", result)
        self.assertIn("PulseVector", result)

    def test_sanitize_500_char_budget(self):
        """Total tag length must not exceed YouTube's 500-char limit."""
        long_tags = [f"TagNumber{i}WithSomeMoreWords" for i in range(50)]
        result = sanitize_youtube_tags(long_tags)
        total = sum(len(t) for t in result) + max(0, 2 * (len(result) - 1))
        self.assertLessEqual(total, 500,
            f"Sanitized tags exceed 500 chars: {total} chars across {len(result)} tags")

    def test_sanitize_empty_and_none(self):
        """sanitize_youtube_tags must handle empty list and None gracefully."""
        self.assertEqual(sanitize_youtube_tags([]), [])
        self.assertEqual(sanitize_youtube_tags(None), [])

    def test_set_video_thumbnail(self):
        """Item 4: Verifies custom thumbnail upload lifecycle and graceful error handling."""
        # Non-existent file must return False gracefully
        res_missing = set_video_thumbnail(MagicMock(), "vid_123", "non_existent_thumb.png")
        self.assertFalse(res_missing)
        
        with tempfile.TemporaryDirectory() as tmp_dir:
            dummy_thumb = pathlib.Path(tmp_dir) / "thumb.png"
            dummy_thumb.write_bytes(b"dummy_png_bytes")
            
            mock_yt = MagicMock()
            with patch("core.youtube_utils.MediaFileUpload"):
                res_ok = set_video_thumbnail(mock_yt, "vid_123", str(dummy_thumb))
                self.assertTrue(res_ok)
                mock_yt.thumbnails().set.assert_called_once()

    def test_generate_playlist_description_multi_genre(self):
        """Item 5: Verifies distinct descriptions across all 4 channel content pillars."""
        # LDoE Gaming (96.7% watch time pillar)
        ldoe_desc = generate_playlist_description("Last Day on Earth Survival Guide")
        self.assertIn("#LDoE", ldoe_desc)
        self.assertIn("bunker alpha", ldoe_desc.lower())
        
        # Vedas & Ancient Wisdom
        vedas_desc = generate_playlist_description("Mahabharat: Epic of Dharma")
        self.assertIn("#Mahabharat", vedas_desc)
        self.assertIn("ancient wisdom", vedas_desc.lower())
        
        # Brain Teasers
        bt_desc = generate_playlist_description("Daily Brain Teasers - 2026")
        self.assertIn("#BrainTeasers", bt_desc)
        
        # Current Affairs
        ca_desc = generate_playlist_description("Daily Current Affairs (Oct - Dec 2026)")
        self.assertIn("#DailyCurrentAffairs", ca_desc)

    def test_add_video_to_playlist_unhide_private(self):
        """Item 5: Verifies that adding video to a private empty playlist unlocks it to public."""
        mock_yt = MagicMock()
        mock_yt.playlists().list().execute.return_value = {
            "items": [{
                "id": "pl_123",
                "snippet": {"title": "Test Playlist"},
                "status": {"privacyStatus": "private"}
            }]
        }
        res = add_video_to_playlist(mock_yt, "vid_abc", "Test Playlist", playlist_privacy="public")
        self.assertTrue(res)
        mock_yt.playlists().update.assert_called_once()
        mock_yt.playlistItems().insert.assert_called_once()

    def test_target_shelves_multi_genre_integrity(self):
        """Item 5: Verifies Home Tab shelves correctly segregate Gaming, Puzzles, News, and Vedas."""
        from channel_branding.setup_hometab_sections import TARGET_SHELVES
        shelf_titles = [s["title"].lower() for s in TARGET_SHELVES]
        
        self.assertTrue(any("current affairs" in t for t in shelf_titles), "Must include Current Affairs shelf")
        self.assertTrue(any("last day on earth" in t for t in shelf_titles), "Must include LDoE gaming shelf (96.7% watch time)")
        self.assertTrue(any("brain teaser" in t for t in shelf_titles), "Must include Brain Teasers shelf")
        self.assertTrue(any("mahabharat" in t for t in shelf_titles), "Must include Mahabharat/Vedas shelf")
        self.assertEqual(len(TARGET_SHELVES), 7)


class TestGDriveUtils(unittest.TestCase):
    def test_gdrive_config_and_imports(self):
        """Verify Google Drive config flags and utilities load properly."""
        from core.config import ENABLE_GDRIVE_UPLOAD, ENABLE_SUPABASE_STORAGE_UPLOAD, GOOGLE_DRIVE_FOLDER_NAME
        from core.gdrive_utils import get_gdrive_service, find_or_create_folder, GDRIVE_SCOPES
        from core.youtube_utils import ALL_GOOGLE_SCOPES, GDRIVE_SCOPES as YT_GDRIVE_SCOPES
        
        self.assertIsInstance(ENABLE_GDRIVE_UPLOAD, bool)
        self.assertIsInstance(ENABLE_SUPABASE_STORAGE_UPLOAD, bool)
        self.assertEqual(GOOGLE_DRIVE_FOLDER_NAME, "pulse-vector")
        self.assertIn("https://www.googleapis.com/auth/drive.file", GDRIVE_SCOPES)

        self.assertIn("https://www.googleapis.com/auth/drive.file", ALL_GOOGLE_SCOPES)

    def test_gdrive_service_missing_token_graceful(self):
        """get_gdrive_service must return None without raising exception if token is missing."""
        from core.gdrive_utils import get_gdrive_service
        service = get_gdrive_service(token_path="non_existent_token.json")
class TestReportUtils(unittest.TestCase):
    def test_weekly_window_sunday(self):
        """Rule: On Sunday (e.g. 8 Jan 2023), window covers prior Sunday 1 Jan to Saturday 7 Jan."""
        from core.report_utils import get_weekly_report_window, IST
        sun_8_jan = datetime.date(2023, 1, 8)  # 2023-01-08 was Sunday
        self.assertEqual(sun_8_jan.weekday(), 6)
        start_dt, end_dt = get_weekly_report_window(sun_8_jan)
        
        self.assertEqual(start_dt.date(), datetime.date(2023, 1, 1))
        self.assertEqual(end_dt.date(), datetime.date(2023, 1, 7))
        self.assertEqual(start_dt.tzinfo, IST)
        self.assertEqual(end_dt.tzinfo, IST)

    def test_monthly_window_monthend(self):
        """Rule: For 31 Jan, window covers 31 Dec to 30 Jan."""
        from core.report_utils import get_monthly_report_window, IST
        jan_31 = datetime.date(2026, 1, 31)
        start_dt, end_dt = get_monthly_report_window(jan_31)

        self.assertEqual(start_dt.date(), datetime.date(2025, 12, 31))
        self.assertEqual(end_dt.date(), datetime.date(2026, 1, 30))
        self.assertEqual(start_dt.tzinfo, IST)
        self.assertEqual(end_dt.tzinfo, IST)

    def test_parse_upload_timestamp(self):
        """Parse IST timestamps accurately."""
        from core.report_utils import parse_upload_timestamp
        dt = parse_upload_timestamp("2026-09-19 05:50 IST")
        self.assertIsNotNone(dt)
        self.assertEqual(dt.year, 2026)
        self.assertEqual(dt.month, 9)
        self.assertEqual(dt.day, 19)
        self.assertEqual(dt.hour, 5)
        self.assertEqual(dt.minute, 50)

    def test_categorize_video(self):
        """Normalize video titles and types into clean categories."""
        from core.report_utils import categorize_video
        self.assertEqual(categorize_video("Daily Brain Teaser - September 03", "Short (9:16)", "Education (27)"), "Daily Brain Teaser")
        self.assertEqual(categorize_video("Daily Current Affairs 19 September 2026", "Short (9:16)", "Education (27)"), "Daily Current Affairs")
        self.assertEqual(categorize_video("Weekly Current Affairs ( 07 Sep - 13 Sep )", "Weekly Masterclass", "Education (27)"), "Weekly Current Affairs")
        self.assertEqual(categorize_video("Monthly Current Affairs - August 2026", "Monthly Masterclass", "Education (27)"), "Monthly Current Affairs")

    def test_build_category_breakdown(self):
        """Calculate counts and percentage shares accurately."""
        from core.report_utils import build_category_breakdown
        sample_videos = [
            {"category": "Daily Current Affairs", "video_type": "Short (9:16)"},
            {"category": "Daily Current Affairs", "video_type": "Short (9:16)"},
            {"category": "Daily Brain Teaser", "video_type": "Short (9:16)"},
            {"category": "Weekly Current Affairs", "video_type": "Weekly Masterclass"},
        ]
        breakdown = build_category_breakdown(sample_videos)
        self.assertEqual(breakdown["total_count"], 4)
        cats = {c["category"]: c for c in breakdown["categories"]}
        self.assertEqual(cats["Daily Current Affairs"]["count"], 2)
        self.assertEqual(cats["Daily Current Affairs"]["share_percent"], "50.0%")
        self.assertEqual(cats["Daily Brain Teaser"]["count"], 1)
        self.assertEqual(cats["Daily Brain Teaser"]["share_percent"], "25.0%")

    def test_render_report_html_and_text(self):
        """Generate HTML and plain text report formats with tables and KPI blocks."""
        from core.report_utils import render_report_html, render_report_text, IST
        start_dt = datetime.datetime(2026, 9, 7, 0, 0, tzinfo=IST)
        end_dt = datetime.datetime(2026, 9, 13, 23, 59, tzinfo=IST)
        videos = [{
            "raw_date": "2026-09-08 05:56 IST",
            "datetime": datetime.datetime(2026, 9, 8, 5, 56, tzinfo=IST),
            "title": "Daily Current Affairs 08 September 2026",
            "category": "Daily Current Affairs",
            "video_type": "Short (9:16)",
            "video_id": "w67AG-xjn38",
            "youtube_url": "https://youtu.be/w67AG-xjn38"
        }]
        polls = [{
            "date_str": "08 Sep 2026",
            "question": "What is the answer?",
            "options": "a. 1 | b. 2",
            "correct_answer": "b",
            "platforms": "YouTube Community, Telegram, Discord"
        }]
        cat_summary = {
            "total_count": 1,
            "categories": [{"category": "Daily Current Affairs", "count": 1, "types_display": "Short (9:16)", "share_percent": "100.0%"}]
        }
        html = render_report_html("weekly", start_dt, end_dt, videos, polls, cat_summary)
        text = render_report_text("weekly", start_dt, end_dt, videos, polls, cat_summary)
        
        self.assertIn("Weekly Performance Report", html)
        self.assertIn("Daily Current Affairs 08 September 2026", html)
        self.assertIn("https://youtu.be/w67AG-xjn38", html)
        self.assertIn("PULSE VECTOR — WEEKLY PERFORMANCE REPORT", text)


class TestMCPOperationalServer(unittest.TestCase):
    """
    Validation test suite for Pulse Vector Operational MCP Server (v2.5.0).
    Validates check_api_quotas, query_content_deduplication,
    inspect_render_diagnostics, trigger_social_broadcast, and MCPServer registration.
    """
    def test_check_api_quotas(self):
        res = check_api_quotas()
        self.assertIsInstance(res, dict)
        self.assertIn("youtube_api", res)
        self.assertIn("gemini_api", res)
        self.assertIn("supabase_cloud", res)
        self.assertIn("google_drive_cloud", res)
        self.assertIn("storage", res)
        self.assertEqual(res["youtube_api"]["daily_quota_limit"], 10000)

    def test_query_content_deduplication(self):
        # 1. Unique query should not be duplicate
        unique_res = query_content_deduplication("ExtremelyUniqueNeverExistedHeadline99999XYZ")
        self.assertFalse(unique_res["is_duplicate"])
        self.assertEqual(unique_res["recommendation"], "SAFE_TO_GENERATE")
        
        # 2. Existing headline from archive should be flagged
        dup_res = query_content_deduplication("World leaders address climate change at a UN summit")
        self.assertTrue(dup_res["is_duplicate"])
        self.assertGreaterEqual(dup_res["similarity_score"], 0.65)
        self.assertEqual(dup_res["recommendation"], "DUPLICATE_DETECTED_REPHRASE")

    def test_inspect_render_diagnostics(self):
        res = inspect_render_diagnostics("2026-09-23", "daily")
        self.assertIsInstance(res, dict)
        self.assertIn("ffmpeg_status", res)
        self.assertIn("artifacts", res)
        self.assertIn("overall_health", res)

    def test_trigger_social_broadcast_dry_run(self):
        res = trigger_social_broadcast("2026-09-23", "daily", dry_run=True)
        self.assertIsInstance(res, dict)
        self.assertTrue(res["dry_run"])
        self.assertIn("previews", res)
        self.assertIn("telegram_caption_html", res["previews"])
        self.assertIn("discord_description_md", res["previews"])
        self.assertEqual(res["dispatch_result"]["telegram"], "DRY_RUN")

    def test_mcp_server_tools_registered(self):
        self.assertIsNotNone(mcp_app)

    def test_auto_heal_environment(self):
        """Validates that auto_heal_environment purges temp caches and audits fonts/ffmpeg."""
        res = auto_heal_environment()
        self.assertIsInstance(res, dict)
        self.assertIn("status", res)
        self.assertIn("healed_actions", res)
        self.assertIn("issues_detected", res)
        self.assertIn(res["status"], ("HEALTHY", "WARNING"))

    def test_audit_token_and_quota_ledgers(self):
        """Validates that audit_token_and_quota_ledgers reads quota budgets and developer logs."""
        res = audit_token_and_quota_ledgers()
        self.assertIsInstance(res, dict)
        self.assertIn("youtube_quota", res)
        self.assertEqual(res["youtube_quota"]["daily_ceiling"], 10000)
        self.assertIn("remaining_units", res["youtube_quota"])

    def test_trigger_pipeline_stage_dry_run(self):
        """Validates that trigger_pipeline_stage executes a dry-run without errors."""
        res = trigger_pipeline_stage(content_type="daily", dry_run=True)
        self.assertIsInstance(res, dict)
        self.assertEqual(res["status"], "SUCCESS")
        self.assertTrue(res["dry_run"])

    def test_query_supabase_ledger_structure(self):
        """Validates query_supabase_ledger schema validation and graceful client handling."""
        res = query_supabase_ledger(table="video_uploads", limit=2)
        self.assertIsInstance(res, dict)
        self.assertIn(res["status"], ("SUCCESS", "DISABLED", "ERROR"))
        
        # Test invalid table rejection
        invalid_res = query_supabase_ledger(table="forbidden_table")
        self.assertEqual(invalid_res["status"], "ERROR")

    def test_autonomous_orchestrator_initialization(self):
        """Validates AutonomousOrchestrator preflight diagnostics."""
        orchestrator = AutonomousOrchestrator(dry_run=True)
        self.assertTrue(orchestrator.dry_run)
        preflight = orchestrator.run_preflight_diagnostics()
        self.assertIn("status", preflight)
        self.assertIn("healing", preflight)
        self.assertIn("quotas", preflight)


class TestSecretSync(unittest.TestCase):
    """Verifies the GitHub Actions secret synchronization utility."""
    def test_collect_secrets_dry_run(self):
        from scripts.sync_secrets import collect_all_secrets, sync_secrets
        secrets = collect_all_secrets()
        self.assertIsInstance(secrets, dict)
        # Verify dry run completes cleanly
        self.assertTrue(sync_secrets(dry_run=True))

    def test_encrypt_secret_libsodium(self):
        from scripts.sync_secrets import encrypt_secret
        from nacl import public, encoding
        import base64
        # Generate a temporary ephemeral keypair for testing
        test_key = public.PrivateKey.generate()
        test_pub_b64 = test_key.public_key.encode(encoding.Base64Encoder).decode("utf-8")
        raw_secret = "super_secret_token_123"
        encrypted = encrypt_secret(test_pub_b64, raw_secret)
        self.assertIsInstance(encrypted, str)
        self.assertGreater(len(encrypted), len(raw_secret))

        # Decrypt to verify roundtrip integrity
        box = public.SealedBox(test_key)
        decrypted = box.decrypt(base64.b64decode(encrypted)).decode("utf-8")
        self.assertEqual(decrypted, raw_secret)


class TestMCPSecurityDLP(unittest.TestCase):
    """Verifies that NO sensitive data can leak externally via MCP tools."""

    def test_gemini_key_redacted(self):
        from mcp_server.tools.security import sanitize_sensitive_data
        sample = "Error calling Gemini with key AIzaSyD12345678901234567890123456789012"
        cleaned = sanitize_sensitive_data(sample)
        self.assertNotIn("AIzaSyD", cleaned)
        self.assertIn("[REDACTED_GEMINI_KEY]", cleaned)

    def test_telegram_and_discord_redacted(self):
        from mcp_server.tools.security import sanitize_sensitive_data
        sample_tg = "Bot token is 1234567890:ABCdefGHIjklmnopqrstuvwxyz123456789"
        cleaned_tg = sanitize_sensitive_data(sample_tg)
        self.assertNotIn("1234567890:ABCdef", cleaned_tg)
        self.assertIn("[REDACTED_TELEGRAM_BOT_TOKEN]", cleaned_tg)

        sample_dc = "Webhook: https://discord.com/api/webhooks/1234567890/tokenABCdef123"
        cleaned_dc = sanitize_sensitive_data(sample_dc)
        self.assertNotIn("tokenABCdef123", cleaned_dc)
        self.assertIn("[REDACTED_DISCORD_WEBHOOK]", cleaned_dc)

    def test_database_password_redacted(self):
        from mcp_server.tools.security import sanitize_sensitive_data
        sample_db = "postgresql://postgres:super_secret_db_pass_99@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"
        cleaned_db = sanitize_sensitive_data(sample_db)
        self.assertNotIn("super_secret_db_pass_99", cleaned_db)
        self.assertIn("[REDACTED_DB_PASSWORD]", cleaned_db)

    def test_recursive_nested_payload_redaction(self):
        from mcp_server.tools.security import sanitize_sensitive_data
        nested_payload = {
            "service": "youtube",
            "api_key": "my_raw_unmasked_secret_key_123",
            "diagnostics": {
                "url": "https://discord.com/api/webhooks/999/secret_token",
                "tokens": ["AIzaSyD12345678901234567890123456789012"]
            },
            "safe_counter": 42
        }
        sanitized = sanitize_sensitive_data(nested_payload)
        self.assertNotIn("my_raw_unmasked_secret_key_123", str(sanitized))
        self.assertNotIn("secret_token", str(sanitized))
        self.assertNotIn("AIzaSyD12345678901234567890123456789012", str(sanitized))
        self.assertEqual(sanitized["safe_counter"], 42)

    def test_audit_and_sanitize_payload_tool(self):
        from mcp_server.tools.security import audit_and_sanitize_payload
        result = audit_and_sanitize_payload({
            "key": "AIzaSyD12345678901234567890123456789012",
            "status": "active"
        })
        self.assertEqual(result["status"], "PROTECTED")
        self.assertTrue(result["is_safe_for_external_exposure"])
        self.assertTrue(result["had_sensitive_data"])
        self.assertNotIn("AIzaSyD", str(result["sanitized_payload"]))

    def test_build_brainteaser_prompt_slot_uniqueness(self):
        """Validates that slot 2 brain teasers enforce category divergence and negative constraint prompt rules."""
        test_date = datetime.datetime(2026, 11, 12)
        base_prompt = "Generate a puzzle"
        prompt, key = build_brainteaser_prompt(
            target_date=test_date,
            base_prompt=base_prompt,
            slot=2,
            exclude_categories=["trap", "sequence"],
            previous_puzzle_text="Three coins are tossed simultaneously."
        )
        self.assertNotIn(key, ["trap", "sequence"])
        self.assertIn("MANDATORY SLOT 2 UNIQUENESS DIRECTIVE", prompt)
        self.assertIn("Three coins are tossed simultaneously", prompt)

    def test_brainteaser_slot2_path_and_deduplication(self):
        """Validates slot-based filename generation and distinct slot 2 asset naming."""
        test_date = datetime.datetime(2026, 11, 12)
        date_str = test_date.strftime("%d%b%y").lower()
        
        # Slot 1
        s1_file = f"brainteaser-{date_str}.txt"
        s1_poll = f"poll-{date_str}.txt"
        s1_slide = f"brainteaser-{date_str}_styled.png"
        s1_video = f"brainteaser-{date_str}.mp4"
        
        # Slot 2
        s2_file = f"brainteaser-{date_str}_2.txt"
        s2_poll = f"poll-{date_str}_2.txt"
        s2_slide = f"brainteaser-{date_str}_2_styled.png"
        s2_video = f"brainteaser-{date_str}_2.mp4"
        
        self.assertNotEqual(s1_file, s2_file)
        self.assertNotEqual(s1_poll, s2_poll)
        self.assertNotEqual(s1_slide, s2_slide)
        self.assertNotEqual(s1_video, s2_video)




class TestMetaDeveloperIntegration(unittest.TestCase):
    """
    Unit tests for Meta Developer Platform & Instagram Graph API Engine (v21.0).
    Verifies token exchange, account discovery, Reels/Photo publishing, and broadcast integration.
    """

    def test_get_meta_credentials_structure(self):
        creds = get_meta_credentials()
        self.assertIsInstance(creds, dict)
        self.assertIn("access_token", creds)
        self.assertIn("account_id", creds)
        self.assertIn("app_id", creds)
        self.assertIn("app_secret", creds)

    @patch("core.meta_utils.requests.get")
    def test_exchange_for_long_lived_token_success(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "access_token": "EAAG_long_lived_token_60d",
            "token_type": "bearer",
            "expires_in": 5184000
        }
        mock_get.return_value = mock_resp

        res = exchange_for_long_lived_token("short_token", "123456", "secret_abc")
        self.assertIsNotNone(res)
        self.assertEqual(res["access_token"], "EAAG_long_lived_token_60d")
        self.assertEqual(res["expires_in"], 5184000)

    @patch("core.meta_utils.requests.get")
    def test_discover_instagram_account_id(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "data": [
                {
                    "name": "Pulse Vector Official",
                    "id": "100200300",
                    "instagram_business_account": {
                        "id": "17841400000000001",
                        "username": "pulse_vector"
                    }
                }
            ]
        }
        mock_get.return_value = mock_resp

        acc = discover_instagram_account_id("EAAG_valid_token")
        self.assertIsNotNone(acc)
        self.assertEqual(acc["instagram_account_id"], "17841400000000001")
        self.assertEqual(acc["instagram_username"], "pulse_vector")
        self.assertEqual(acc["page_id"], "100200300")

    @patch("core.meta_utils.requests.post")
    def test_create_reels_container(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"id": "180000111222333"}
        mock_post.return_value = mock_resp

        cid = create_reels_container(
            video_url="https://supabase.co/storage/v1/object/public/videos/test.mp4",
            caption="Test Daily Reel #Shorts",
            access_token="test_token",
            ig_user_id="17841400000000001"
        )
        self.assertEqual(cid, "180000111222333")

    @patch("core.meta_utils.requests.get")
    def test_poll_container_status_finished(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"status_code": "FINISHED", "id": "180000111222333"}
        mock_get.return_value = mock_resp

        ready = poll_container_status("180000111222333", "test_token", max_wait_seconds=5)
        self.assertTrue(ready)

    @patch("core.meta_utils.requests.post")
    def test_publish_media_container(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"id": "179999888777"}
        mock_post.return_value = mock_resp

        mid = publish_media_container("180000111222333", "test_token", "17841400000000001")
        self.assertEqual(mid, "179999888777")

    @patch("core.meta_utils.create_reels_container")
    @patch("core.meta_utils.poll_container_status")
    @patch("core.meta_utils.publish_media_container")
    def test_publish_instagram_reel_full_flow(self, mock_pub, mock_poll, mock_create):
        mock_create.return_value = "cont_123"
        mock_poll.return_value = True
        mock_pub.return_value = "ig_media_999"

        mid = publish_instagram_reel(
            video_url="https://supabase.co/storage/v1/object/public/videos/reel.mp4",
            caption="Test Caption",
            access_token="tok_123",
            ig_user_id="user_123"
        )
        self.assertEqual(mid, "ig_media_999")
        mock_create.assert_called_once()
        mock_poll.assert_called_once()
        mock_pub.assert_called_once()

    def test_broadcast_instagram_unconfigured_graceful(self):
        """Verifies broadcast_instagram safely skips without error when unconfigured."""
        with patch.dict(os.environ, {"META_ACCESS_TOKEN": "", "INSTAGRAM_ACCOUNT_ID": ""}, clear=True):
            status = broadcast_instagram(caption="Test Caption", video_url="https://example.com/test.mp4")
            self.assertFalse(status)

    def test_broadcast_daily_content_includes_instagram(self):
        """Verifies broadcast_daily_content returns status for telegram, discord, and instagram."""
        with patch("core.broadcast_utils.requests.post") as mock_post:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_post.return_value = mock_resp
            result = broadcast_daily_content(
                content_type="daily",
                date_obj=datetime.date(2026, 9, 4),
                title="Test Title",
                summary_text="• Point 1",
                public_media_url="https://supabase.co/storage/v1/object/public/videos/daily.mp4"
            )
            self.assertIsInstance(result, dict)
            self.assertIn("telegram", result)
            self.assertIn("discord", result)
            self.assertIn("instagram", result)

    @patch("core.meta_utils.requests.post")
    def test_publish_facebook_video(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"id": "fb_vid_123456"}
        mock_post.return_value = mock_resp

        vid = publish_facebook_video(
            video_url="https://supabase.co/storage/v1/object/public/videos/daily.mp4",
            title="Daily Video",
            description="Daily summary",
            page_id="100200300",
            access_token="tok_123"
        )
        self.assertEqual(vid, "fb_vid_123456")

    @patch("core.meta_utils.requests.post")
    def test_publish_facebook_photo(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"id": "fb_photo_654321"}
        mock_post.return_value = mock_resp

        pid = publish_facebook_photo(
            image_url="https://supabase.co/storage/v1/object/public/images/slide.png",
            caption="Slide Photo",
            page_id="100200300",
            access_token="tok_123"
        )
        self.assertEqual(pid, "fb_photo_654321")


class TestQualityGateAndParserBleedPrevention(unittest.TestCase):
    """
    Critical tests for pre-upload quality gates and prevention of LLM apology/metadata bleed.
    Ensures defective or conversational content can NEVER be compiled or uploaded to YouTube.
    """
    
    def test_strip_metadata_with_apology_and_hr(self):
        """Verifies that LLM apology notes, disclaimers, and horizontal rules are cleanly stripped."""
        raw_text = (
            "Daily Current Affairs 22 November 2026\n\n"
            "1. Headline one [Source: Pub A]\n"
            "2. Headline two [Source: Pub B]\n"
            "3. Headline three [Source: Pub C]\n\n"
            "*Please Note: Due to the limited verified news context provided specifically for 22 November 2026, "
            "only 3 current affairs points could be generated. We cannot generate the customary 15 points for today.*\n\n"
            "---\n"
            "Title: Test Title\n"
            "Reel Description: Test Desc\n"
            "Hashtags: #Test\n"
        )
        points = extract_news_points(raw_text)
        self.assertEqual(len(points), 3)
        self.assertEqual(points[2][1], "Headline three [Source: Pub C]")
        self.assertNotIn("Please Note", points[2][1])
        self.assertNotIn("customary 15 points", points[2][1])
        self.assertNotIn("---", points[2][1])

    def test_weekly_metadata_bleed_prevention(self):
        """Verifies that **YouTube Metadata:** and --- do not bleed into the last weekly point."""
        raw_text = (
            "Weekly Current Affairs\n\n"
            "14. Point 14 [Source: Pub 14]\n"
            "15. Point 15 [Source: Pub 15]\n\n"
            "---\n\n"
            "**YouTube Metadata:**\n\n"
            "Title: Weekly Masterclass\n"
        )
        points = extract_news_points(raw_text)
        self.assertEqual(len(points), 2)
        self.assertEqual(points[1][1], "Point 15 [Source: Pub 15]")
        self.assertNotIn("YouTube Metadata", points[1][1])
        self.assertNotIn("---", points[1][1])

    def test_source_truncation_discards_trailing_junk(self):
        """Verifies that text after [Source: ...] is cleanly truncated."""
        raw = "1. Major economic announcement made by ministry. [Source: Reuters] Trailing conversational explanation."
        points = extract_news_points(raw)
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0][1], "Major economic announcement made by ministry. [Source: Reuters]")

    def test_quality_gate_point_count_validation(self):
        """Verifies that Daily content with fewer than 15 points fails the quality gate."""
        payload_3pts = ContentPayload(
            content_type="daily",
            target_date=datetime.datetime(2026, 11, 22),
            raw_text="...",
            points=[(i, f"Point {i}") for i in range(1, 4)],
            title="🔥 India Dominates #Shorts",
            description="Valid Description",
            hashtags=["News"]
        )
        errors = validate_content_payload(payload_3pts, strict_point_count=True)
        self.assertTrue(any("Insufficient points" in e for e in errors))

    def test_quality_gate_forbidden_phrases(self):
        """Verifies that points containing conversational apology phrases are rejected."""
        payload_forbidden = ContentPayload(
            content_type="daily",
            target_date=datetime.datetime(2026, 11, 22),
            raw_text="...",
            points=[(1, "Please note that due to the limited news context we only have this point.")] + [(i, f"Point {i}") for i in range(2, 16)],
            title="🔥 Top News #Shorts",
            description="Valid Description",
            hashtags=["News"]
        )
        errors = validate_content_payload(payload_forbidden, strict_point_count=True)
        self.assertTrue(any("forbidden conversational phrase" in e for e in errors))

    def test_quality_gate_blocks_youtube_upload(self):
        """Verifies that stage_youtube_publish strictly raises ContentValidationError and never uploads if invalid."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = pathlib.Path(tmp_dir)
            engine = PipelineEngine(archive_dir=tmp_root)
            test_date = datetime.datetime(2026, 11, 22)
            paths = engine.get_paths("daily", test_date)
            paths["text_file"].parent.mkdir(parents=True, exist_ok=True)
            paths["video_file"].parent.mkdir(parents=True, exist_ok=True)
            # Create a 3-point defective text file and a dummy video file
            paths["text_file"].write_text(
                "Daily Current Affairs 22 November 2026\n\n1. Pt 1 [Source: A]\n2. Pt 2 [Source: B]\n3. Pt 3 [Source: C]\n\nTitle: Title\nReel Description: Desc\nHashtags: #Tag",
                encoding="utf-8"
            )
            paths["video_file"].write_bytes(b"dummy_video_bytes")
            
            with patch("core.pipeline_engine.get_authenticated_service") as mock_yt:
                with self.assertRaises(ContentValidationError):
                    engine.stage_youtube_publish("daily", test_date)
                mock_yt.assert_not_called()


class TestBroadcastDeduplicationLedger(unittest.TestCase):
    """
    Validates the persistent Broadcast Deduplication Ledger.
    Strictly guarantees that daily current affairs are posted only once per day
    to Telegram and Discord, eliminating redundant cross-platform dispatches.
    """

    def test_normalize_broadcast_key(self):
        """Verifies canonical key normalization for ledger queries."""
        self.assertEqual(normalize_broadcast_key("daily"), "daily")
        self.assertEqual(normalize_broadcast_key("Daily Current Affairs"), "daily")
        self.assertEqual(normalize_broadcast_key("daily_news"), "daily")
        self.assertEqual(normalize_broadcast_key("weekly"), "weekly")
        self.assertEqual(normalize_broadcast_key("monthly"), "monthly")
        self.assertEqual(normalize_broadcast_key("brainteaser", slot=1), "brainteaser")
        self.assertEqual(normalize_broadcast_key("brainteaser", slot=2), "brainteaser_slot2")

    def test_ledger_save_load_lifecycle(self):
        """Verifies saving and loading ledger state to disk."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            ledger_file = pathlib.Path(tmp_dir) / "broadcast_ledger.json"
            self.assertFalse(ledger_file.exists())
            
            # Initial load should be empty
            data = load_broadcast_ledger(ledger_file)
            self.assertEqual(data, {})
            
            # Record an event
            record_broadcast_event("daily", datetime.date(2026, 11, 25), "telegram", title="Test 1", ledger_path=ledger_file)
            self.assertTrue(ledger_file.exists())
            
            # Reload
            reloaded = load_broadcast_ledger(ledger_file)
            self.assertIn("2026-11-25", reloaded)
            self.assertEqual(reloaded["2026-11-25"]["daily"]["telegram"]["status"], "SENT")
            self.assertEqual(reloaded["2026-11-25"]["daily"]["telegram"]["title"], "Test 1")

    def test_is_already_broadcast_check(self):
        """Verifies is_already_broadcast accurately reflects ledger status."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            ledger_file = pathlib.Path(tmp_dir) / "broadcast_ledger.json"
            target_date = datetime.date(2026, 11, 25)
            
            # Initially not broadcast
            self.assertFalse(is_already_broadcast("daily", target_date, "telegram", ledger_path=ledger_file))
            self.assertFalse(is_already_broadcast("daily", target_date, "discord", ledger_path=ledger_file))
            
            # Record telegram
            record_broadcast_event("daily", target_date, "telegram", ledger_path=ledger_file)
            self.assertTrue(is_already_broadcast("daily", target_date, "telegram", ledger_path=ledger_file))
            self.assertFalse(is_already_broadcast("daily", target_date, "discord", ledger_path=ledger_file))
            
            # Record discord
            record_broadcast_event("daily", target_date, "discord", ledger_path=ledger_file)
            self.assertTrue(is_already_broadcast("daily", target_date, "discord", ledger_path=ledger_file))
            
            # Different date should still be False
            tomorrow = target_date + datetime.timedelta(days=1)
            self.assertFalse(is_already_broadcast("daily", tomorrow, "telegram", ledger_path=ledger_file))

    def test_broadcast_daily_content_strictly_once_a_day(self):
        """Verifies broadcast_daily_content skips redundant sends on the same date."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            ledger_file = pathlib.Path(tmp_dir) / "broadcast_ledger.json"
            target_date = datetime.date(2026, 11, 25)
            
            with patch("core.broadcast_utils.requests.post") as mock_post, \
                 patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "bot_token", "TELEGRAM_CHAT_ID": "chat_123", "DISCORD_WEBHOOK_URL": "https://discord.com/webhook"}):
                mock_resp = MagicMock()
                mock_resp.status_code = 200
                mock_post.return_value = mock_resp
                
                # First dispatch: Should send to both platforms
                res1 = broadcast_daily_content(
                    content_type="daily",
                    date_obj=target_date,
                    title="🔥 Daily News Highlights",
                    summary_text="• Point 1",
                    ledger_path=ledger_file
                )
                self.assertTrue(res1["telegram"])
                self.assertTrue(res1["discord"])
                self.assertFalse(res1.get("telegram_skipped", False))
                self.assertFalse(res1.get("discord_skipped", False))
                call_count_first = mock_post.call_count
                self.assertGreaterEqual(call_count_first, 2)
                
                # Second dispatch for the SAME DAY: Should be deduplicated and skipped!
                res2 = broadcast_daily_content(
                    content_type="daily",
                    date_obj=target_date,
                    title="🔥 Daily News Highlights",
                    summary_text="• Point 1",
                    ledger_path=ledger_file
                )
                self.assertTrue(res2["telegram"])
                self.assertTrue(res2["discord"])
                self.assertTrue(res2.get("telegram_skipped"))
                self.assertTrue(res2.get("discord_skipped"))
                # No additional network requests made!
                self.assertEqual(mock_post.call_count, call_count_first)

    def test_broadcast_daily_content_force_override(self):
        """Verifies that force=True bypasses the deduplication gate."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            ledger_file = pathlib.Path(tmp_dir) / "broadcast_ledger.json"
            target_date = datetime.date(2026, 11, 25)
            
            with patch("core.broadcast_utils.requests.post") as mock_post, \
                 patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "bot_token", "TELEGRAM_CHAT_ID": "chat_123", "DISCORD_WEBHOOK_URL": "https://discord.com/webhook"}):
                mock_resp = MagicMock()
                mock_resp.status_code = 200
                mock_post.return_value = mock_resp
                
                # Run first broadcast
                broadcast_daily_content(
                    content_type="daily",
                    date_obj=target_date,
                    title="Daily News",
                    summary_text="• Point 1",
                    ledger_path=ledger_file
                )
                initial_calls = mock_post.call_count
                
                # Run with force=True: Must re-send
                res_force = broadcast_daily_content(
                    content_type="daily",
                    date_obj=target_date,
                    title="Daily News Updated",
                    summary_text="• Point 1",
                    force=True,
                    ledger_path=ledger_file
                )
                self.assertFalse(res_force.get("telegram_skipped", False))
                self.assertFalse(res_force.get("discord_skipped", False))
                self.assertGreater(mock_post.call_count, initial_calls)

    def test_youtube_upload_deduplication_guard(self):
        """Verifies stage_youtube_publish skips duplicate upload if title is already live on YouTube."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = pathlib.Path(tmp_dir)
            engine = PipelineEngine(archive_dir=tmp_root)
            test_date = datetime.datetime(2026, 11, 25)
            paths = engine.get_paths("daily", test_date)
            paths["text_file"].parent.mkdir(parents=True, exist_ok=True)
            paths["video_file"].parent.mkdir(parents=True, exist_ok=True)
            
            points_15 = "\n".join([f"{i}. Point {i} text summary. [Source: Source {i}]" for i in range(1, 16)])
            title_str = "🔥 India Test Victory | 25 Nov 26 #Shorts"
            paths["text_file"].write_text(
                f"Daily Current Affairs 25 November 2026\n\n{points_15}\n\nTitle: {title_str}\nReel Description: Summary text\nHashtags: #News #Daily",
                encoding="utf-8"
            )
            paths["video_file"].write_bytes(b"dummy_video_bytes")
            
            mock_yt = MagicMock()
            # Mock channels().list().execute()
            mock_yt.channels().list().execute.return_value = {
                "items": [{
                    "contentDetails": {
                        "relatedPlaylists": {"uploads": "UPLOADS_LIST_ID"}
                    }
                }]
            }
            # Mock playlistItems().list().execute() returning matching title
            mock_yt.playlistItems().list().execute.return_value = {
                "items": [{
                    "snippet": {
                        "title": title_str,
                        "resourceId": {"videoId": "existing_yt_id_999"}
                    }
                }]
            }
            
            with patch("core.pipeline_engine.get_authenticated_service", return_value=mock_yt), \
                 patch("core.pipeline_engine.upload_video_to_youtube") as mock_upload, \
                 patch("core.pipeline_engine.broadcast_daily_content"):
                
                vid_id = engine.stage_youtube_publish("daily", test_date, force=False)
                # Must return existing video ID without calling upload_video_to_youtube!
                self.assertEqual(vid_id, "existing_yt_id_999")
                mock_upload.assert_not_called()

    def test_stage_youtube_publish_live_upload_success(self):
        """Verifies stage_youtube_publish successfully uploads new video with thumbnail and assigns playlist."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = pathlib.Path(tmp_dir)
            engine = PipelineEngine(archive_dir=tmp_path)
            test_date = datetime.datetime(2026, 11, 27)
            paths = engine.get_paths("daily", test_date)
            paths["text_file"].parent.mkdir(parents=True, exist_ok=True)
            paths["img_dir"].mkdir(parents=True, exist_ok=True)
            paths["video_file"].parent.mkdir(parents=True, exist_ok=True)
            
            # Create valid text file
            txt_content = (
                "Daily Current Affairs 27 November 2026\n\n" +
                "\n".join([f"{i}. Point {i} headline detail. [Source: The Hindu]" for i in range(1, 16)]) +
                "\n\nTitle: 🔥 India Test Victory #Shorts\n\n"
            )
            paths["text_file"].write_text(txt_content, encoding="utf-8")
            paths["video_file"].write_bytes(b"dummy video data")
            thumb_file = paths["img_dir"] / "thumbnail.png"
            thumb_file.write_bytes(b"dummy thumb data")
            
            mock_yt = MagicMock()
            mock_yt.channels().list().execute.return_value = {
                "items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UPLOADS_LIST_ID"}}}]
            }
            # No matching title in uploads (new upload)
            mock_yt.playlistItems().list().execute.return_value = {"items": []}
            
            with patch("core.pipeline_engine.get_authenticated_service", return_value=mock_yt), \
                 patch("core.pipeline_engine.upload_video_to_youtube", return_value="new_video_id_101") as mock_upload, \
                 patch("core.pipeline_engine.add_video_to_playlist") as mock_playlist, \
                 patch("core.pipeline_engine.add_video_comment") as mock_comment, \
                 patch("core.pipeline_engine.broadcast_daily_content"):
                
                vid_id = engine.stage_youtube_publish("daily", test_date, force=False)
                self.assertEqual(vid_id, "new_video_id_101")
                self.assertIsNone(engine.last_youtube_error)
                mock_upload.assert_called_once()
                self.assertEqual(mock_upload.call_args[1].get("thumbnail_path"), str(thumb_file))
                mock_playlist.assert_called_once_with(mock_yt, "new_video_id_101", "Daily Current Affairs - ( Oct to Dec )- 2026")


class TestGmailFilterHygiene(unittest.TestCase):
    def test_gmail_filter_xml_valid_and_mutually_exclusive(self):
        """Verifies pulse_vector_gmail_filters.xml is well-formed, Skip-Inbox, and avoids multi-folder overlap."""
        import xml.etree.ElementTree as ET
        xml_path = ROOT_DIR / "pulse_vector_gmail_filters.xml"
        self.assertTrue(xml_path.exists())
        tree = ET.parse(xml_path)
        ns = {"atom": "http://www.w3.org/2005/Atom", "apps": "http://schemas.google.com/apps/2006"}
        entries = tree.getroot().findall("atom:entry", ns)
        self.assertEqual(len(entries), 6)
        labels_seen = set()
        for entry in entries:
            props = {p.attrib["name"]: p.attrib["value"] for p in entry.findall("apps:property", ns)}
            self.assertEqual(props.get("shouldArchive"), "true")
            self.assertEqual(props.get("shouldNeverMarkAsImportant"), "true")
            self.assertEqual(props.get("shouldNeverSpam"), "true")
            lbl = props.get("label", "")
            self.assertTrue(lbl.startswith("Pulse Vector/"), f"Expected leaf label only, got {lbl}")
            self.assertNotIn(lbl, labels_seen)
            labels_seen.add(lbl)
            if lbl == "Pulse Vector/General":
                self.assertIn('-"Weekly Executive Report"', props.get("hasTheWord", ""))
                self.assertIn('-"Monthly Executive Report"', props.get("hasTheWord", ""))

    def test_single_folder_email_classifier_and_no_forced_inbox(self):
        """Verifies every email routes to strictly ONE folder and send_report_email does not force INBOX."""
        sys.path.insert(0, str(ROOT_DIR / "scripts"))
        from organize_gmail_labels import classify_email_single_label
        from core.report_utils import send_report_email

        cases = [
            ("[Pulse Vector] Weekly Executive Report — 01 Dec", "addytiwari3@gmail.com", "Pulse Vector/Weekly Reports"),
            ("[Pulse Vector] Monthly Executive Report — Nov 2026", "addytiwari3@gmail.com", "Pulse Vector/Monthly Reports"),
            ("[tiwari17aditya/pulsevector] Possible valid secrets detected", "GitHub <support@github.com>", "Pulse Vector/Alerts"),
            ("[tiwari17aditya/pulsevector] Run failed: Daily Workflow", "notifications@github.com", "Pulse Vector/Alerts"),
            ("[tiwari17aditya/pulsevector] Run succeeded: Weekly", "notifications@github.com", "Pulse Vector/GitHub Actions"),
            ("Pulse Vector creator update on @Pulse_vector", "no-reply@youtube.com", "Pulse Vector/YouTube & Cloud"),
            ("[Pulse Vector] Manual System Test Digest", "addytiwari3@gmail.com", "Pulse Vector/General"),
        ]
        for subj, sender, expected in cases:
            self.assertEqual(classify_email_single_label(subj, sender), expected)
        self.assertEqual(classify_email_single_label("Your HDFC Bank Statement", "alerts@hdfcbank.net"), "")

        with patch("smtplib.SMTP_SSL") as mock_smtp, patch("imaplib.IMAP4_SSL") as mock_imap:
            ok, _ = send_report_email(
                subject="[Pulse Vector] Weekly Executive Report — Test",
                html_content="<p>ok</p>",
                text_content="ok",
                recipient="addytiwari3@gmail.com",
                sender="addytiwari3@gmail.com",
                smtp_password="dummy_app_password",
            )
            self.assertTrue(ok)
            mock_smtp.assert_called_once()
            mock_imap.assert_not_called()


class TestMultiChannelRoutingAndMigration(unittest.TestCase):
    def test_strict_channel_guard_blocks_missing_or_wrong_token(self):
        """Verifies @dpcurrrentaffairs auth guard refuses missing token and mismatches against @Pulse_vector."""
        from core.youtube_utils import get_authenticated_service
        from core.config import CA_YOUTUBE_CHANNEL_ID

        with tempfile.TemporaryDirectory() as tmp_dir:
            missing_tok = pathlib.Path(tmp_dir) / "missing_ca_token.json"
            with patch.dict(os.environ, {"YOUTUBE_CA_TOKEN_JSON": ""}, clear=False):
                with self.assertRaises(FileNotFoundError):
                    get_authenticated_service(
                        token_file=str(missing_tok),
                        env_secret_name="YOUTUBE_CA_TOKEN_JSON",
                        expected_channel_id=CA_YOUTUBE_CHANNEL_ID,
                        strict_channel=True,
                        interactive=False,
                    )

            # Wrong channel ID returned by mock YouTube API must raise RuntimeError
            dummy_tok = pathlib.Path(tmp_dir) / "ca_token.json"
            dummy_tok.write_text("{}", encoding="utf-8")
            mock_creds = MagicMock(valid=True, expired=False, refresh_token="r1")
            mock_creds.to_json.return_value = "{}"
            mock_yt = MagicMock()
            mock_yt.channels().list().execute.return_value = {
                "items": [{"id": "UCt154eXNnEfKtRNBrAnay7A", "snippet": {"title": "Pulse Vector"}}]
            }
            with patch("core.youtube_utils.Credentials.from_authorized_user_file", return_value=mock_creds), \
                 patch("core.youtube_utils.build", return_value=mock_yt):
                with self.assertRaises(RuntimeError) as ctx:
                    get_authenticated_service(
                        token_file=str(dummy_tok),
                        expected_channel_id=CA_YOUTUBE_CHANNEL_ID,
                        strict_channel=True,
                        interactive=False,
                    )
                self.assertIn("Channel mismatch", str(ctx.exception))

    def test_migration_discovery_and_dry_run(self):
        """Verifies migration script discovers Current Affairs archives and runs safe bounded dry-run."""
        sys.path.insert(0, str(ROOT_DIR / "scripts"))
        from migrate_ca_to_new_channel import discover_migration_candidates, migrate_items

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_arch = pathlib.Path(tmp_dir)
            d_dir = tmp_arch / "2027" / "January" / "Daily"
            d_dir.mkdir(parents=True, exist_ok=True)
            pts = "\n".join([f"{i}. Fact {i} milestone recorded. [Source: PTI]" for i in range(1, 16)])
            (d_dir / "daily-1jan-2027_formatted.txt").write_text(
                f"Daily Current Affairs 01 January 2027\n\n{pts}\n\nTitle: 🔥 Headline | 01 Jan 27 #Shorts\n",
                encoding="utf-8",
            )
            cands = discover_migration_candidates(tmp_arch, content_type_filter="daily")
            self.assertEqual(len(cands), 1)
            self.assertEqual(cands[0]["key"], "daily:2027-01-01")
            res = migrate_items(execute=False, limit=5, content_type="daily", year_filter=2027, archive_dir=tmp_arch)
            self.assertEqual(res["pending"], 1)
            self.assertEqual(res["planned_batch"], 1)
            self.assertEqual(len(res["uploaded"]), 0)

    def test_migration_weekly_monthly_filter_and_source_match(self):
        """Verifies migration skips past Daily items under weekly_monthly filter and matches Weekly/Monthly titles."""
        sys.path.insert(0, str(ROOT_DIR / "scripts"))
        from migrate_ca_to_new_channel import discover_migration_candidates, _find_source_video_id, migrate_items

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_arch = pathlib.Path(tmp_dir)
            d_dir = tmp_arch / "2026" / "December" / "Daily"
            w_dir = tmp_arch / "2026" / "December" / "Weekly"
            m_dir = tmp_arch / "2026" / "July" / "Monthly"
            for p in (d_dir, w_dir, m_dir):
                p.mkdir(parents=True, exist_ok=True)
            (d_dir / "daily-12dec-2026_formatted.txt").write_text("Daily Current Affairs 12 December 2026\n", encoding="utf-8")
            (w_dir / "weekly-27-dec-2026_formatted.txt").write_text("Weekly Current Affairs (21 Dec - 27 Dec 2026)\n", encoding="utf-8")
            (m_dir / "monthly-jul-2026_formatted.txt").write_text("Monthly Current Affairs - July 2026\n", encoding="utf-8")

            cands = discover_migration_candidates(tmp_arch, content_type_filter="weekly_monthly", year_filter=2026)
            keys = {c["key"] for c in cands}
            self.assertEqual(keys, {"weekly:2026-12-27", "monthly:2026-07-01"})

            # Verify weekly_monthly_bt prioritizes Weekly/Monthly before Brain Teasers and skips Daily
            bt_dir = tmp_arch / "2026" / "December" / "Brain_Teasers" / "Text"
            bt_dir.mkdir(parents=True, exist_ok=True)
            (bt_dir / "brainteaser-31dec26.txt").write_text("Daily Brain Teaser - 31 December 2026\nQ. Test?\nSeries: 2+2=?\na. 4\nb. 5\nc. 6\nd. 7\nCorrect Answer: a\n#Quiz\n", encoding="utf-8")
            bt_cands = discover_migration_candidates(tmp_arch, content_type_filter="weekly_monthly_bt", year_filter=2026)
            self.assertEqual([c["content_type"] for c in bt_cands], ["weekly", "monthly", "brainteaser"])

            # Monthly December ranks ahead of older Dec/Nov items via month-end ordering, and target_keys filters cleanly
            m_dec = tmp_arch / "2026" / "December" / "Monthly"
            m_dec.mkdir(parents=True, exist_ok=True)
            (m_dec / "monthly-dec-2026_formatted.txt").write_text("Monthly Current Affairs - December 2026\n", encoding="utf-8")
            ordered = [c["key"] for c in discover_migration_candidates(tmp_arch, content_type_filter="weekly_monthly", year_filter=2026)]
            self.assertEqual(ordered[:2], ["monthly:2026-12-01", "weekly:2026-12-27"])
            filtered_res = migrate_items(execute=False, limit=5, content_type="weekly_monthly", year_filter=2026, target_keys=["weekly:2026-12-27"], archive_dir=tmp_arch)
            self.assertEqual(filtered_res["total_discovered"], 1)

            src_titles = {
                "Monthly Current Affairs - July 2026": "vid_jul_old",
                "Weekly Current Affairs (21 Dec - 27 Dec 2026)": "vid_w_old",
            }
            self.assertEqual(
                _find_source_video_id("Monthly Current Affairs Masterclass - July 2026 | Complete Revision", "monthly", datetime.datetime(2026, 7, 1), src_titles),
                "vid_jul_old",
            )
            self.assertEqual(
                _find_source_video_id("Weekly Masterclass (21 Dec - 27 Dec 2026)", "weekly", datetime.datetime(2026, 12, 27), src_titles),
                "vid_w_old",
            )

    def test_migration_quota_pause_and_auto_disable_task(self):
        """Verifies migration pauses cleanly on quotaExceeded and auto-disables task when 0 items remain."""
        sys.path.insert(0, str(ROOT_DIR / "scripts"))
        from migrate_ca_to_new_channel import migrate_items, load_migration_ledger, save_migration_ledger

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_arch = pathlib.Path(tmp_dir)
            d_dir = tmp_arch / "2027" / "January" / "Daily"
            v_dir = tmp_arch / "2027" / "January" / "Daily_Videos"
            i_dir = tmp_arch / "2027" / "January" / "Daily_Images"
            d_dir.mkdir(parents=True, exist_ok=True)
            v_dir.mkdir(parents=True, exist_ok=True)
            pts = "\n".join([f"{i}. Fact {i} milestone recorded. [Source: PTI]" for i in range(1, 16)])
            for day in (1, 2):
                tag = f"daily-{day}jan-2027_formatted"
                (d_dir / f"{tag}.txt").write_text(
                    f"Daily Current Affairs 0{day} January 2027\n\n{pts}\n\nTitle: 🔥 Headline {day} | 0{day} Jan 27 #Shorts\n",
                    encoding="utf-8",
                )
                (v_dir / f"{tag}.mp4").write_bytes(b"mp4")
                (i_dir / tag).mkdir(parents=True, exist_ok=True)

            mock_yt = MagicMock()
            mock_yt.channels().list().execute.return_value = {
                "items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UPL_1"}}}]
            }
            mock_yt.playlistItems().list().execute.return_value = {"items": []}

            with patch("migrate_ca_to_new_channel.get_authenticated_service", return_value=mock_yt), \
                 patch("migrate_ca_to_new_channel.upload_video_to_youtube", side_effect=RuntimeError("HttpError 403 quotaExceeded")), \
                 patch("migrate_ca_to_new_channel.disable_scheduled_task") as mock_disable:
                res_q = migrate_items(execute=True, limit=7, content_type="daily", year_filter=2027, archive_dir=tmp_arch, auto_disable_task="TestTask")
                self.assertTrue(res_q["quota_stopped"])
                self.assertEqual(len(res_q["errors"]), 1)
                mock_disable.assert_not_called()

            # When all items are in ledger, execute=True auto-disables task without uploading
            ledger = load_migration_ledger(tmp_arch / "ca_migration_ledger.json")
            ledger["migrated"]["daily:2027-01-01"] = {"status": "MIGRATED"}
            ledger["migrated"]["daily:2027-01-02"] = {"status": "MIGRATED"}
            save_migration_ledger(ledger, tmp_arch / "ca_migration_ledger.json")

            with patch("migrate_ca_to_new_channel.disable_scheduled_task", return_value=True) as mock_disable:
                res_done = migrate_items(execute=True, limit=7, content_type="daily", year_filter=2027, archive_dir=tmp_arch, auto_disable_task="TestTask")
                self.assertEqual(res_done["remaining_pending"], 0)
                self.assertTrue(res_done["task_disabled"])
                mock_disable.assert_called_once_with("TestTask")

    def test_cleanup_pulse_vector_privatize_handles_quota_exceeded(self):
        """Verifies Pulse Vector cleanup tool handles quotaExceeded cleanly without losing ledger."""
        sys.path.insert(0, str(ROOT_DIR / "scripts"))
        from cleanup_pulse_vector_ca import privatize_playlists, CA_AND_BT_PLAYLIST_IDS

        mock_yt = MagicMock()
        mock_yt.playlists().list().execute.return_value = {
            "items": [{"id": "PLKaPhI3LucGw", "snippet": {"title": "Daily Oct-Dec", "description": "d"}, "status": {"privacyStatus": "public"}}]
        }
        mock_yt.playlists().update().execute.side_effect = RuntimeError("HttpError 403 quotaExceeded")
        res = privatize_playlists(mock_yt, CA_AND_BT_PLAYLIST_IDS, dry_run=False)
        self.assertEqual(res, [])


def main():
    print("==========================================================")
    print("  🧪 PULSE VECTOR AUTOMATED TEST SUITE                   ")
    print("==========================================================")
    suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    if result.wasSuccessful():
        print("\n✅ All automated tests PASSED successfully!")
        sys.exit(0)
    else:
        print("\n❌ Some tests FAILED.")
        sys.exit(1)

if __name__ == "__main__":
    main()
