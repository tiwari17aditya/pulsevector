import os
import re
import sys
import argparse
import datetime
import pathlib
import random
import math
import shutil
import logging
import subprocess
from typing import Dict, Any
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# Add src to python path if run directly
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src')))

from core.config import ARCHIVE_DIR, BT_DATE_FMT, PULSE_PLAY_BASE_URL, CA_YOUTUBE_CHANNEL_ID, CA_TOKEN_PATH
from core.genai_utils import (
    configure_genai, read_prompts, generate_content, save_file,
    build_brainteaser_prompt, BRAIN_TEASER_TYPES
)
from core.image_utils import (
    ensure_fonts, parse_teaser_file, wrap_text, draw_teaser_text_with_shadow,
    verify_brainteaser_visual_boundaries, load_stitch_studio_template
)


from core.video_utils import (
    create_base_background_with_glow, draw_watermark_on_image,
    draw_text_with_shadow_helper, download_audio_library,
    get_random_audio_track, merge_audio_video,
    generate_countdown_sfx, merge_brainteaser_audio,
    draw_bell_icon_image, compute_word_timings,
    render_karaoke_subtitle_overlay
)
from core.youtube_utils import (
    get_authenticated_service, add_video_to_playlist, upload_video_to_youtube,
    add_video_comment
)
from core.content_parser import (
    format_community_poll_text, format_teaser_challenge_comment,
    format_solution_reveal_comment, format_brainteaser_description,
    generate_dynamic_teaser_title, classify_teaser_archetype
)
from core.broadcast_utils import broadcast_daily_content
from core.tts_utils import synthesize_text, get_audio_duration, get_ffmpeg_executable, HAS_TTS
from core.database_utils import run_database_upload
W, H = 656, 656

# --- Backgrounds Generators ---

def bg_cyberpunk(w, h):
    img = Image.new("RGBA", (w, h))
    pixels = img.load()
    for y in range(h):
        for x in range(w):
            t = (x + y) / (w + h)
            r = int(124 * (1 - t) + 6 * t)
            g = int(58 * (1 - t) + 182 * t)
            b = int(237 * (1 - t) + 212 * t)
            pixels[x, y] = (r, g, b, 255)
    return img

def bg_sunset(w, h):
    img = Image.new("RGBA", (w, h))
    pixels = img.load()
    for y in range(h):
        for x in range(w):
            t = (x + y) / (w + h)
            r = int(249 * (1 - t) + 219 * t)
            g = int(115 * (1 - t) + 39 * t)
            b = int(22 * (1 - t) + 119 * t)
            pixels[x, y] = (r, g, b, 255)
    return img

def bg_deep_ocean(w, h):
    img = Image.new("RGBA", (w, h))
    pixels = img.load()
    for y in range(h):
        for x in range(w):
            t = (x + y) / (w + h)
            r = int(15 * (1 - t) + 13 * t)
            g = int(23 * (1 - t) + 148 * t)
            b = int(42 * (1 - t) + 136 * t)
            pixels[x, y] = (r, g, b, 255)
    return img

def bg_neon_forest(w, h):
    img = Image.new("RGBA", (w, h))
    pixels = img.load()
    for y in range(h):
        for x in range(w):
            t = (x + y) / (w + h)
            r = int(16 * (1 - t) + 3 * t)
            g = int(185 * (1 - t) + 7 * t)
            b = int(129 * (1 - t) + 18 * t)
            pixels[x, y] = (r, g, b, 255)
    return img

def bg_royal_gold(w, h):
    img = Image.new("RGBA", (w, h))
    pixels = img.load()
    for y in range(h):
        for x in range(w):
            t = (x + y) / (w + h)
            r = int(20 * (1 - t) + 217 * t)
            g = int(15 * (1 - t) + 119 * t)
            b = int(5 * (1 - t) + 6 * t)
            pixels[x, y] = (r, g, b, 255)
    return img

def bg_volcanic(w, h):
    img = Image.new("RGBA", (w, h))
    pixels = img.load()
    for y in range(h):
        for x in range(w):
            t = (x + y) / (w + h)
            r = int(24 * (1 - t) + 220 * t)
            g = int(24 * (1 - t) + 38 * t)
            b = int(27 * (1 - t) + 38 * t)
            pixels[x, y] = (r, g, b, 255)
    return img

def bg_starry_night(w, h):
    img = Image.new("RGBA", (w, h))
    pixels = img.load()
    for y in range(h):
        for x in range(w):
            t = y / h
            r = int(10 * (1 - t) + 2 * t)
            g = int(15 * (1 - t) + 4 * t)
            b = int(30 * (1 - t) + 8 * t)
            pixels[x, y] = (r, g, b, 255)
            
    draw = ImageDraw.Draw(img)
    random.seed(137)
    for _ in range(50):
        sx = random.randint(10, w - 10)
        sy = random.randint(10, h - 10)
        size = random.choice([1, 2])
        alpha = random.randint(100, 255)
        draw.ellipse([(sx, sy), (sx + size, sy + size)], fill=(255, 255, 255, alpha))
    return img

def bg_midnight_blue(w, h):
    img = Image.new("RGBA", (w, h), (13, 17, 38, 255))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw_glow = ImageDraw.Draw(glow)
    draw_glow.ellipse([(w/2 - 300, -100), (w/2 + 300, 500)], fill=(99, 102, 241, 100))
    draw_glow.ellipse([(w/2 - 250, h - 300), (w/2 + 250, h + 200)], fill=(236, 72, 153, 70))
    blurred_glow = glow.filter(ImageFilter.GaussianBlur(140))
    img.alpha_composite(blurred_glow)
    return img

def bg_radial_glow(w, h):
    img = Image.new("RGBA", (w, h), (10, 10, 15, 255))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw_glow = ImageDraw.Draw(glow)
    draw_glow.ellipse([(w/2 - 250, h/2 - 250), (w/2 + 250, h/2 + 250)], fill=(139, 92, 246, 120))
    blurred_glow = glow.filter(ImageFilter.GaussianBlur(120))
    img.alpha_composite(blurred_glow)
    return img

def bg_dark_aurora(w, h):
    img = Image.new("RGBA", (w, h), (10, 15, 26, 255))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw_glow = ImageDraw.Draw(glow)
    draw_glow.ellipse([(-100, -100), (450, 450)], fill=(16, 185, 129, 90))
    draw_glow.ellipse([(w - 450, h - 450), (w + 100, h + 100)], fill=(56, 189, 248, 80))
    blurred_glow = glow.filter(ImageFilter.GaussianBlur(130))
    img.alpha_composite(blurred_glow)
    return img

BACKGROUNDS = [
    bg_cyberpunk, bg_sunset, bg_deep_ocean, bg_neon_forest, bg_royal_gold,
    bg_volcanic, bg_starry_night, bg_midnight_blue, bg_radial_glow, bg_dark_aurora
]

# Harmonious designer theme pairings (gradient/glow backdrop + matching layout index + badge/border accent)
CURATED_THEMES = [
    {"name": "Cyber Violet",    "bg_idx": 0, "layout_idx": 0, "accent": (56, 189, 248)},
    {"name": "Matrix Emerald",  "bg_idx": 3, "layout_idx": 1, "accent": (52, 211, 153)},
    {"name": "Royal Gold",      "bg_idx": 4, "layout_idx": 2, "accent": (245, 158, 11)},
    {"name": "Sunset Rose",     "bg_idx": 1, "layout_idx": 3, "accent": (244, 114, 182)},
    {"name": "Starlight Indigo","bg_idx": 6, "layout_idx": 4, "accent": (129, 140, 248)},
    {"name": "Deep Ocean",      "bg_idx": 2, "layout_idx": 5, "accent": (56, 189, 248)},
    {"name": "Cyber Terminal",  "bg_idx": 3, "layout_idx": 6, "accent": (74, 222, 128)},
    {"name": "Volcanic Ember",  "bg_idx": 5, "layout_idx": 7, "accent": (251, 146, 60)},
    {"name": "Neon Aura",       "bg_idx": 8, "layout_idx": 8, "accent": (217, 70, 239)},
    {"name": "Obsidian Teal",   "bg_idx": 9, "layout_idx": 9, "accent": (45, 212, 191)},
]

# --- Options Placement Helpers ---

def draw_fitted_option_text(draw, opt_text, cx, cy, font_opt, max_w, anchor="lm", text_color=(255, 255, 255), allow_wrap=False):
    """Draws option text, dynamically shrinking font size or wrapping cleanly so long options are never clipped."""
    font = font_opt
    font_path = getattr(font, 'path', None)
    current_sz = getattr(font, 'size', 26)
    while font.getlength(opt_text) > max_w and current_sz > 12 and font_path:
        current_sz -= 2
        font = ImageFont.truetype(str(font_path), current_sz)
    if allow_wrap and font.getlength(opt_text) > max_w:
        lines = wrap_text(opt_text, font, max_w)[:2]
        lh = max(13, int(current_sz * 1.15))
        start_y = cy - ((len(lines) - 1) * lh) / 2
        for idx, ln in enumerate(lines):
            draw_teaser_text_with_shadow(draw, ln, cx, start_y + idx * lh, font, text_color=text_color, anchor=anchor)
        return
    draw_teaser_text_with_shadow(draw, opt_text, cx, cy, font, text_color=text_color, anchor=anchor)

def compute_adaptive_series_layout(series_text, font_bold_path, max_w=496, max_h=220, base_sz=38, min_sz=14):
    """
    Dynamically finds the optimal font size and line height so that the puzzle series text
    fits within max_w and max_h, guaranteeing zero overlap or clipping for ultra-long puzzles.
    Returns: (font, wrapped_lines, line_height, total_box_height)
    """
    if not font_bold_path:
        font_bold_path = ARCHIVE_DIR.parent / "fonts" / "Roboto-Bold.ttf"
    for sz in range(base_sz, min_sz - 1, -2):
        try:
            font = ImageFont.truetype(str(font_bold_path), sz)
        except Exception:
            font = ImageFont.load_default()
            return font, [series_text], 24, min(max_h, 80)
        wrapped = wrap_text(series_text, font, max_w)
        lh = int(sz * 1.22) + 2
        total_h = len(wrapped) * lh + 24
        if total_h <= max_h or sz == min_sz:
            return font, wrapped, lh, total_h
    font = ImageFont.truetype(str(font_bold_path), min_sz)
    wrapped = wrap_text(series_text, font, max_w)
    lh = int(min_sz * 1.22) + 2
    total_h = len(wrapped) * lh + 24
    return font, wrapped, lh, total_h

def _draw_option_letter_circle(draw, circle_cx, circle_cy, opt_letter, font_opt, circle_r=15, accent_color=(56, 189, 248)):
    """Draws a crisp circular letter badge (A..D) matched to the card theme accent."""
    draw.ellipse(
        [(circle_cx - circle_r, circle_cy - circle_r), (circle_cx + circle_r, circle_cy + circle_r)],
        fill=(accent_color[0], accent_color[1], accent_color[2], 135), outline=accent_color, width=2
    )
    font_path = getattr(font_opt, 'path', None)
    letter_font = font_opt
    if font_path:
        try:
            letter_sz = max(13, min(20, getattr(font_opt, 'size', 26) - 6))
            letter_font = ImageFont.truetype(str(font_path), letter_sz)
        except Exception:
            pass
    draw_teaser_text_with_shadow(draw, opt_letter, circle_cx, circle_cy, letter_font, shadow_color=None, text_color=(255, 255, 255), anchor="mm")


def draw_options_standard(
    draw, options, opt_y_start, font_opt,
    fill_color=(15, 23, 42, 120), outline_color=(255, 255, 255, 35),
    accent_color=(56, 189, 248), box_h_override=None, gap_override=None, min_opt_y=None
):
    max_opt_w = max((font_opt.getlength(opt) for opt in options), default=0)
    use_vertical = (max_opt_w > 200) or (len(options) != 4)
    max_allowed_y = 584  # 36px clearance above watermark at 620
    floor_y = min_opt_y if min_opt_y is not None else 180

    if not use_vertical:
        col1_x = W / 2 - 135
        col2_x = W / 2 + 135
        box_w = 240
        box_h = box_h_override if box_h_override else 56
        gap_y = gap_override if gap_override is not None else 16
        total_grid_h = box_h * 2 + gap_y

        if opt_y_start + total_grid_h > max_allowed_y:
            overflow = (opt_y_start + total_grid_h) - max_allowed_y
            box_h = max(36, box_h - int(overflow / 2) - 2)
            gap_y = max(6, gap_y - 4)
            total_grid_h = box_h * 2 + gap_y
            if opt_y_start + total_grid_h > max_allowed_y:
                opt_y_start = max(floor_y, max_allowed_y - total_grid_h)

        row1_y = opt_y_start + box_h / 2
        row2_y = row1_y + box_h + gap_y
        coords = [(col1_x, row1_y), (col2_x, row1_y), (col1_x, row2_y), (col2_x, row2_y)]

        for idx, opt in enumerate(options[:4]):
            opt_letter = chr(65 + idx)
            opt_val = opt
            if len(opt) >= 2 and opt[1] in ['.', ')', ':', ']']:
                opt_letter = opt[0].upper()
                opt_val = opt[2:].strip().lstrip('.').strip()
            elif opt.startswith(('a. ', 'b. ', 'c. ', 'd. ')):
                opt_letter = opt[0].upper()
                opt_val = opt[3:].strip()

            cx, cy = coords[idx]
            x1, y1 = cx - box_w / 2, cy - box_h / 2
            x2, y2 = cx + box_w / 2, cy + box_h / 2

            draw.rounded_rectangle([(x1, y1), (x2, y2)], radius=15, fill=fill_color, outline=outline_color, width=2)
            circle_r = min(15, max(12, int(box_h * 0.28)))
            circle_cx = x1 + circle_r + 12
            _draw_option_letter_circle(draw, circle_cx, cy, opt_letter, font_opt, circle_r=circle_r, accent_color=accent_color)
            draw_fitted_option_text(draw, opt_val, circle_cx + circle_r + 10, cy, font_opt, max_w=box_w - (circle_r * 2 + 28), anchor="lm", allow_wrap=True)
        return opt_y_start + total_grid_h
    else:
        box_w = 540
        box_h = box_h_override if box_h_override else 44
        gap_y = gap_override if gap_override is not None else 8
        count = max(len(options[:4]), 1)
        total_h = count * box_h + (count - 1) * gap_y
        if opt_y_start + total_h > max_allowed_y:
            overflow = (opt_y_start + total_h) - max_allowed_y
            box_h = max(30, box_h - int(math.ceil(overflow / count)))
            gap_y = max(4, gap_y - 2)
            total_h = count * box_h + (count - 1) * gap_y
            if opt_y_start + total_h > max_allowed_y:
                opt_y_start = max(floor_y, max_allowed_y - total_h)

        for idx, opt in enumerate(options[:4]):
            opt_letter = chr(65 + idx)
            opt_val = opt
            if len(opt) >= 2 and opt[1] in ['.', ')', ':', ']']:
                opt_letter = opt[0].upper()
                opt_val = opt[2:].strip().lstrip('.').strip()
            elif opt.startswith(('a. ', 'b. ', 'c. ', 'd. ')):
                opt_letter = opt[0].upper()
                opt_val = opt[3:].strip()

            cy = opt_y_start + box_h / 2 + idx * (box_h + gap_y)
            x1, y1 = W / 2 - box_w / 2, cy - box_h / 2
            x2, y2 = W / 2 + box_w / 2, cy + box_h / 2

            draw.rounded_rectangle([(x1, y1), (x2, y2)], radius=12, fill=fill_color, outline=outline_color, width=2)
            circle_r = min(15, max(11, int(box_h * 0.30)))
            circle_cx = x1 + circle_r + 12
            _draw_option_letter_circle(draw, circle_cx, cy, opt_letter, font_opt, circle_r=circle_r, accent_color=accent_color)
            draw_fitted_option_text(draw, opt_val, circle_cx + circle_r + 12, cy, font_opt, max_w=box_w - (circle_r * 2 + 32), anchor="lm", allow_wrap=True)
        return opt_y_start + total_h

def draw_options_capsule(
    draw, options, opt_y_start, font_opt,
    fill_color=(15, 23, 42, 165), outline_color=(129, 140, 248, 120),
    accent_color=(129, 140, 248), box_h_override=None, gap_override=None, min_opt_y=None
):
    max_opt_w = max((font_opt.getlength(opt) for opt in options), default=0)
    use_vertical = (max_opt_w > 200) or (len(options) != 4)
    max_allowed_y = 584
    floor_y = min_opt_y if min_opt_y is not None else 180

    if not use_vertical:
        col1_x, col2_x = W / 2 - 135, W / 2 + 135
        box_w = 240
        box_h = box_h_override if box_h_override else 54
        gap_y = gap_override if gap_override is not None else 12
        total_grid_h = box_h * 2 + gap_y

        if opt_y_start + total_grid_h > max_allowed_y:
            overflow = (opt_y_start + total_grid_h) - max_allowed_y
            box_h = max(36, box_h - int(overflow / 2) - 2)
            gap_y = max(6, gap_y - 2)
            total_grid_h = box_h * 2 + gap_y
            if opt_y_start + total_grid_h > max_allowed_y:
                opt_y_start = max(floor_y, max_allowed_y - total_grid_h)

        row1_y = opt_y_start + box_h / 2
        row2_y = row1_y + box_h + gap_y
        coords = [(col1_x, row1_y), (col2_x, row1_y), (col1_x, row2_y), (col2_x, row2_y)]

        for idx, opt in enumerate(options[:4]):
            opt_letter = chr(65 + idx)
            opt_val = re.sub(r'^[a-dA-D][\.\)\:\]]\s*', '', str(opt)).strip()
            cx, cy = coords[idx]
            x1, y1 = cx - box_w / 2, cy - box_h / 2
            x2, y2 = cx + box_w / 2, cy + box_h / 2

            draw.rounded_rectangle([(x1, y1), (x2, y2)], radius=box_h / 2, fill=fill_color, outline=outline_color, width=2)
            circle_r = min(15, max(12, int(box_h * 0.28)))
            circle_cx = x1 + circle_r + 12
            _draw_option_letter_circle(draw, circle_cx, cy, opt_letter, font_opt, circle_r=circle_r, accent_color=accent_color)
            draw_fitted_option_text(draw, opt_val, circle_cx + circle_r + 10, cy, font_opt, max_w=box_w - (circle_r * 2 + 28), anchor="lm", allow_wrap=True)
        return opt_y_start + total_grid_h
    else:
        box_w = 540
        box_h = box_h_override if box_h_override else 44
        gap_y = gap_override if gap_override is not None else 8
        count = max(len(options[:4]), 1)
        total_h = count * box_h + (count - 1) * gap_y
        if opt_y_start + total_h > max_allowed_y:
            overflow = (opt_y_start + total_h) - max_allowed_y
            box_h = max(30, box_h - int(math.ceil(overflow / count)))
            gap_y = max(4, gap_y - 2)
            total_h = count * box_h + (count - 1) * gap_y
            if opt_y_start + total_h > max_allowed_y:
                opt_y_start = max(floor_y, max_allowed_y - total_h)

        for idx, opt in enumerate(options[:4]):
            opt_letter = chr(65 + idx)
            opt_val = re.sub(r'^[a-dA-D][\.\)\:\]]\s*', '', str(opt)).strip()
            cy = opt_y_start + box_h / 2 + idx * (box_h + gap_y)
            x1, y1 = W / 2 - box_w / 2, cy - box_h / 2
            x2, y2 = W / 2 + box_w / 2, cy + box_h / 2

            draw.rounded_rectangle([(x1, y1), (x2, y2)], radius=box_h / 2, fill=fill_color, outline=outline_color, width=2)
            circle_r = min(15, max(11, int(box_h * 0.30)))
            circle_cx = x1 + circle_r + 14
            _draw_option_letter_circle(draw, circle_cx, cy, opt_letter, font_opt, circle_r=circle_r, accent_color=accent_color)
            draw_fitted_option_text(draw, opt_val, circle_cx + circle_r + 12, cy, font_opt, max_w=box_w - (circle_r * 2 + 36), anchor="lm", allow_wrap=True)
        return opt_y_start + total_h

def draw_options_cropped(
    draw, options, opt_y_start, font_opt,
    fill_color=(8, 22, 38, 175), outline_color=(56, 189, 248, 150),
    accent_color=(56, 189, 248), box_h_override=None, gap_override=None, min_opt_y=None
):
    max_opt_w = max((font_opt.getlength(opt) for opt in options), default=0)
    use_vertical = (max_opt_w > 200) or (len(options) != 4)
    max_allowed_y = 584
    floor_y = min_opt_y if min_opt_y is not None else 180

    if not use_vertical:
        col1_x, col2_x = W / 2 - 135, W / 2 + 135
        box_w = 240
        box_h = box_h_override if box_h_override else 52
        gap_y = gap_override if gap_override is not None else 12
        c = 10
        total_grid_h = box_h * 2 + gap_y

        if opt_y_start + total_grid_h > max_allowed_y:
            overflow = (opt_y_start + total_grid_h) - max_allowed_y
            box_h = max(36, box_h - int(overflow / 2) - 2)
            gap_y = max(6, gap_y - 2)
            total_grid_h = box_h * 2 + gap_y
            if opt_y_start + total_grid_h > max_allowed_y:
                opt_y_start = max(floor_y, max_allowed_y - total_grid_h)

        row1_y = opt_y_start + box_h / 2
        row2_y = row1_y + box_h + gap_y
        coords = [(col1_x, row1_y), (col2_x, row1_y), (col1_x, row2_y), (col2_x, row2_y)]

        for idx, opt in enumerate(options[:4]):
            opt_letter = chr(65 + idx)
            opt_val = re.sub(r'^[a-dA-D][\.\)\:\]]\s*', '', str(opt)).strip()
            cx, cy = coords[idx]
            x1, y1 = cx - box_w / 2, cy - box_h / 2
            x2, y2 = cx + box_w / 2, cy + box_h / 2

            points = [
                (x1 + c, y1), (x2 - c, y1), (x2, y1 + c), (x2, y2 - c),
                (x2 - c, y2), (x1 + c, y2), (x1, y2 - c), (x1, y1 + c)
            ]
            draw.polygon(points, fill=fill_color, outline=outline_color)
            circle_r = min(15, max(12, int(box_h * 0.28)))
            circle_cx = x1 + circle_r + 12
            _draw_option_letter_circle(draw, circle_cx, cy, opt_letter, font_opt, circle_r=circle_r, accent_color=accent_color)
            draw_fitted_option_text(draw, opt_val, circle_cx + circle_r + 10, cy, font_opt, max_w=box_w - (circle_r * 2 + 28), anchor="lm", allow_wrap=True)
        return opt_y_start + total_grid_h
    else:
        box_w = 540
        box_h = box_h_override if box_h_override else 44
        gap_y = gap_override if gap_override is not None else 8
        c = 8
        count = max(len(options[:4]), 1)
        total_h = count * box_h + (count - 1) * gap_y
        if opt_y_start + total_h > max_allowed_y:
            overflow = (opt_y_start + total_h) - max_allowed_y
            box_h = max(30, box_h - int(math.ceil(overflow / count)))
            gap_y = max(4, gap_y - 2)
            total_h = count * box_h + (count - 1) * gap_y
            if opt_y_start + total_h > max_allowed_y:
                opt_y_start = max(floor_y, max_allowed_y - total_h)

        for idx, opt in enumerate(options[:4]):
            opt_letter = chr(65 + idx)
            opt_val = re.sub(r'^[a-dA-D][\.\)\:\]]\s*', '', str(opt)).strip()
            cy = opt_y_start + box_h / 2 + idx * (box_h + gap_y)
            x1, y1 = W / 2 - box_w / 2, cy - box_h / 2
            x2, y2 = W / 2 + box_w / 2, cy + box_h / 2

            points = [
                (x1 + c, y1), (x2 - c, y1), (x2, y1 + c), (x2, y2 - c),
                (x2 - c, y2), (x1 + c, y2), (x1, y2 - c), (x1, y1 + c)
            ]
            draw.polygon(points, fill=fill_color, outline=outline_color)
            circle_r = min(15, max(11, int(box_h * 0.30)))
            circle_cx = x1 + circle_r + 14
            _draw_option_letter_circle(draw, circle_cx, cy, opt_letter, font_opt, circle_r=circle_r, accent_color=accent_color)
            draw_fitted_option_text(draw, opt_val, circle_cx + circle_r + 12, cy, font_opt, max_w=box_w - (circle_r * 2 + 36), anchor="lm", allow_wrap=True)
        return opt_y_start + total_h


def compute_balanced_card_rhythm(
    data: Dict[str, Any],
    f_sub: ImageFont.ImageFont,
    font_bold_path: pathlib.Path,
    f_options: ImageFont.ImageFont,
    q_max_w: int = 540,
    series_max_w: int = 496,
    extra_box_h: int = 0
) -> Dict[str, Any]:
    """
    Computes proportional vertical coordinates within the 656x656 safe interior [50..584]
    guarantees strict card-to-option separation (card_y2 + 12 <= opt_y_start), adaptive
    question/series/option shrinking for long riddles, and balanced gaps for short puzzles.
    """
    # 1. Adaptive question header (shrink if >2 lines so question never eats series/option budget)
    q_font = f_sub
    q_font_path = getattr(f_sub, 'path', None)
    q_sz = getattr(f_sub, 'size', 24)
    wrapped_q = wrap_text(data["question_header"], q_font, q_max_w)
    while len(wrapped_q) > 2 and q_sz > 18 and q_font_path:
        q_sz -= 2
        q_font = ImageFont.truetype(str(q_font_path), q_sz)
        wrapped_q = wrap_text(data["question_header"], q_font, q_max_w)
    q_lh = max(22, int(q_sz * 1.18))
    q_block_h = max(q_lh, len(wrapped_q) * q_lh)

    # 2. Compute option layout & compact fallback if total puzzle is unusually tall
    options = data.get("options", [])
    max_opt_w = max((f_options.getlength(opt) for opt in options), default=0)
    use_vertical = (max_opt_w > 200) or (len(options) != 4)
    opt_count = max(len(options[:4]), 1)

    opt_box_h = 44 if use_vertical else 56
    opt_gap = 8 if use_vertical else 16
    opt_block_h = (opt_count * opt_box_h + max(0, opt_count - 1) * opt_gap) if use_vertical else (opt_box_h * 2 + opt_gap)

    top_min, max_bottom, header_h = 52, 582, 38
    min_gaps_total = 40  # min 12 + 12 + 16
    avail_series = max_bottom - top_min - header_h - q_block_h - opt_block_h - extra_box_h - min_gaps_total
    if avail_series < 120:
        opt_box_h = 36 if use_vertical else 46
        opt_gap = 6 if use_vertical else 10
        opt_block_h = (opt_count * opt_box_h + max(0, opt_count - 1) * opt_gap) if use_vertical else (opt_box_h * 2 + opt_gap)
        avail_series = max_bottom - top_min - header_h - q_block_h - opt_block_h - extra_box_h - min_gaps_total

    max_series_budget = max(84, min(230, avail_series))
    f_series_adapt, wrapped_series, lh, raw_box_h = compute_adaptive_series_layout(
        data["series"], font_bold_path, max_w=series_max_w, max_h=max_series_budget, base_sz=38, min_sz=14
    )
    box_h = min(max_series_budget, max(raw_box_h, 88)) if avail_series >= 88 else max(raw_box_h, 76)

    # 3. Distribute vertical slack evenly, strictly enforcing card_y2 + 12 <= opt_y_start & opt_end <= 582
    total_content_h = header_h + q_block_h + box_h + extra_box_h + opt_block_h
    slack = max(36, (max_bottom - top_min) - total_content_h)

    gap_hdr_q = max(14, min(32, int(slack * 0.24)))
    gap_q_card = max(12, min(28, int(slack * 0.24)))
    gap_card_opt = max(16, min(36, int(slack * 0.28)))
    used_inner_h = total_content_h + gap_hdr_q + gap_q_card + gap_card_opt

    top_start = max(top_min, min(92, top_min + ((max_bottom - top_min) - used_inner_h) // 2))
    # Compress gaps cleanly if tall content would exceed max_bottom
    overflow = (top_start + used_inner_h) - max_bottom
    if overflow > 0:
        top_start = max(top_min, top_start - overflow)
        rem_over = (top_start + used_inner_h) - max_bottom
        if rem_over > 0:
            shrink = min(rem_over, max(0, gap_hdr_q - 10) + max(0, gap_q_card - 10) + max(0, gap_card_opt - 12))
            if shrink > 0:
                gap_hdr_q = max(10, gap_hdr_q - int(shrink * 0.34))
                gap_q_card = max(10, gap_q_card - int(shrink * 0.33))
                gap_card_opt = max(12, gap_card_opt - int(shrink * 0.33))

    header_y = top_start + 18
    q_start_y = top_start + header_h + gap_hdr_q + (q_lh // 2)
    card_y1 = top_start + header_h + gap_hdr_q + q_block_h + gap_q_card
    card_y2 = card_y1 + box_h + extra_box_h
    opt_y_start = card_y2 + gap_card_opt
    if opt_y_start + opt_block_h > max_bottom:
        opt_y_start = max(card_y2 + 10, max_bottom - opt_block_h)

    return {
        "header_y": header_y,
        "f_q_adapt": q_font,
        "wrapped_q": wrapped_q,
        "q_start_y": q_start_y,
        "q_lh": q_lh,
        "f_series_adapt": f_series_adapt,
        "wrapped_series": wrapped_series,
        "lh": lh,
        "card_y1": card_y1,
        "card_y2": card_y2,
        "opt_y_start": opt_y_start,
        "opt_box_h": opt_box_h,
        "opt_gap": opt_gap,
    }


def _draw_styled_layout_core(
    draw, data, fonts, *,
    title_text: str, title_color, q_color, series_color,
    draw_card_box_fn, series_max_w: int = 496, extra_box_h: int = 0,
    date_prefix: str = "", date_color=(255, 255, 255, 170),
    q_prefix: str = "", series_fmt_fn=None, opt_style: str = "standard",
    opt_fill=(12, 18, 34, 185), opt_outline=(255, 255, 255, 45),
    badge_accent=(56, 189, 248)
):
    """Shared balanced layout renderer for all 10 rotating Brain Teaser card templates."""
    f_header, f_sub, f_series, f_options, f_watermark, f_date = fonts
    font_bold_path = getattr(f_series, 'path', ARCHIVE_DIR.parent / "fonts" / "Roboto-Bold.ttf")
    r = compute_balanced_card_rhythm(
        data, f_sub, font_bold_path, f_options,
        q_max_w=540, series_max_w=series_max_w, extra_box_h=extra_box_h
    )
    draw_teaser_text_with_shadow(draw, title_text, 328, r["header_y"], f_header, text_color=title_color)
    if data.get("date"):
        draw_teaser_text_with_shadow(draw, f"{date_prefix}{data['date']}", 616, 32, f_date, text_color=date_color, anchor="rt")

    for idx, line in enumerate(r["wrapped_q"]):
        prefix = q_prefix if (idx == 0 and q_prefix) else ""
        draw_teaser_text_with_shadow(draw, f"{prefix}{line}", 328, r["q_start_y"] + idx * r["q_lh"], r["f_q_adapt"], text_color=q_color)

    card_y1, card_y2 = r["card_y1"], r["card_y2"]
    draw_card_box_fn(draw, 58, card_y1, 598, card_y2)

    lines = r["wrapped_series"]
    lh = r["lh"]
    inner_top = card_y1 + extra_box_h
    content_h = len(lines) * lh
    s_y = inner_top + ((card_y2 - inner_top) - content_h) // 2 + lh // 2
    for line in lines:
        txt = series_fmt_fn(line) if series_fmt_fn else line
        draw_teaser_text_with_shadow(draw, txt, 328, s_y, r["f_series_adapt"], text_color=series_color)
        s_y += lh

    min_opt_y = card_y2 + 10
    if opt_style == "capsule":
        draw_options_capsule(
            draw, data["options"], r["opt_y_start"], f_options,
            fill_color=opt_fill, outline_color=opt_outline, accent_color=badge_accent,
            box_h_override=r["opt_box_h"], gap_override=r["opt_gap"], min_opt_y=min_opt_y
        )
    elif opt_style == "cropped":
        draw_options_cropped(
            draw, data["options"], r["opt_y_start"], f_options,
            fill_color=opt_fill, outline_color=opt_outline, accent_color=badge_accent,
            box_h_override=r["opt_box_h"], gap_override=r["opt_gap"], min_opt_y=min_opt_y
        )
    else:
        draw_options_standard(
            draw, data["options"], r["opt_y_start"], f_options,
            fill_color=opt_fill, outline_color=opt_outline, accent_color=badge_accent,
            box_h_override=r["opt_box_h"], gap_override=r["opt_gap"], min_opt_y=min_opt_y
        )


# --- Layout Cards Drawing Engines (10 Distinct Curated Templates) ---

def draw_layout_1(draw, data, fonts):
    def _box(d, x1, y1, x2, y2):
        d.rounded_rectangle([(x1, y1), (x2, y2)], radius=20, fill=(10, 15, 35, 205), outline=(56, 189, 248, 130), width=2)
    _draw_styled_layout_core(
        draw, data, fonts, title_text="Daily Brain Teaser:-",
        title_color=(253, 224, 71), q_color=(241, 245, 249), series_color=(103, 232, 249),
        draw_card_box_fn=_box, opt_fill=(10, 15, 35, 195), opt_outline=(56, 189, 248, 95),
        badge_accent=(56, 189, 248)
    )

def draw_layout_2(draw, data, fonts):
    def _box(d, x1, y1, x2, y2):
        d.rounded_rectangle([(x1 - 3, y1 - 3), (x2 + 3, y2 + 3)], radius=23, outline=(52, 211, 153, 180), width=3)
        d.rounded_rectangle([(x1, y1), (x2, y2)], radius=20, fill=(6, 18, 16, 220), outline=(255, 255, 255, 55), width=1)
    _draw_styled_layout_core(
        draw, data, fonts, title_text="Brain Teaser Daily",
        title_color=(110, 231, 183), q_color=(243, 244, 246), series_color=(74, 222, 128),
        draw_card_box_fn=_box, opt_fill=(6, 18, 16, 205), opt_outline=(52, 211, 153, 110),
        badge_accent=(52, 211, 153)
    )

def draw_layout_3(draw, data, fonts):
    def _box(d, x1, y1, x2, y2):
        d.rounded_rectangle([(x1, y1), (x2, y2)], radius=20, fill=(24, 15, 8, 220), outline=(245, 158, 11, 210), width=2)
        d.rounded_rectangle([(x1 + 6, y1 + 6), (x2 - 6, y2 - 6)], radius=14, outline=(251, 191, 36, 95), width=1)
    _draw_styled_layout_core(
        draw, data, fonts, title_text="* DAILY CHALLENGE *",
        title_color=(251, 191, 36), q_color=(254, 243, 199), series_color=(252, 211, 77),
        draw_card_box_fn=_box, opt_fill=(24, 15, 8, 205), opt_outline=(245, 158, 11, 130),
        badge_accent=(245, 158, 11)
    )

def draw_layout_4(draw, data, fonts):
    def _box(d, x1, y1, x2, y2):
        d.rounded_rectangle([(x1, y1), (x2, y2)], radius=16, fill=(20, 12, 34, 215), outline=(244, 114, 182, 185), width=2)
    _draw_styled_layout_core(
        draw, data, fonts, title_text="Brain Teaser",
        title_color=(253, 224, 71), q_color=(248, 250, 252), series_color=(244, 114, 182),
        draw_card_box_fn=_box, opt_fill=(20, 12, 34, 200), opt_outline=(244, 114, 182, 115),
        badge_accent=(244, 114, 182)
    )

def draw_layout_5(draw, data, fonts):
    def _box(d, x1, y1, x2, y2):
        d.rounded_rectangle([(x1, y1), (x2, y2)], radius=min(22, (y2 - y1) / 2), fill=(15, 23, 52, 205), outline=(129, 140, 248, 190), width=2)
    _draw_styled_layout_core(
        draw, data, fonts, title_text="Daily Brain Teaser",
        title_color=(165, 180, 252), q_color=(241, 245, 249), series_color=(129, 140, 248),
        draw_card_box_fn=_box, opt_style="capsule", opt_fill=(15, 23, 52, 195),
        opt_outline=(129, 140, 248, 125), badge_accent=(129, 140, 248)
    )

def draw_layout_6(draw, data, fonts):
    def _box(d, x1, y1, x2, y2):
        c = min(20, (y2 - y1) // 4)
        pts = [(x1 + c, y1), (x2 - c, y1), (x2, y1 + c), (x2, y2 - c), (x2 - c, y2), (x1 + c, y2), (x1, y2 - c), (x1, y1 + c)]
        d.polygon(pts, fill=(8, 22, 38, 210), outline=(56, 189, 248, 195))
    _draw_styled_layout_core(
        draw, data, fonts, title_text="BRAIN TEASER CHALLENGE",
        title_color=(56, 189, 248), q_color=(241, 245, 249), series_color=(125, 211, 252),
        draw_card_box_fn=_box, series_max_w=476, opt_style="cropped",
        opt_fill=(8, 22, 38, 200), opt_outline=(56, 189, 248, 145), badge_accent=(56, 189, 248)
    )

def draw_layout_7(draw, data, fonts):
    def _box(d, x1, y1, x2, y2):
        d.rounded_rectangle([(x1, y1), (x2, y2)], radius=10, fill=(4, 10, 8, 235), outline=(34, 197, 94, 180), width=2)
        d.rounded_rectangle([(x1 + 2, y1 + 2), (x2 - 2, y1 + 25)], radius=8, fill=(14, 48, 30, 235))
        d.ellipse([(x1 + 12, y1 + 8), (x1 + 20, y1 + 16)], fill=(239, 68, 68))
        d.ellipse([(x1 + 27, y1 + 8), (x1 + 35, y1 + 16)], fill=(245, 158, 11))
        d.ellipse([(x1 + 42, y1 + 8), (x1 + 50, y1 + 16)], fill=(74, 222, 128))
    _draw_styled_layout_core(
        draw, data, fonts, title_text="> DAILY CHALLENGE", title_color=(74, 222, 128),
        q_color=(187, 247, 208), series_color=(74, 222, 128), draw_card_box_fn=_box,
        series_max_w=464, extra_box_h=16, date_prefix="DATE: ", date_color=(74, 222, 128, 200),
        q_prefix="> ", series_fmt_fn=lambda l: f"[ {l} ]", opt_fill=(4, 10, 8, 230),
        opt_outline=(34, 197, 94, 120), badge_accent=(74, 222, 128)
    )

def draw_layout_8(draw, data, fonts):
    def _box(d, x1, y1, x2, y2):
        d.rounded_rectangle([(x1, y1), (x2, y2)], radius=10, fill=(15, 20, 34, 225), outline=(251, 146, 60, 120), width=2)
        d.rectangle([(x1, y1 + 10), (x1 + 6, y2 - 10)], fill=(251, 146, 60))
    _draw_styled_layout_core(
        draw, data, fonts, title_text="Brain Teaser Challenge",
        title_color=(255, 255, 255), q_color=(226, 232, 240), series_color=(251, 146, 60),
        draw_card_box_fn=_box, series_max_w=476, opt_fill=(15, 20, 34, 210),
        opt_outline=(251, 146, 60, 105), badge_accent=(251, 146, 60)
    )

def draw_layout_9(draw, data, fonts):
    def _box(d, x1, y1, x2, y2):
        d.rounded_rectangle([(x1, y1), (x2, y2)], radius=22, fill=(16, 14, 36, 205), outline=(217, 70, 239, 195), width=2)
        d.rounded_rectangle([(x1 + 4, y1 + 4), (x2 - 4, y2 - 4)], radius=18, outline=(103, 232, 249, 130), width=1)
    _draw_styled_layout_core(
        draw, data, fonts, title_text="Mind Workout Daily",
        title_color=(253, 224, 71), q_color=(248, 250, 252), series_color=(103, 232, 249),
        draw_card_box_fn=_box, opt_fill=(16, 14, 36, 195), opt_outline=(217, 70, 239, 130),
        badge_accent=(217, 70, 239)
    )

def draw_layout_10(draw, data, fonts):
    def _box(d, x1, y1, x2, y2):
        d.rounded_rectangle([(x1, y1), (x2, y2)], radius=16, fill=(10, 17, 32, 225), outline=(45, 212, 191, 150), width=2)
    _draw_styled_layout_core(
        draw, data, fonts, title_text="Challenge of the Day",
        title_color=(255, 255, 255), q_color=(226, 232, 240), series_color=(45, 212, 191),
        draw_card_box_fn=_box, opt_fill=(10, 17, 32, 210), opt_outline=(45, 212, 191, 110),
        badge_accent=(45, 212, 191)
    )

LAYOUTS = [
    draw_layout_1, draw_layout_2, draw_layout_3, draw_layout_4, draw_layout_5,
    draw_layout_6, draw_layout_7, draw_layout_8, draw_layout_9, draw_layout_10
]


class _ScaledDraw:
    """High-DPI proxy for PIL.ImageDraw that renders logical 656x656 coordinates crisply on larger surfaces (e.g. 820x820)."""
    def __init__(self, target_draw: ImageDraw.ImageDraw, scale: float):
        self._d = target_draw
        self._s = float(scale)
        self._font_cache = {}

    def _pt(self, p):
        return (p[0] * self._s, p[1] * self._s)

    def _box(self, xy):
        return [self._pt(xy[0]), self._pt(xy[1])]

    def _font(self, font):
        if font is None or abs(self._s - 1.0) < 1e-4:
            return font
        fpath = getattr(font, "path", None)
        fsz = getattr(font, "size", None)
        if not fpath or not fsz:
            return font
        key = (str(fpath), fsz)
        if key not in self._font_cache:
            try:
                self._font_cache[key] = ImageFont.truetype(str(fpath), max(8, int(round(fsz * self._s))))
            except Exception:
                self._font_cache[key] = font
        return self._font_cache[key]

    def rounded_rectangle(self, xy, radius=0, fill=None, outline=None, width=1):
        self._d.rounded_rectangle(self._box(xy), radius=radius * self._s, fill=fill, outline=outline, width=max(1, int(round(width * self._s))))

    def rectangle(self, xy, fill=None, outline=None, width=1):
        self._d.rectangle(self._box(xy), fill=fill, outline=outline, width=max(1, int(round(width * self._s))))

    def ellipse(self, xy, fill=None, outline=None, width=1):
        self._d.ellipse(self._box(xy), fill=fill, outline=outline, width=max(1, int(round(width * self._s))))

    def polygon(self, xy, fill=None, outline=None, width=1):
        pts = [self._pt(p) for p in xy]
        self._d.polygon(pts, fill=fill, outline=outline)

    def line(self, xy, fill=None, width=1):
        pts = [self._pt(p) for p in xy]
        self._d.line(pts, fill=fill, width=max(1, int(round(width * self._s))))

    def text(self, xy, text, fill=None, font=None, anchor=None):
        self._d.text(self._pt(xy), text, fill=fill, font=self._font(font), anchor=anchor)


def get_curated_theme_for_seed(date_iso: str, style_idx=None, bg_idx=None) -> Dict[str, Any]:
    """Selects a cohesive designer theme so gradient background, box colors, and option badges harmonize."""
    import hashlib
    if style_idx is not None:
        theme = dict(CURATED_THEMES[int(style_idx) % len(CURATED_THEMES)])
        if bg_idx is not None:
            theme["bg_idx"] = int(bg_idx) % len(BACKGROUNDS)
        return theme
    theme_hash = hashlib.sha256(f"theme_{date_iso}".encode()).hexdigest()
    theme = dict(CURATED_THEMES[int(theme_hash, 16) % len(CURATED_THEMES)])
    if bg_idx is not None:
        theme["bg_idx"] = int(bg_idx) % len(BACKGROUNDS)
    return theme


def render_brainteaser_card(
    data: Dict[str, Any],
    font_regular_path: pathlib.Path,
    font_bold_path: pathlib.Path,
    layout_idx: int,
    bg_idx: int,
    card_size: int = 820
) -> Image.Image:
    """Renders a Brain Teaser card natively at crisp TrueType resolution (default 820x820)."""
    scale = card_size / float(W)
    card = BACKGROUNDS[bg_idx % len(BACKGROUNDS)](card_size, card_size)
    raw_draw = ImageDraw.Draw(card)
    scaled_draw = _ScaledDraw(raw_draw, scale) if abs(scale - 1.0) > 1e-4 else raw_draw
    fonts = (
        ImageFont.truetype(str(font_bold_path), 40),
        ImageFont.truetype(str(font_regular_path), 24),
        ImageFont.truetype(str(font_bold_path), 38),
        ImageFont.truetype(str(font_regular_path), 26),
        ImageFont.truetype(str(font_regular_path), 14),
        ImageFont.truetype(str(font_regular_path), 15),
    )
    LAYOUTS[layout_idx % len(LAYOUTS)](scaled_draw, data, fonts)
    f_watermark = ImageFont.truetype(str(font_regular_path), 14)
    draw_teaser_text_with_shadow(scaled_draw, "pulse-vector", W / 2, 620, f_watermark, shadow_color=None, text_color=(255, 255, 255, 145))
    return card

# --- Standalone Pipeline API ---

def generate_brainteaser_content(client, target_date, teaser_type=None, slot=1, randomize=True):
    slot_num = int(slot) if slot else 1
    print(f"\nProcessing standalone Daily Brain Teaser generation for: {target_date.strftime('%d %B %Y')} (Slot {slot_num})")
    date_str = target_date.strftime("%d %B %Y")
    year = target_date.strftime("%Y")
    month_name = target_date.strftime("%B")
    
    processed_month_dir = ARCHIVE_DIR / year / month_name
    slot_suffix = f"_{slot_num}" if slot_num > 1 else ""
    bt_filename = f"brainteaser-{target_date.strftime(BT_DATE_FMT).lower()}{slot_suffix}.txt"
    bt_path = processed_month_dir / "Brain_Teasers" / "Text" / bt_filename
    
    if bt_path.exists():
        print(f"  > Brain teaser text file already exists at: {bt_path}. Skipping content generation.")
        return bt_path
        
    ca_prompt, bt_prompt = read_prompts()
    if not bt_prompt:
        raise ValueError("Could not read prompts! Please make sure pulse_prompts.md is available.")
        
    effective_type = None if teaser_type == "random" else teaser_type
    
    exclude_categories = []
    prev_puzzle_text = None
    if slot_num > 1:
        # Load Slot 1 puzzle to enforce strict uniqueness and category divergence
        slot1_filename = f"brainteaser-{target_date.strftime(BT_DATE_FMT).lower()}.txt"
        slot1_path = processed_month_dir / "Brain_Teasers" / "Text" / slot1_filename
        if slot1_path.exists():
            s1_data = parse_teaser_file(slot1_path)
            if s1_data:
                prev_puzzle_text = f"{s1_data.get('question_header', '')} {s1_data.get('series', '')}".strip()
                # Exclude Slot 1's inferred category to guarantee category variety
                for cat_key, cat_val in BRAIN_TEASER_TYPES.items():
                    if (cat_val['name'].lower() in s1_data.get('title', '').lower() or 
                        any(cat_key in t.lower() for t in s1_data.get('hashtags', [])) or
                        cat_key in s1_data.get('question_header', '').lower()):
                        exclude_categories.append(cat_key)

    prompt_text, selected_key = build_brainteaser_prompt(
        target_date=target_date,
        base_prompt=bt_prompt,
        teaser_type=effective_type,
        randomize=(teaser_type == "random" or teaser_type is None),
        slot=slot_num,
        exclude_categories=exclude_categories,
        previous_puzzle_text=prev_puzzle_text
    )
    type_name = BRAIN_TEASER_TYPES.get(selected_key, {}).get("name", selected_key)
    print(f"  > Querying Gemini API for Daily Brain Teaser Slot {slot_num} [{type_name}]...")
    bt_content = generate_content(client, 'gemini-2.5-flash', prompt_text)
    
    save_file(bt_content, bt_path)
    
    # Also format and save 1-click YouTube Community Poll asset
    try:
        data = parse_teaser_file(bt_path)
        if data:
            poll_text = format_community_poll_text(data)
            poll_filename = f"poll-{target_date.strftime(BT_DATE_FMT).lower()}{slot_suffix}.txt"
            poll_path = processed_month_dir / "Brain_Teasers" / "Text" / poll_filename
            save_file(poll_text, poll_path)
            print(f"  > Generated 1-click Community Poll asset at: {poll_path.name}")
    except Exception as e:
        print(f"  > Warning: Could not generate Community Poll asset: {e}")
        
    return bt_path

def generate_brainteaser_slides(target_date, style_idx=None, bg_idx=None, slot=1):
    slot_num = int(slot) if slot else 1
    print(f"\n🚀 Rendering Daily Brain Teaser Images for: {target_date.strftime('%d %B %Y')} (Slot {slot_num})...")
    year = target_date.strftime("%Y")
    month_name = target_date.strftime("%B")
    
    processed_month_dir = ARCHIVE_DIR / year / month_name
    slot_suffix = f"_{slot_num}" if slot_num > 1 else ""
    bt_filename = f"brainteaser-{target_date.strftime(BT_DATE_FMT).lower()}{slot_suffix}.txt"
    bt_path = processed_month_dir / "Brain_Teasers" / "Text" / bt_filename
    
    if not bt_path.exists():
        raise FileNotFoundError(f"Missing brain teaser text file at {bt_path}. Please run text generation first.")
        
    images_dir = processed_month_dir / "Brain_Teasers" / "Images"
    base_name = bt_path.stem
    styled_path = images_dir / f"{base_name}_styled.png"
    plain_path = images_dir / f"{base_name}_plain.png"
    
    if styled_path.exists() and plain_path.exists():
        print(f"  > Brain teaser slides already exist. Skipping slide generation.")
        return
        
    data = parse_teaser_file(bt_path)
    if not data:
        raise ValueError(f"Could not parse data from {bt_path}. The file format may be invalid.")
        
    font_regular_path, font_bold_path = ensure_fonts(ARCHIVE_DIR)

    date_iso = f"{target_date.strftime('%Y-%m-%d')}_slot{slot_num}"
    theme = get_curated_theme_for_seed(date_iso, style_idx=style_idx, bg_idx=bg_idx)
    selected_bg_idx = theme["bg_idx"]
    selected_layout_idx = theme["layout_idx"]

    print(f"  > Selected Theme '{theme['name']}' (Layout {selected_layout_idx + 1}/10, Background {selected_bg_idx + 1}/10)")

    # 2. Render Crisp High-DPI Multi-Template Styled Card (820x820 native TrueType)
    styled_img = render_brainteaser_card(
        data, font_regular_path, font_bold_path,
        layout_idx=selected_layout_idx, bg_idx=selected_bg_idx, card_size=820
    )

    images_dir = processed_month_dir / "Brain_Teasers" / "Images"
    images_dir.mkdir(parents=True, exist_ok=True)

    base_name = bt_path.stem
    styled_path = images_dir / f"{base_name}_styled.png"
    styled_img.convert("RGB").save(styled_path, "PNG")
    print(f"  > Generated Crisp Styled card (820x820) at: {styled_path}")

    # 3. Render Crisp Plain Card (820x820 native TrueType) with balanced spacing
    plain_path = images_dir / f"{base_name}_plain.png"
    plain_size = 820
    plain_bg_img = bg_cyberpunk(plain_size, plain_size)
    plain_draw = _ScaledDraw(ImageDraw.Draw(plain_bg_img), plain_size / float(W))
    font_header = ImageFont.truetype(str(font_bold_path), 44)
    font_sub = ImageFont.truetype(str(font_regular_path), 26)
    font_options = ImageFont.truetype(str(font_regular_path), 28)
    f_watermark = ImageFont.truetype(str(font_regular_path), 14)
    r_plain = compute_balanced_card_rhythm(
        data, font_sub, font_bold_path, font_options, q_max_w=540, series_max_w=520
    )
    draw_teaser_text_with_shadow(plain_draw, "Daily Brain Teaser:-", W / 2, r_plain["header_y"], font_header)
    for idx, line in enumerate(r_plain["wrapped_q"]):
        draw_teaser_text_with_shadow(plain_draw, line, W / 2, r_plain["q_start_y"] + idx * r_plain["q_lh"], r_plain["f_q_adapt"])
    s_y = r_plain["card_y1"] + 12 + r_plain["lh"] // 2
    for line in r_plain["wrapped_series"]:
        draw_teaser_text_with_shadow(plain_draw, line, W / 2, s_y, r_plain["f_series_adapt"], text_color=(103, 232, 249))
        s_y += r_plain["lh"]
    draw_options_standard(
        plain_draw, data["options"], r_plain["opt_y_start"], font_options,
        box_h_override=r_plain["opt_box_h"], gap_override=r_plain["opt_gap"],
        min_opt_y=r_plain["card_y2"] + 10
    )
    draw_teaser_text_with_shadow(plain_draw, "pulse-vector", W / 2, 625, f_watermark, shadow_color=None)
    plain_bg_img.convert("RGB").save(plain_path, "PNG")
    print(f"  > Generated Crisp Plain card (820x820) at: {plain_path}")
    
    # 4. Mandatory Visual Boundaries & Layout Integrity Verification
    is_styled_ok, styled_msg = verify_brainteaser_visual_boundaries(styled_path, data)
    is_plain_ok, plain_msg = verify_brainteaser_visual_boundaries(plain_path, data)
    if is_styled_ok and is_plain_ok:
        print(f"  └─ 🎯 {styled_msg}")
    else:
        logging.warning(f"  └─ ⚠️ Boundary Check Notice: Styled={styled_msg}, Plain={plain_msg}")
        
    # 5. Item 4: High-Contrast Thumbnail Generation for Browse & Suggested Feeds
    try:
        generate_brainteaser_thumbnail(target_date, slot=slot_num)
    except Exception as th_err:
        logging.warning(f"  > Warning generating teaser thumbnail: {th_err}")


def _paste_rounded_card(canvas: Image.Image, card_img: Image.Image, card_x: int, card_y: int, radius: int = 26, accent_color=(56, 189, 248)) -> None:
    """Pastes a puzzle card with rounded-corner clipping and a crisp theme-matched glowing outline."""
    cw, ch = card_img.size
    mask = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(mask).rounded_rectangle([(0, 0), (cw, ch)], radius=radius, fill=255)
    canvas.paste(card_img, (card_x, card_y), mask)
    ImageDraw.Draw(canvas).rounded_rectangle(
        [(card_x - 2, card_y - 2), (card_x + cw + 2, card_y + ch + 2)],
        radius=radius + 2, outline=(accent_color[0], accent_color[1], accent_color[2], 185), width=3
    )


def generate_brainteaser_thumbnail(target_date, slot=1) -> pathlib.Path:
    """
    Item 4: Generates a high-contrast 1080x1920 thumbnail card for YouTube Shorts / Browse feeds.
    Features 2-3 bold, high-contrast curiosity words complementary to the title.
    """
    slot_num = int(slot) if slot else 1
    year = target_date.strftime("%Y")
    month_name = target_date.strftime("%B")
    processed_month_dir = ARCHIVE_DIR / year / month_name
    slot_suffix = f"_{slot_num}" if slot_num > 1 else ""
    bt_filename = f"brainteaser-{target_date.strftime(BT_DATE_FMT).lower()}{slot_suffix}.txt"
    bt_path = processed_month_dir / "Brain_Teasers" / "Text" / bt_filename
    
    images_dir = processed_month_dir / "Brain_Teasers" / "Images"
    images_dir.mkdir(parents=True, exist_ok=True)
    thumb_path = images_dir / f"{bt_path.stem}_thumb.png"
    
    styled_path = images_dir / f"{bt_path.stem}_styled.png"
    if not styled_path.exists():
        return thumb_path
        
    data = parse_teaser_file(bt_path) if bt_path.exists() else {}
    arch = classify_teaser_archetype(data) if data else "riddle"
    
    COMPLEMENTARY_HOOKS = {
        "grid": ("FIND THE MISSING", "ONLY 5% CAN"),
        "detective": ("WHO IS LYING?", "95% ACCUSE WRONG"),
        "pin_crack": ("CRACK THE PIN!", "ONLY 1% UNLOCK IT"),
        "symbol_swap": ("SIGN SWAP TRAP!", "READ CAREFULLY"),
        "formula": ("BODMAS TRAP!", "CAN YOU SOLVE?"),
        "scale": ("BALANCE THE SCALE", "GENIUS TEST"),
        "sequence": ("WHAT COMES NEXT?", "CRACK THE PATTERN"),
        "oddone": ("SPOT THE IMPOSTOR", "1 DOES NOT FIT"),
        "cipher": ("DECODE THE CIPHER", "SECRET CODE"),
        "relations": ("WHO IS SHE?", "TRICKY FAMILY"),
        "direction": ("TRACE THE PATH!", "CHECK DIRECTION"),
        "syllogism": ("VENN LOGIC TEST", "WHICH FOLLOWS?"),
        "calendar_clock": ("LEAP DAY TRAP!", "COUNT ODD DAYS"),
        "riddle": ("CAN YOU SOLVE?", "ONLY 1% FIGURE OUT"),
    }
    top_hook, sub_hook = COMPLEMENTARY_HOOKS.get(arch, ("CAN YOU SOLVE?", "GENIUS IQ TEST"))
    
    font_reg, font_bold = ensure_fonts(ARCHIVE_DIR)
    try:
        f_hero = ImageFont.truetype(str(font_bold), 64)
        f_sub = ImageFont.truetype(str(font_bold), 38)
        f_badge = ImageFont.truetype(str(font_bold), 32)
    except Exception:
        f_hero = f_sub = f_badge = ImageFont.load_default()
        
    W_canvas, H_canvas = 1080, 1920
    stitch_bg = load_stitch_studio_template("brainteaser", (W_canvas, H_canvas), darken_factor=0.92)
    canvas = stitch_bg if stitch_bg else create_base_background_with_glow(W_canvas, H_canvas, t=0.0)
    draw_watermark_on_image(canvas, font_bold)
    
    # Paste centered puzzle card
    card_img = Image.open(styled_path).convert("RGBA")
    card_w, card_h = card_img.size
    date_iso = f"{target_date.strftime('%Y-%m-%d')}_slot{slot_num}"
    theme = get_curated_theme_for_seed(date_iso)
    accent = theme["accent"]

    draw = ImageDraw.Draw(canvas)

    if card_h > 880:
        # Optional 920x1060 Card Thumbnail Layout
        card_x = (W_canvas - card_w) // 2
        card_y = 310
        canvas.paste(card_img, (card_x, card_y), card_img)

        badge_y = 90
        draw.rounded_rectangle([(W_canvas/2 - 280, badge_y), (W_canvas/2 + 280, badge_y + 48)], radius=24, fill=(239, 68, 68, 220), outline=(255, 255, 255, 60), width=2)
        draw_text_with_shadow_helper(draw, "IQ SPEED TEST", W_canvas/2, badge_y + 24, f_badge, text_color=(255, 255, 255, 255))

        draw_text_with_shadow_helper(draw, top_hook, W_canvas/2, 175, f_hero, text_color=(251, 191, 36, 255))
        draw_text_with_shadow_helper(draw, sub_hook, W_canvas/2, 245, f_sub, text_color=(229, 231, 235, 255))

        bot_y = 1460
        draw.rounded_rectangle([(W_canvas/2 - 240, bot_y), (W_canvas/2 + 240, bot_y + 60)], radius=30, fill=(15, 23, 42, 230), outline=(accent[0], accent[1], accent[2], 180), width=2)
        draw_text_with_shadow_helper(draw, "8 SECONDS TIMER", W_canvas/2, bot_y + 30, f_sub, text_color=(accent[0], accent[1], accent[2], 255))
    elif card_w >= 800:
        # Crisp 820x820 Card Thumbnail Layout
        card_x = (W_canvas - card_w) // 2
        card_y = 505
        _paste_rounded_card(canvas, card_img, card_x, card_y, radius=28, accent_color=accent)

        badge_y = 265
        draw.rounded_rectangle([(W_canvas/2 - 240, badge_y), (W_canvas/2 + 240, badge_y + 52)], radius=26, fill=(239, 68, 68, 225), outline=(255, 255, 255, 65), width=2)
        draw_text_with_shadow_helper(draw, "IQ SPEED TEST", W_canvas/2, badge_y + 26, f_badge, text_color=(255, 255, 255, 255))

        draw_text_with_shadow_helper(draw, top_hook, W_canvas/2, 368, f_hero, text_color=(251, 191, 36, 255))
        draw_text_with_shadow_helper(draw, sub_hook, W_canvas/2, 438, f_sub, text_color=(229, 231, 235, 255))

        bot_y = 1405
        draw.rounded_rectangle([(W_canvas/2 - 230, bot_y), (W_canvas/2 + 230, bot_y + 58)], radius=29, fill=(15, 23, 42, 230), outline=(accent[0], accent[1], accent[2], 180), width=2)
        draw_text_with_shadow_helper(draw, "8 SECONDS TIMER", W_canvas/2, bot_y + 29, f_sub, text_color=(accent[0], accent[1], accent[2], 255))
    else:
        # Legacy 656x656 Card Thumbnail Layout
        card_x = (W_canvas - card_w) // 2
        card_y = 585
        _paste_rounded_card(canvas, card_img, card_x, card_y, radius=24, accent_color=accent)

        badge_y = 335
        draw.rounded_rectangle([(W_canvas/2 - 240, badge_y), (W_canvas/2 + 240, badge_y + 52)], radius=26, fill=(239, 68, 68, 225), outline=(255, 255, 255, 65), width=2)
        draw_text_with_shadow_helper(draw, "IQ SPEED TEST", W_canvas/2, badge_y + 26, f_badge, text_color=(255, 255, 255, 255))

        draw_text_with_shadow_helper(draw, top_hook, W_canvas/2, 445, f_hero, text_color=(251, 191, 36, 255))
        draw_text_with_shadow_helper(draw, sub_hook, W_canvas/2, 518, f_sub, text_color=(229, 231, 235, 255))

        bot_y = 1320
        draw.rounded_rectangle([(W_canvas/2 - 230, bot_y), (W_canvas/2 + 230, bot_y + 58)], radius=29, fill=(15, 23, 42, 230), outline=(accent[0], accent[1], accent[2], 180), width=2)
        draw_text_with_shadow_helper(draw, "8 SECONDS TIMER", W_canvas/2, bot_y + 29, f_sub, text_color=(accent[0], accent[1], accent[2], 255))
    
    canvas.convert("RGB").save(thumb_path, "PNG")
    print(f"  > Generated High-Contrast Thumbnail at: {thumb_path}")
    return thumb_path


def create_countdown_bell_ring(draw, cx, cy, radius, progress, text, font_timer):
    draw.ellipse([(cx - radius, cy - radius), (cx + radius, cy + radius)], outline=(255, 255, 255, 30), width=8)
    angle = int(360 * progress)
    # Item 3: Dynamic urgency color shift: Electric Cyan -> Amber (<=5s) -> Alert Red (<=3s)
    try:
        sec = int(text)
        if sec <= 3:
            fill_color = (239, 68, 68)   # Alert Red
        elif sec <= 5:
            fill_color = (251, 191, 36)  # Warning Amber
        else:
            fill_color = (56, 189, 248)  # Electric Cyan
    except (ValueError, TypeError):
        fill_color = (56, 189, 248)
    draw.arc([(cx - radius, cy - radius), (cx + radius, cy + radius)], start=-90, end=-90 + angle, fill=fill_color, width=8)

def generate_brainteaser_video(target_date, slot=1):
    slot_num = int(slot) if slot else 1
    print(f"\n🚀 Compiling Shorts Video for: {target_date.strftime('%d %B %Y')} (Slot {slot_num})...")
    year = target_date.strftime("%Y")
    month_name = target_date.strftime("%B")
    
    processed_month_dir = ARCHIVE_DIR / year / month_name
    slot_suffix = f"_{slot_num}" if slot_num > 1 else ""
    bt_filename = f"brainteaser-{target_date.strftime(BT_DATE_FMT).lower()}{slot_suffix}.txt"
    bt_path = processed_month_dir / "Brain_Teasers" / "Text" / bt_filename
    
    if not bt_path.exists():
        raise FileNotFoundError(f"Missing brain teaser text file at {bt_path}. Please run content generation first.")
        
    images_dir = processed_month_dir / "Brain_Teasers" / "Images"
    styled_path = images_dir / f"{bt_path.stem}_styled.png"
    
    if not styled_path.exists():
        raise FileNotFoundError(f"Missing brain teaser styled image at {styled_path}. Please render slides first.")
        
    videos_dir = processed_month_dir / "Brain_Teasers" / "Videos"
    videos_dir.mkdir(parents=True, exist_ok=True)
    
    temp_video_path = videos_dir / f"temp_{bt_path.stem}_raw.mp4"
    final_video_path = videos_dir / f"{bt_path.stem}.mp4"
    
    if final_video_path.exists():
        print(f"  > Video already exists at: {final_video_path}")
        return final_video_path
        
    download_audio_library()
    
    font_regular_path, font_bold_path = ensure_fonts(ARCHIVE_DIR)
    font_title = ImageFont.truetype(str(font_bold_path), 54)
    font_subtitle = ImageFont.truetype(str(font_regular_path), 32)
    font_timer = ImageFont.truetype(str(font_bold_path), 48)
    font_bold_title = ImageFont.truetype(str(font_bold_path), 56)
    font_regular_sub = ImageFont.truetype(str(font_regular_path), 38)
    font_body = ImageFont.truetype(str(font_regular_path), 32)
    font_logo = ImageFont.truetype(str(font_bold_path), 26)
    
    card_img = Image.open(styled_path).convert("RGBA")
    date_iso = f"{target_date.strftime('%Y-%m-%d')}_slot{slot_num}"
    theme = get_curated_theme_for_seed(date_iso)
    card_accent = theme["accent"]

    fps = 10
    W_canvas, H_canvas = 1080, 1920

    # 1. Synthesize Intro Voiceover Hook FIRST so countdown waits until voiceover finishes
    RETENTION_HOOKS = [
        {
            "badge": "95% FAIL THIS TEST!",
            "subtitle": "Can you solve it before zero?",
            "speech": "Ninety-five percent fail! Can you solve this in eight seconds?"
        },
        {
            "badge": "ONLY 5% SPOT THE RULE!",
            "subtitle": "Think fast! What is the answer?",
            "speech": "Only five percent spot the pattern! Find the missing value!"
        },
        {
            "badge": "GENIUS IQ CHALLENGE!",
            "subtitle": "Beat the clock & solve it!",
            "speech": "Genius challenge! Find the correct answer before the clock hits zero!"
        },
        {
            "badge": "SPEED REASONING TEST!",
            "subtitle": "Can you beat 90% of viewers?",
            "speech": "Speed challenge! Beat ninety percent of viewers and solve this now!"
        }
    ]
    hook_idx = (target_date.day + (slot_num - 1) * 2) % len(RETENTION_HOOKS)
    hook_data = RETENTION_HOOKS[hook_idx]
    intro_hook = hook_data["speech"]
    temp_vo_path = videos_dir / f"temp_{bt_path.stem}_vo.mp3"
    vo_timings = []
    vo_dur = 0.0
    if HAS_TTS:
        try:
            synthesize_text(intro_hook, voice="en-US-ChristopherNeural", rate="+30%", output_path=temp_vo_path)
            vo_dur = get_audio_duration(temp_vo_path)
            vo_timings = compute_word_timings(intro_hook, vo_dur, start_offset=0.05)
            print(f"  > Synthesized Brain Teaser voiceover intro ({vo_dur:.2f}s) with karaoke timings.")
        except Exception as e:
            print(f"  > Warning: Failed synthesizing voiceover intro: {e}")
            if temp_vo_path.exists():
                temp_vo_path.unlink()

    # Start countdown strictly AFTER intro voiceover finishes so viewer gets full 8.0s think time
    countdown_start_t = round(max(1.2, vo_dur + 0.15), 1) if vo_dur > 0 else 1.5
    countdown_end_t = round(countdown_start_t + 8.0, 1)
    times_up_end_t = round(countdown_end_t + 1.5, 1)
    total_duration = round(times_up_end_t + 2.5, 2)
    total_frames = int(round(fps * total_duration))
    print(f"  > Timeline: VO={vo_dur:.2f}s -> Countdown [{countdown_start_t:.1f}s..{countdown_end_t:.1f}s] -> Outro [{times_up_end_t:.1f}s..{total_duration:.1f}s]")

    # Open crisp raw BGR24 -> H.264 pipe (eliminates mp4v blockiness before muxing)
    ffmpeg_proc = None
    cv_out = None
    try:
        ffmpeg_exe = get_ffmpeg_executable()
        ffmpeg_proc = subprocess.Popen(
            [
                ffmpeg_exe, "-y",
                "-f", "rawvideo", "-vcodec", "rawvideo",
                "-s", f"{W_canvas}x{H_canvas}", "-pix_fmt", "bgr24",
                "-r", str(fps), "-i", "-",
                "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "15",
                "-pix_fmt", "yuv420p", str(temp_video_path)
            ],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
    except Exception as pipe_err:
        print(f"  > Warning: FFmpeg raw pipe unavailable ({pipe_err}); falling back to OpenCV VideoWriter.")
        ffmpeg_proc = None
        cv_out = cv2.VideoWriter(str(temp_video_path), cv2.VideoWriter_fourcc(*'mp4v'), fps, (W_canvas, H_canvas))

    print("  > Rendering video frames...")
    try:
        for i in range(total_frames):
            t = i / fps
            frame_img = create_base_background_with_glow(W_canvas, H_canvas, t=t)
            draw_watermark_on_image(frame_img, font_bold_path)

            if t < times_up_end_t:
                card_w, card_h = card_img.size
                draw = ImageDraw.Draw(frame_img)

                if card_h > 880:
                    card_x, card_y = (W_canvas - card_w) // 2, 310
                    badge_y, sub_y, cx, cy, ring_r, prompt_y, kara_y = 140, 205, W_canvas // 2, 1490, 55, 1590, 1400
                    frame_img.paste(card_img, (card_x, card_y), card_img)
                elif card_w >= 800:
                    # Crisp 820x820 Card Layout (Y: 490..1310)
                    card_x, card_y = (W_canvas - card_w) // 2, 490
                    badge_y, sub_y, cx, cy, ring_r, prompt_y, kara_y = 335, 405, W_canvas // 2, 1485, 62, 1595, 1365
                    _paste_rounded_card(frame_img, card_img, card_x, card_y, radius=28, accent_color=card_accent)
                else:
                    # Legacy 656x656 Card Layout (Y: 565..1221)
                    card_x, card_y = (W_canvas - card_w) // 2, 565
                    badge_y, sub_y, cx, cy, ring_r, prompt_y, kara_y = 415, 485, W_canvas // 2, 1405, 60, 1515, 1280
                    _paste_rounded_card(frame_img, card_img, card_x, card_y, radius=24, accent_color=card_accent)

                draw_text_with_shadow_helper(draw, hook_data["badge"], W_canvas/2, badge_y, font_title, text_color=(251, 191, 36))
                draw_text_with_shadow_helper(draw, hook_data["subtitle"], W_canvas/2, sub_y, font_subtitle, text_color=(229, 231, 235))
                if card_h > 880:
                    draw.line([(180, 255), (W_canvas - 180, 255)], fill=(255, 255, 255, 40), width=2)

                if t < countdown_start_t:
                    # Hold full 8s timer steady while voiceover reads the puzzle prompt
                    create_countdown_bell_ring(draw, cx, cy, radius=ring_r, progress=1.0, text="8", font_timer=font_timer)
                    draw_text_with_shadow_helper(draw, "8", cx, cy, font_timer, text_color=(255, 255, 255))
                    draw_text_with_shadow_helper(draw, "Read carefully (8s timer next)...", W_canvas/2, prompt_y, font_subtitle, text_color=(103, 232, 249))
                elif t < countdown_end_t:
                    rem_time = max(0.01, countdown_end_t - t)
                    remaining_secs = min(8, max(1, math.ceil(rem_time)))
                    progress = max(0.0, min(1.0, rem_time / 8.0))
                    create_countdown_bell_ring(draw, cx, cy, radius=ring_r, progress=progress, text=str(remaining_secs), font_timer=font_timer)
                    draw_text_with_shadow_helper(draw, str(remaining_secs), cx, cy, font_timer, text_color=(255, 255, 255))
                    draw_text_with_shadow_helper(draw, "Seconds left to think...", W_canvas/2, prompt_y, font_subtitle, text_color=(156, 163, 175))
                else:
                    # 1.5s Post-Countdown Comment & Pinned Solution Callout (zero tofu ASCII/Roboto safe)
                    draw.rounded_rectangle(
                        [(cx - 290, cy - 42), (cx + 290, cy + 42)],
                        radius=24, fill=(239, 68, 68, 225), outline=(251, 191, 36), width=3
                    )
                    draw_text_with_shadow_helper(draw, "TIME'S UP! COMMENT A/B/C/D", cx, cy, font_subtitle, text_color=(255, 255, 255))
                    draw_text_with_shadow_helper(draw, "Solution pinned in comments!", W_canvas/2, prompt_y, font_subtitle, text_color=(56, 189, 248))

                # Feature 1: Dynamic Animated Karaoke Subtitles
                if vo_timings and t <= vo_timings[-1]["end"] + 0.3:
                    render_karaoke_subtitle_overlay(
                        draw, t, vo_timings, font_subtitle=font_subtitle,
                        center_x=int(W_canvas / 2), pos_y=kara_y
                    )
            else:
                # Full Current Affairs Style Outro Card
                t_outro = t - times_up_end_t
                alpha = min(255, int((t_outro / 0.6) * 255))

                card = Image.new("RGBA", (W_canvas, H_canvas), (0, 0, 0, 0))
                draw_card = ImageDraw.Draw(card)
                card_box = [(80, 300), (1000, 1620)]
                draw_card.rounded_rectangle(
                    card_box,
                    radius=40,
                    fill=(15, 23, 42, 165),
                    outline=(255, 255, 255, 35),
                    width=2
                )
                frame_img.alpha_composite(card)

                # Animated swinging bell icon (exact from Current Affairs)
                bell_angle = 18 * math.sin(2 * math.pi * 3.0 * t_outro)
                bell_icon = draw_bell_icon_image(300, 300, bell_angle)
                frame_img.paste(bell_icon, (390, 400), bell_icon)

                text_layer = Image.new("RGBA", (W_canvas, H_canvas), (0, 0, 0, 0))
                text_draw = ImageDraw.Draw(text_layer)

                cx = 540
                draw_text_with_shadow_helper(
                    text_draw, "Like, Share & Subscribe", cx, 800, font_bold_title,
                    shadow_color=(0, 0, 0, int(0.7 * alpha)), text_color=(255, 255, 255, alpha)
                )
                draw_text_with_shadow_helper(
                    text_draw, "(Press the Bell Icon)", cx, 890, font_regular_sub,
                    shadow_color=(0, 0, 0, int(0.7 * alpha)), text_color=(56, 189, 248, alpha)
                )
                text_draw.line([(240, 960), (840, 960)], fill=(255, 255, 255, int(0.15 * alpha)), width=2)

                desc_lines = [
                    "Drop your answer in the comments below,",
                    "and subscribe for daily mind challenges!"
                ]
                for idx, line in enumerate(desc_lines):
                    draw_text_with_shadow_helper(
                        text_draw, line, cx, 1040 + (idx * 55), font_body,
                        shadow_color=(0, 0, 0, int(0.7 * alpha)), text_color=(229, 231, 235, alpha)
                    )

                draw_text_with_shadow_helper(
                    text_draw, "P U L S E   V E C T O R", 140, 215, font_logo,
                    shadow_color=(0, 0, 0, 50), text_color=(255, 255, 255, 80), anchor="la"
                )
                frame_img.alpha_composite(text_layer)

            frame_cv = cv2.cvtColor(np.array(frame_img.convert("RGB")), cv2.COLOR_RGB2BGR)
            if ffmpeg_proc is not None and ffmpeg_proc.stdin is not None:
                ffmpeg_proc.stdin.write(frame_cv.tobytes())
            elif cv_out is not None:
                cv_out.write(frame_cv)
    finally:
        if ffmpeg_proc is not None:
            try:
                if ffmpeg_proc.stdin:
                    ffmpeg_proc.stdin.close()
                ffmpeg_proc.wait(timeout=60)
            except Exception:
                ffmpeg_proc.kill()
        if cv_out is not None:
            cv_out.release()

    # 2. Generate Countdown SFX synced to countdown_start_t .. countdown_end_t
    temp_sfx_path = videos_dir / f"temp_{bt_path.stem}_sfx.wav"
    try:
        generate_countdown_sfx(temp_sfx_path, total_duration=total_duration, start_at=countdown_start_t, stop_at=countdown_end_t)
    except Exception as e:
        print(f"  > Warning: Failed generating countdown SFX: {e}")
        temp_sfx_path = None
        
    # 3. Mux multi-track audio (voiceover + SFX + background music)
    audio_track = get_random_audio_track()
    if audio_track:
        print(f"  > Muxing multi-track audio with background music: {audio_track.name}")
    else:
        print("  > Muxing audio without background music...")
        
    vo_file = str(temp_vo_path) if temp_vo_path and temp_vo_path.exists() else None
    sfx_file = str(temp_sfx_path) if temp_sfx_path and temp_sfx_path.exists() else None
    bg_file = str(audio_track) if audio_track else None
    
    merge_brainteaser_audio(
        video_path=str(temp_video_path),
        voiceover_path=vo_file,
        sfx_path=sfx_file,
        bg_music_path=bg_file,
        output_path=str(final_video_path),
        total_duration=total_duration
    )
    
    # Clean up temporary audio & video artifacts
    for p in [temp_video_path, temp_sfx_path, temp_vo_path]:
        if p and p.exists():
            try:
                p.unlink()
            except Exception:
                pass
        
    print(f"  > Generated H.264 Shorts video card with SFX & voiceover at: {final_video_path}")
    return final_video_path

def publish_teaser_to_youtube(video_path, data, target_date, slot=1, privacy_status=None):
    slot_num = int(slot) if slot else 1
    print(f"\n🚀 Publishing Shorts Video to YouTube for Slot {slot_num} (Privacy: {privacy_status or 'default'})...")
    try:
        token_exists = os.path.exists(CA_TOKEN_PATH) or bool(os.getenv("YOUTUBE_CA_TOKEN_JSON"))
        secrets_exists = os.path.exists('credentials/client_secrets.json') or os.path.exists('client_secrets.json')
        if not token_exists:
            print(f"  > Warning: Dedicated @dpcurrrentaffairs token ({CA_TOKEN_PATH} / YOUTUBE_CA_TOKEN_JSON) not found.")
            print("  > Skipping Brain Teaser YouTube upload to protect @Pulse_vector. Run: python scripts/reauthenticate.py --channel ca")
            return False

        secrets_file = 'credentials/client_secrets.json' if os.path.exists('credentials/client_secrets.json') else 'client_secrets.json'
        if not secrets_exists:
            secrets_file = 'credentials/client_secrets.json'
        youtube = get_authenticated_service(
            secrets_file,
            token_file=CA_TOKEN_PATH,
            env_secret_name="YOUTUBE_CA_TOKEN_JSON",
            expected_channel_id=CA_YOUTUBE_CHANNEL_ID,
            strict_channel=True,
            interactive=False,
        )
        
        date_str = target_date.strftime("%B %d, %Y")
        year_str = target_date.strftime("%Y")
        
        # Item 1 Upgrade: Dynamic archetype-based title strictly avoiding repetitive static templates
        title = generate_dynamic_teaser_title(data, target_date=target_date, slot_num=slot_num)
            
        # Upload Deduplication Guard: Check if a video with the exact same title was already uploaded
        try:
            ch_res = youtube.channels().list(part='contentDetails', mine=True).execute()
            if ch_res.get('items'):
                up_id = ch_res['items'][0]['contentDetails']['relatedPlaylists']['uploads']
                recent_uploads = youtube.playlistItems().list(part='snippet', playlistId=up_id, maxResults=15).execute()
                for item in recent_uploads.get('items', []):
                    if item['snippet']['title'] == title:
                        existing_id = item['snippet']['resourceId']['videoId']
                        print(f"  > Duplicate Guard: Video '{title}' is ALREADY LIVE on YouTube (ID: {existing_id}).")
                        print("  > Skipping duplicate upload to protect channel from repeating the same question.")
                        return True
        except Exception as dup_err:
            print(f"  > Note on upload deduplication check: {dup_err}")
        
        # Get hashtags from parsed data or use rich default list
        file_hashtags = data.get("hashtags", [])
        if not file_hashtags:
            file_hashtags = [
                "#BrainTeaser", "#DailyPuzzle", "#MindChallenge", "#LogicPuzzle", "#SeriesQuestion",
                "#NumberSequence", "#PuzzleOfTheDay", "#ChallengeYourMind", "#BrainGames", "#IQTest",
                "#ProblemSolving", "#CriticalThinking", "#BrainWorkout", "#MentalFitness", "#DailyChallenge",
                "#QuizTime", "#TestYourBrain", "#ThinkFast", "#SmartGames", "#BrainPower",
                "#CognitiveSkills", "#PuzzleLover", "#SharpenYourMind", "#MathPuzzle", "#FunChallenge",
                "#SolveIt", "#MindBender", "#EngageYourBrain", "#Puzzled", "#LogicGames",
                "#Brainy", "#FiguringItOut", "#MentalGym", "#MindGame", "#SmartThinking",
                "#BrainBooster", "#DailyMindTeaser", "#PuzzleFun", "#GetSmart", "#WorkoutYourBrain",
                "#ThinkingCap", "#SmartyPants", "#Brainiac", "#Mindfulness", "#Focus",
                "#Concentration", "#DailyDoseOfSmart", "#GeniusChallenge", "#PulseVector", "#Puzzles"
            ]
            
        # Ensure hashtags are formatted properly
        formatted_hashtags = []
        for tag in file_hashtags:
            if not tag.startswith("#"):
                tag = f"#{tag}"
            formatted_hashtags.append(tag)
            
        # Construct clean keyword tags for YouTube (max 500 chars total)
        youtube_tags = []
        for tag in formatted_hashtags:
            clean_tag = tag.replace("#", "")
            if clean_tag not in youtube_tags:
                youtube_tags.append(clean_tag)
                
        final_tags = []
        current_len = 0
        for tag in youtube_tags:
            tag_len = len(tag) + (1 if final_tags else 0)
            if current_len + tag_len > 400:  # safe margin under 500 chars
                break
            final_tags.append(tag)
            current_len += tag_len
            
        date_file_str = target_date.strftime(BT_DATE_FMT)
        description = format_brainteaser_description(
            data=data,
            date_str=date_str,
            formatted_hashtags=formatted_hashtags,
            date_file_str=date_file_str
        )
            
        print("  > Uploading video...")
        thumb_file = pathlib.Path(video_path).parent.parent / "Images" / f"{pathlib.Path(video_path).stem}_thumb.png"
        video_id = upload_video_to_youtube(
            youtube, str(video_path), title, description, final_tags, 
            category_id="27", privacy_status=privacy_status,
            thumbnail_path=str(thumb_file) if thumb_file.exists() else None
        )
        print(f"  > YouTube Upload Success! Video ID: {video_id}")
        
        playlist_title = f"Daily Brain Teasers - {year_str}"
        print(f"  > Adding to playlist: {playlist_title}...")
        add_video_to_playlist(youtube, video_id, playlist_title)
        
        # Feature 4: Automated Brain Teaser Challenge & Solution Reveal System
        comments_dir = ARCHIVE_DIR / year_str / target_date.strftime("%B") / "Brain_Teasers" / "Comments"
        comments_dir.mkdir(parents=True, exist_ok=True)
        
        # Save today's challenge comment asset
        slot_suffix = f"_{slot_num}" if slot_num > 1 else ""
        challenge_comment = format_teaser_challenge_comment(data)
        today_comment_file = comments_dir / f"challenge-comment-{date_file_str}{slot_suffix}.txt"
        today_comment_file.write_text(challenge_comment, encoding="utf-8")
        print(f"  > Saved challenge comment asset to: {today_comment_file}")
        
        # Save & attempt yesterday's solution reveal
        yesterday_date = target_date - datetime.timedelta(days=1)
        yesterday_file_str = yesterday_date.strftime(BT_DATE_FMT)
        yesterday_txt_path = ARCHIVE_DIR / yesterday_date.strftime("%Y") / yesterday_date.strftime("%B") / "Brain_Teasers" / "Text" / f"brainteaser-{yesterday_file_str}.txt"
        
        if yesterday_txt_path.exists():
            y_data = parse_teaser_file(yesterday_txt_path)
            if y_data and y_data.get("correct_answer"):
                solution_comment = format_solution_reveal_comment(y_data)
                sol_file = comments_dir / f"solution-reveal-{yesterday_file_str}.txt"
                sol_file.write_text(solution_comment, encoding="utf-8")
                print(f"  > Generated official solution reveal for {yesterday_file_str} at: {sol_file}")
        
        # Post interactive challenge comment to video
        try:
            add_video_comment(youtube, video_id, challenge_comment)
            print(f"  > Posted interactive challenge comment to video: {video_id}")
        except Exception as e:
            print(f"  > Note on video comment: {e}")
            
        # Feature 2: Community Auto-Broadcast (Telegram & Discord)
        try:
            teaser_title = f"Daily Brain Teaser: {date_str} {'(Part 2)' if slot_num > 1 else ''} 🧠"
            teaser_summary = (
                f"{data.get('question_header', '')}\n{data.get('series', '')}\n\n"
                f"Options:\n" + "\n".join([f"• {opt}" for opt in data.get('options', [])]) +
                f"\n\n🧠 Drop your answer in the comments! Solution revealed in 24 hours."
            )
            img_path = ARCHIVE_DIR / year_str / target_date.strftime("%B") / "Brain_Teasers" / "Images" / f"brainteaser-{date_file_str}{slot_suffix}_styled.png"
            if not img_path.exists():
                img_path = ARCHIVE_DIR / year_str / target_date.strftime("%B") / "Brain_Teasers" / "Images" / f"brainteaser-{date_file_str}.png"
            v_path = pathlib.Path(video_path) if video_path else None

            # Prepare Quiz Data for Native Telegram Quiz Poll
            clean_opts = []
            for opt in data.get("options", []):
                opt_str = re.sub(r'^[a-d][\.\)]\s*', '', opt, flags=re.IGNORECASE).strip()
                clean_opts.append(opt_str)

            correct_letter = (data.get("correct_answer") or "a").lower()
            correct_idx = {"a": 0, "b": 1, "c": 2, "d": 3}.get(correct_letter, 0)
            q_head = data.get("question_header", "Solve the puzzle").rstrip(":-").strip()
            series_s = data.get("series", "").strip()
            quiz_q = f"🧠 Brain Teaser ({date_str}): {q_head}\n{series_s}"[:290]
            quiz_exp = f"💡 Correct Answer: Option {correct_letter.upper()}! Watch our YouTube video for the complete step-by-step logic."

            quiz_data = {
                "question": quiz_q,
                "options": [f"{['A','B','C','D'][i]}) {opt}" for i, opt in enumerate(clean_opts[:4])] if len(clean_opts) >= 2 else [],
                "correct_option_id": correct_idx,
                "explanation": quiz_exp
            }

            broadcast_daily_content(
                content_type="Brain Teaser",
                date_obj=target_date,
                title=teaser_title,
                summary_text=teaser_summary,
                image_path=img_path if img_path and img_path.exists() else None,
                video_path=v_path if v_path and v_path.exists() else None,
                video_url=f"https://youtu.be/{video_id}",
                quiz_data=quiz_data if quiz_data.get("options") else None
            )
        except Exception as b_err:
            print(f"  > Broadcast notice: {b_err}")

            
        return True
    except Exception as e:
        print(f"  > Error publishing to YouTube: {e}")
        return False

def run_all(target_date=None, force_style=None, force_bg=None, teaser_type=None, privacy_status=None, force_video=False, slot=None):
    now = datetime.datetime.now()
    if target_date is None:
        target_date = now

    # Determine effective slot
    if slot is None or str(slot).lower() == "auto":
        year = target_date.strftime("%Y")
        month_name = target_date.strftime("%B")
        slot1_txt = ARCHIVE_DIR / year / month_name / "Brain_Teasers" / "Text" / f"brainteaser-{target_date.strftime(BT_DATE_FMT).lower()}.txt"
        slot1_vid = ARCHIVE_DIR / year / month_name / "Brain_Teasers" / "Videos" / f"brainteaser-{target_date.strftime(BT_DATE_FMT).lower()}.mp4"
        
        # If it's afternoon/evening (>= 14:00) and slot 1 already exists, run slot 2
        if now.hour >= 14 and slot1_txt.exists():
            effective_slot = 2
            print(f"Evening/Afternoon run detected with Slot 1 present. Running Slot 2 (Evening Edition: unique puzzle).")
        elif slot1_txt.exists() and slot1_vid.exists() and force_video:
            effective_slot = 2
            print(f"Slot 1 already completed for today. Running Slot 2 to generate a unique second puzzle.")
        else:
            effective_slot = 1
            print(f"Running Slot 1 (Morning Edition) for {target_date.strftime('%Y-%m-%d')}.")
    else:
        effective_slot = int(slot)

    client = configure_genai()
    
    bt_path = generate_brainteaser_content(client, target_date, teaser_type=teaser_type, slot=effective_slot)
    generate_brainteaser_slides(target_date, style_idx=force_style, bg_idx=force_bg, slot=effective_slot)
    
    video_path = generate_brainteaser_video(target_date, slot=effective_slot)
    
    data = parse_teaser_file(bt_path)
    if data:
        publish_teaser_to_youtube(video_path, data, target_date, slot=effective_slot, privacy_status=privacy_status)
        
    run_database_upload()
        
    print(f"\n[OK] Brain Teaser execution complete for Slot {effective_slot}.")

def main():
    parser = argparse.ArgumentParser(description="Pulse Vector Daily Brain Teaser Autonomous Pipeline")
    parser.add_argument("--date", type=str, help="Target date in YYYY-MM-DD format")
    parser.add_argument("--slot", type=str, choices=["1", "2", "auto"], default="auto", help="Specify brain teaser slot (1 for morning, 2 for evening, auto to detect)")
    parser.add_argument("--force-video", action="store_true", help="Force video compilation and upload regardless of time of day")
    parser.add_argument("--type", type=str, choices=list(BRAIN_TEASER_TYPES.keys()) + ["random"], help="Specify puzzle type (bodmas, cipher, grid, trap, sequence, oddone, paradox, detective, relations, weighing, spatial, matchstick, age_speed, random)")

    parser.add_argument("--privacy", type=str, choices=["public", "private", "unlisted"], default=None, help="Force YouTube privacy status")
    parser.add_argument("--generate-only", action="store_true", help="Only generate text content from GenAI")
    parser.add_argument("--slides-only", action="store_true", help="Only render image slide cards")
    parser.add_argument("--video-only", action="store_true", help="Only compile Shorts video")
    parser.add_argument("--style", type=int, help="Force layout style (1 to 10)")
    parser.add_argument("--bg", type=int, help="Force background style (1 to 10)")
    
    args = parser.parse_args()
    
    target_date = None
    if args.date:
        try:
            target_date = datetime.datetime.strptime(args.date, "%Y-%m-%d")
        except ValueError:
            print("Invalid date format! Use YYYY-MM-DD.")
            sys.exit(1)
            
    force_style_idx = (args.style - 1) if (args.style and 1 <= args.style <= 10) else None
    force_bg_idx = (args.bg - 1) if (args.bg and 1 <= args.bg <= 10) else None
    eff_slot = 1 if args.slot == "1" else (2 if args.slot == "2" else 1)
    
    if args.generate_only:
        if target_date is None:
            target_date = datetime.datetime.now()
        client = configure_genai()
        generate_brainteaser_content(client, target_date, teaser_type=args.type, slot=eff_slot)
    elif args.slides_only:
        if target_date is None:
            target_date = datetime.datetime.now()
        generate_brainteaser_slides(target_date, style_idx=force_style_idx, bg_idx=force_bg_idx, slot=eff_slot)
    elif args.video_only:
        if target_date is None:
            target_date = datetime.datetime.now()
        generate_brainteaser_video(target_date, slot=eff_slot)
    else:
        run_all(target_date, force_style=force_style_idx, force_bg=force_bg_idx, teaser_type=args.type, privacy_status=args.privacy, force_video=args.force_video, slot=args.slot)

if __name__ == "__main__":
    main()
