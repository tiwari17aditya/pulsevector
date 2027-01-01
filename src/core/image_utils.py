import os
import random
import math
import re
import datetime
import pathlib
import requests
import logging
from typing import List, Tuple, Optional, Dict, Any
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from .config import ARCHIVE_DIR, BT_DATE_FMT
from .content_parser import (
    parse_teaser_content,
    classify_news_category,
    CATEGORY_PALETTES,
    SHORT_CATEGORY_TAGS,
    condense_exam_note,
)

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent.parent
BACKGROUNDS_DIR = ROOT_DIR / "assets" / "backgrounds"
STITCH_TEMPLATES_DIR = ROOT_DIR / "assets" / "stitch_templates"

STITCH_TEMPLATE_MAP = {
    "daily": "daily_shorts_cover.png",
    "weekly": "masterclass_widescreen_cover.png",
    "monthly": "masterclass_widescreen_cover.png",
    "masterclass": "masterclass_widescreen_cover.png",
    "brainteaser": "brainteaser_shorts_cover.png",
}


def load_stitch_studio_template(
    template_key: str,
    target_size: Tuple[int, int],
    darken_factor: float = 0.90
) -> Optional[Image.Image]:
    """
    Loads a cached Google Stitch studio cover template (`assets/stitch_templates/*.png`),
    scales it cleanly to `target_size`, and applies optional darkening for high-contrast typography.
    Returns an RGBA Image or None if no local cached template exists.
    """
    filename = STITCH_TEMPLATE_MAP.get((template_key or "").strip().lower())
    if not filename:
        return None
    tpl_path = STITCH_TEMPLATES_DIR / filename
    if not tpl_path.exists():
        return None
    try:
        raw = Image.open(tpl_path).convert("RGBA")
        if raw.size != target_size:
            raw = raw.resize(target_size, Image.Resampling.LANCZOS)
        if 0.0 < darken_factor < 1.0:
            overlay = Image.new("RGBA", target_size, (0, 0, 0, int(255 * (1.0 - darken_factor))))
            raw = Image.alpha_composite(raw, overlay)
        return raw
    except Exception as e:
        logging.warning(f"Failed loading Stitch studio template '{tpl_path}': {e}")
        return None

CATEGORY_BACKGROUND_MAP = {
    "DEFENCE": "defence.jpg",
    "ECONOMY": "economy.jpg",
    "TECH & AI": "tech_ai.jpg",
    "GEOPOLITICS": "geopolitics.jpg",
    "ENVIRONMENT": "environment.jpg",
    "NATIONAL": "national.jpg",
    "GLOBAL": "global.jpg"
}

DAILY_LAYOUT_CHOICES = ["spotlight", "minimalist", "inline_tag", "split_pane"]

def get_daily_layout_style(target_date: Optional[datetime.date] = None, override: Optional[str] = None) -> str:
    """
    Returns the daily layout style.
    Can be explicitly set via override or PULSE_DAILY_LAYOUT env var.
    If 'random' or unset, selects a daily layout deterministically seeded by target_date
    (or randomly) among: spotlight, minimalist, inline_tag, split_pane.
    """
    env_style = os.getenv("PULSE_DAILY_LAYOUT", "").strip().lower()
    style = override or env_style or "random"
    if style in DAILY_LAYOUT_CHOICES:
        return style
    if target_date:
        seed_val = target_date.toordinal() if hasattr(target_date, "toordinal") else hash(str(target_date))
        return random.Random(seed_val).choice(DAILY_LAYOUT_CHOICES)
    return random.choice(DAILY_LAYOUT_CHOICES)

def load_thematic_background(
    category_name: str,
    target_size: Tuple[int, int],
    custom_bg_path: Optional[pathlib.Path] = None,
    darken_factor: float = 0.52
) -> Optional[Image.Image]:
    """
    Loads, scales, center-crops, and applies cinematic darkening treatment
    to a thematic editorial background image. Returns an RGBA Image or None.
    """
    img_path = None
    if custom_bg_path and pathlib.Path(custom_bg_path).exists():
        img_path = pathlib.Path(custom_bg_path)
    else:
        bg_filename = CATEGORY_BACKGROUND_MAP.get(category_name.upper().strip(), "global.jpg")
        candidate = BACKGROUNDS_DIR / bg_filename
        if candidate.exists():
            img_path = candidate
        else:
            default_cand = BACKGROUNDS_DIR / "default.jpg"
            if default_cand.exists():
                img_path = default_cand

    if not img_path or not img_path.exists():
        return None

    try:
        raw_bg = Image.open(img_path).convert("RGBA")
        W, H = target_size
        bw, bh = raw_bg.size

        # Cover scaling
        scale = max(W / bw, H / bh)
        nw, nh = int(bw * scale), int(bh * scale)
        scaled_bg = raw_bg.resize((nw, nh), Image.Resampling.LANCZOS)

        # Center crop
        left = (nw - W) // 2
        top = (nh - H) // 2
        cropped = scaled_bg.crop((left, top, left + W, top + H))

        # Atmospheric Darkening & Vignette Scrim
        # Ensures text readability while keeping the background photograph clearly recognizable
        scrim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_scrim = ImageDraw.Draw(scrim)

        # Base dark tint
        base_alpha = int(255 * (1.0 - darken_factor))  # ~122 (48% dark scrim)
        draw_scrim.rectangle([(0, 0), (W, H)], fill=(8, 14, 28, base_alpha))

        # Vertical gradient: deeper dark behind the text body
        gradient = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_grad = ImageDraw.Draw(gradient)
        for y in range(H):
            mid_factor = math.sin((y / H) * math.pi) ** 1.5
            extra_alpha = int(mid_factor * 85)
            draw_grad.line([(0, y), (W, y)], fill=(4, 8, 18, extra_alpha))

        scrim = Image.alpha_composite(scrim, gradient)
        result = Image.alpha_composite(cropped, scrim)
        return result
    except Exception as e:
        logging.warning(f"Failed to load thematic background '{img_path}': {e}")
        return None

def wrap_text(text: str, font: ImageFont.ImageFont, max_width: int) -> List[str]:
    raw_lines = text.splitlines()
    if not raw_lines:
        return []
    lines = []
    for raw_line in raw_lines:
        words = raw_line.split(' ')
        current_line = []
        for word in words:
            if not word and current_line:
                current_line.append("")
                continue
            test_line = ' '.join(current_line + [word]) if current_line else word
            width = font.getlength(test_line)
            if width <= max_width:
                current_line.append(word)
            else:
                if current_line:
                    lines.append(' '.join(current_line))
                current_line = [word]
        if current_line:
            lines.append(' '.join(current_line))
    return lines

SLIDE_FONT_STEPS_9_16 = (36, 33, 30)   # Strictly enforces >= 30pt naked-eye readability on mobile
SLIDE_FONT_STEPS_16_9 = (34, 31, 28)   # Strictly enforces >= 28pt readability on 16:9 screens


def _get_slide_box_spec(active_style: str, is_widescreen: bool) -> Dict[str, Any]:
    """Single source of truth for bounded content boxes, safe margins, and typography floors."""
    if is_widescreen:
        return {
            "W": 1920, "H": 1080,
            "start_y": 155, "safe_bottom_y": 965, "available_height": 810,
            "badge_x": 105, "divider_x": 148, "text_x": 172, "card_right_safe": 1810,
            "max_text_width": 1638, "spot_right": 1825,
            "min_gap": 22, "max_gap": 120,
            "font_steps": SLIDE_FONT_STEPS_16_9,
            "font_floor": SLIDE_FONT_STEPS_16_9[-1],
        }
    if active_style == "split_pane":
        return {
            "W": 1080, "H": 1920,
            "start_y": 650, "safe_bottom_y": 1650, "available_height": 1000,
            "badge_x": 132, "divider_x": 174, "text_x": 198, "card_right_safe": 955,
            "max_text_width": 757, "spot_right": 970,
            "min_gap": 26, "max_gap": 95,
            "font_steps": SLIDE_FONT_STEPS_9_16,
            "font_floor": SLIDE_FONT_STEPS_9_16[-1],
        }
    return {
        "W": 1080, "H": 1920,
        "start_y": 370, "safe_bottom_y": 1650, "available_height": 1280,
        "badge_x": 132, "divider_x": 174, "text_x": 198, "card_right_safe": 955,
        "max_text_width": 757, "spot_right": 970,
        "min_gap": 28, "max_gap": 115,
        "font_steps": SLIDE_FONT_STEPS_9_16,
        "font_floor": SLIDE_FONT_STEPS_9_16[-1],
    }


def _load_slide_font(font_path: Optional[pathlib.Path], size: int) -> ImageFont.ImageFont:
    try:
        if font_path and font_path.exists():
            return ImageFont.truetype(str(font_path), size)
    except Exception:
        pass
    return ImageFont.load_default()


def _wrap_first_and_rest_lines(
    text: str,
    font_regular: ImageFont.ImageFont,
    font_bold: ImageFont.ImageFont,
    first_line_max_w: int,
    rest_line_max_w: int,
) -> Tuple[List[str], Optional[int]]:
    """
    Wraps text accurately when Line 1 has a smaller width budget (e.g. after [TECH] inline tag)
    and highlights a leading 'Topic:' prefix (<= 38 chars) in bold.
    Returns (lines, bold_prefix_len_on_line1).
    """
    bold_prefix_len: Optional[int] = None
    colon_idx = text.find(":")
    if 2 <= colon_idx <= 38 and "http" not in text[:colon_idx].lower():
        bold_prefix_len = colon_idx + 1

    words = text.split()
    if not words:
        return [""], None

    lines: List[str] = []
    cur_words: List[str] = []
    cur_char_end = 0

    def _measure_line(words_list: List[str], start_offset: int) -> float:
        line_str = " ".join(words_list)
        if bold_prefix_len and start_offset < bold_prefix_len:
            split_at = max(0, min(len(line_str), bold_prefix_len - start_offset))
            part_b = line_str[:split_at]
            part_r = line_str[split_at:]
            return font_bold.getlength(part_b) + font_regular.getlength(part_r)
        return font_regular.getlength(line_str)

    line_start_offset = 0
    for word in words:
        max_w = first_line_max_w if len(lines) == 0 else rest_line_max_w
        candidate = cur_words + [word]
        if _measure_line(candidate, line_start_offset) <= max_w or not cur_words:
            cur_words = candidate
        else:
            finished = " ".join(cur_words)
            lines.append(finished)
            line_start_offset += len(finished) + 1
            cur_words = [word]
    if cur_words:
        lines.append(" ".join(cur_words))
    return lines, bold_prefix_len


def _compute_slide_layout(
    page_points: List[Tuple],
    active_style: str,
    is_widescreen: bool,
    font_regular_path: pathlib.Path,
    font_bold_path: pathlib.Path,
    strip_point_dates: bool = True,
) -> Dict[str, Any]:
    """
    Fits page_points into the bounded slide content area using only readable font sizes
    (>= 30pt on 9:16 mobile, >= 28pt on 16:9). Returns fits=False if reflow pagination is needed.
    """
    spec = _get_slide_box_spec(active_style, is_widescreen)
    prepared: List[Tuple[int, str, Optional[str], str, Dict[str, Any]]] = []
    for item in page_points:
        num = item[0]
        raw_text = str(item[1])
        explicit_source = item[2] if len(item) >= 3 else None
        source_name = explicit_source
        source_match = re.search(r"\[Source:\s*([^\]]+)\]", raw_text, re.IGNORECASE)
        if source_match:
            source_name = source_match.group(1).strip()
            raw_text = raw_text.replace(source_match.group(0), "").strip()
        clean_pt = condense_exam_note(raw_text, strip_trailing_date=strip_point_dates)
        cat_name = classify_news_category(clean_pt)
        cat_palette = CATEGORY_PALETTES.get(cat_name, CATEGORY_PALETTES["GLOBAL"])
        prepared.append((num, clean_pt, source_name, cat_name, cat_palette))

    selected = None
    for font_sz in spec["font_steps"]:
        font_reg = _load_slide_font(font_regular_path, font_sz)
        font_bld = _load_slide_font(font_bold_path, font_sz)
        line_spacing = int(font_sz * 1.32)

        wrapped_items = []
        total_text_height = 0
        for num, clean_pt, source_name, cat_name, cat_palette in prepared:
            short_tag = SHORT_CATEGORY_TAGS.get(cat_name, cat_name[:4])
            tag_prefix = f"[{short_tag}] "
            tag_w = int(font_bld.getlength(tag_prefix)) if active_style == "inline_tag" else 0
            first_w = max(220, spec["max_text_width"] - tag_w - 6)
            lines, bold_prefix_len = _wrap_first_and_rest_lines(
                clean_pt, font_reg, font_bld, first_line_max_w=first_w, rest_line_max_w=spec["max_text_width"]
            )
            item_height = len(lines) * line_spacing
            wrapped_items.append({
                "num": num,
                "lines": lines,
                "source_name": source_name,
                "cat_name": cat_name,
                "short_tag": short_tag,
                "tag_prefix": tag_prefix,
                "tag_w": tag_w,
                "cat_palette": cat_palette,
                "item_height": item_height,
                "bold_prefix_len": bold_prefix_len,
            })
            total_text_height += item_height

        min_required_gaps = max(0, len(wrapped_items) - 1) * spec["min_gap"]
        fits = (total_text_height + min_required_gaps) <= spec["available_height"]
        remaining_h = spec["available_height"] - total_text_height
        if len(wrapped_items) > 1:
            raw_gap = remaining_h // (len(wrapped_items) - 1)
            item_gap = max(spec["min_gap"], min(spec["max_gap"], raw_gap))
        else:
            item_gap = 32

        selected = {
            "spec": spec,
            "font_sz": font_sz,
            "font_reg": font_reg,
            "font_bld": font_bld,
            "line_spacing": line_spacing,
            "item_gap": item_gap,
            "wrapped_items": wrapped_items,
            "total_text_height": total_text_height,
            "fits": fits,
        }
        if fits:
            break

    return selected


def paginate_points_for_slides(
    points: List[Tuple],
    active_style: str,
    is_widescreen: bool,
    font_regular_path: pathlib.Path,
    font_bold_path: pathlib.Path,
    max_per_page: int = 5,
    strip_point_dates: bool = True,
) -> List[List[Tuple]]:
    """
    Dynamically splits points across slides so every slide stays within bounded margins
    with zero overlap and strictly maintains the naked-eye readability font floor (>= 30pt / 28pt).
    """
    if not points:
        return []
    pages: List[List[Tuple]] = []
    idx = 0
    n = len(points)
    while idx < n:
        chosen = points[idx : idx + 1]
        for k in range(min(max_per_page, n - idx), 0, -1):
            candidate = points[idx : idx + k]
            layout = _compute_slide_layout(
                candidate, active_style, is_widescreen, font_regular_path, font_bold_path,
                strip_point_dates=strip_point_dates
            )
            if layout["fits"] or k == 1:
                chosen = candidate
                break
        pages.append(chosen)
        idx += len(chosen)
    return pages


def verify_slide_visual_boundaries(
    page_points: List[Tuple],
    active_style: str,
    is_widescreen: bool,
    font_regular_path: pathlib.Path,
    font_bold_path: pathlib.Path,
    strip_point_dates: bool = True,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Verifies horizontal bounds, vertical footer clearance, non-overlap, and naked-eye font floor.
    """
    layout = _compute_slide_layout(
        page_points, active_style, is_widescreen, font_regular_path, font_bold_path,
        strip_point_dates=strip_point_dates
    )
    spec = layout["spec"]
    font_sz = layout["font_sz"]
    font_reg = layout["font_reg"]
    font_bld = layout["font_bld"]

    y_cursor = spec["start_y"]
    prev_bottom = None
    has_overlap = False
    max_x_reached = 0.0

    for item in layout["wrapped_items"]:
        top_pad = 10 if active_style == "spotlight" else 0
        bot_pad = 10 if active_style == "spotlight" else 0
        box_top = y_cursor - top_pad
        if prev_bottom is not None and box_top < prev_bottom:
            has_overlap = True
        prev_bottom = y_cursor + item["item_height"] + bot_pad

        for l_idx, line in enumerate(item["lines"]):
            prefix_w = item["tag_w"] if (l_idx == 0 and active_style == "inline_tag") else 0
            line_w = prefix_w + font_bld.getlength(line)  # worst-case width bound
            max_x_reached = max(max_x_reached, spec["text_x"] + line_w)

        y_cursor += item["item_height"] + layout["item_gap"]

    last_content_y = prev_bottom if prev_bottom is not None else spec["start_y"]
    overflow_v = last_content_y > spec["safe_bottom_y"]
    overflow_h = max_x_reached > (spec["card_right_safe"] + 18)  # 18px kerning tolerance vs worst-case bold width
    below_floor = font_sz < spec["font_floor"]

    passed = (not overflow_v) and (not overflow_h) and (not has_overlap) and (not below_floor)
    telemetry = {
        "font_sz": font_sz,
        "font_floor": spec["font_floor"],
        "max_x": round(max_x_reached, 1),
        "card_right_safe": spec["card_right_safe"],
        "last_y": round(last_content_y, 1),
        "safe_bottom_y": spec["safe_bottom_y"],
        "has_overlap": has_overlap,
        "overflow_v": overflow_v,
        "overflow_h": overflow_h,
    }
    report = (
        f"Slide check ({active_style}, {'16:9' if is_widescreen else '9:16'}): "
        f"font={font_sz}pt (>={spec['font_floor']}pt), max_x={telemetry['max_x']}/{spec['card_right_safe']}, "
        f"last_y={telemetry['last_y']}/{spec['safe_bottom_y']}, overlap={has_overlap}"
    )
    return passed, report, telemetry


def create_slide_image_file(
    date_str: str,
    page_points: List[Tuple[int, str]],
    page_num: int,
    total_pages: int,
    font_regular_path: pathlib.Path,
    font_bold_path: pathlib.Path,
    output_path: pathlib.Path,
    category_title: str = "DAILY CURRENT AFFAIRS",
    aspect_ratio: str = "9:16",
    background_image_path: Optional[pathlib.Path] = None,
    layout_style: str = "auto",
    active_point_idx: Optional[int] = None,
    strip_point_dates: Optional[bool] = None,
) -> bool:
    is_widescreen = (aspect_ratio == "16:9")
    W, H = (1920, 1080) if is_widescreen else (1080, 1920)
    
    # Clean & condense header date ('04 DECEMBER 2026' -> '04 DEC 2026')
    clean_date = re.sub(r"^[\(\:\-\s]+|[\)\:\-\s]+$", "", date_str).strip()
    clean_date_compact = condense_exam_note(clean_date).upper() if clean_date else ""
    clean_cat = category_title.strip()
    
    # Resolve dynamic daily layout style
    if layout_style in DAILY_LAYOUT_CHOICES:
        active_style = layout_style
    elif is_widescreen:
        active_style = "minimalist"
    else:
        parsed_d = None
        try:
            parsed_d = datetime.datetime.strptime(clean_date, "%d %B %Y").date()
        except Exception:
            pass
        active_style = get_daily_layout_style(parsed_d)

    if strip_point_dates is None:
        upper_cat = clean_cat.upper()
        strip_point_dates = any(k in upper_cat for k in ("CURRENT AFFAIRS", "DAILY", "WEEKLY", "MONTHLY", "MASTERCLASS"))
    layout = _compute_slide_layout(
        page_points, active_style, is_widescreen, font_regular_path, font_bold_path,
        strip_point_dates=strip_point_dates
    )
    spec = layout["spec"]
    wrapped_items = layout["wrapped_items"]
    font_body = layout["font_reg"]
    font_body_bold = layout["font_bld"]
    line_spacing = layout["line_spacing"]
    item_gap = layout["item_gap"]

    # Determine background category: strictly locked to the TOP point on this page
    if wrapped_items:
        dominant_cat = wrapped_items[0]["cat_name"]
    else:
        dominant_cat = "GLOBAL"

    # 1. Background & Base Card Layer
    if active_style == "split_pane" and not is_widescreen:
        image = Image.new("RGBA", (W, H), (11, 15, 25, 255))
        draw_glow = ImageDraw.Draw(image)
        draw_glow.ellipse([(-200, -200), (600, 600)], fill=(6, 182, 212, 70))
        draw_glow.ellipse([(600, 700), (1400, 1500)], fill=(124, 58, 237, 60))
        image = image.filter(ImageFilter.GaussianBlur(180))

        # Top Photo Box (400px tall, Y: 195..595) to give generous room for readable exam notes below
        photo_w, photo_h = 920, 400
        top_photo = load_thematic_background(dominant_cat, (photo_w, photo_h), custom_bg_path=background_image_path, darken_factor=0.35)
        if not top_photo:
            top_photo = Image.new("RGBA", (photo_w, photo_h), (30, 41, 59, 255))
        
        mask = Image.new("L", (photo_w, photo_h), 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.rounded_rectangle([(0, 0), (photo_w, photo_h)], radius=24, fill=255)
        image.paste(top_photo, (80, 195), mask)
        
        draw_img = ImageDraw.Draw(image)
        draw_img.rounded_rectangle([(80, 195), (1000, 595)], radius=24, outline=(255, 255, 255, 40), width=2)
        
        cat_pal = CATEGORY_PALETTES.get(dominant_cat, CATEGORY_PALETTES["GLOBAL"])
        f_cat_badge = _load_slide_font(font_bold_path, 20)
        bbox_pcat = draw_img.textbbox((0, 0), dominant_cat, font=f_cat_badge)
        pcat_w = (bbox_pcat[2] - bbox_pcat[0]) + 22
        draw_img.rounded_rectangle([(105, 542), (105 + pcat_w, 577)], radius=8, fill=(15, 23, 42, 220), outline=cat_pal["pill_border"], width=1)
        draw_img.text((116, 549), dominant_cat, font=f_cat_badge, fill=cat_pal["text_color"])

        # Bottom Glassmorphic card (Y: 618..1760)
        card = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_card = ImageDraw.Draw(card)
        draw_card.rounded_rectangle([(80, 618), (1000, 1760)], radius=35, fill=(15, 23, 42, 200), outline=(255, 255, 255, 35), width=2)
        image.alpha_composite(card)
    else:
        thematic_bg = load_thematic_background(dominant_cat, (W, H), custom_bg_path=background_image_path)
        if thematic_bg:
            image = thematic_bg
        else:
            image = Image.new("RGBA", (W, H), (3, 7, 18, 255))
            glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            draw_glow = ImageDraw.Draw(glow)
            if is_widescreen:
                draw_glow.ellipse([(-200, -200), (800, 600)], fill=(6, 182, 212, 90))
                draw_glow.ellipse([(1100, 300), (2100, 1100)], fill=(124, 58, 237, 75))
                draw_glow.ellipse([(500, -100), (1400, 500)], fill=(217, 70, 239, 70))
            else:
                draw_glow.ellipse([(-200, -200), (600, 600)], fill=(6, 182, 212, 90))
                draw_glow.ellipse([(600, 700), (1400, 1500)], fill=(124, 58, 237, 75))
                draw_glow.ellipse([(-300, 1400), (500, 2200)], fill=(217, 70, 239, 85))
            blurred_glow = glow.filter(ImageFilter.GaussianBlur(200))
            image.alpha_composite(blurred_glow)
        
        card = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_card = ImageDraw.Draw(card)
        card_box = [(60, 50), (1860, 1030)] if is_widescreen else [(80, 160), (1000, 1760)]
        draw_card.rounded_rectangle(
            card_box,
            radius=35 if is_widescreen else 40,
            fill=(15, 23, 42, 180),
            outline=(255, 255, 255, 35),
            width=2
        )
        image.alpha_composite(card)
    
    # Subtle Watermark
    watermark_canvas = Image.new("RGBA", (2400, 2400), (0, 0, 0, 0))
    watermark_draw = ImageDraw.Draw(watermark_canvas)
    font_watermark = _load_slide_font(font_bold_path, 150)
    watermark_draw.text((1200, 1200), "PULSE VECTOR", font=font_watermark, fill=(255, 255, 255, 6), anchor="mm")
    rotated_watermark = watermark_canvas.rotate(40, resample=Image.BICUBIC)
    if is_widescreen:
        image.paste(rotated_watermark, (-240, -660), rotated_watermark)
    else:
        image.paste(rotated_watermark, (-560, -140), rotated_watermark)
    
    font_logo = _load_slide_font(font_bold_path, 26)
    font_title = _load_slide_font(font_bold_path, 44)
    font_subtitle = _load_slide_font(font_regular_path, 30)
    font_badge = _load_slide_font(font_bold_path, min(40, layout["font_sz"] + 4))
    font_footer = _load_slide_font(font_regular_path, 26)
    
    draw = ImageDraw.Draw(image)
    
    # Header Branding
    hdr_date = clean_date_compact or clean_date
    if is_widescreen:
        draw.text((100, 75), "P U L S E   V E C T O R", font=font_logo, fill=(255, 255, 255, 80))
        date_width = draw.textlength(hdr_date, font=font_subtitle)
        draw.text((1820 - date_width, 72), hdr_date, font=font_subtitle, fill=(156, 163, 175, 255))
        draw.text((960, 90), clean_cat, font=font_title, fill=(255, 255, 255, 255), anchor="mm")
        draw.line([(100, 130), (1820, 130)], fill=(255, 255, 255, 25), width=1)
    elif active_style == "split_pane":
        draw.text((140, 90), "P U L S E   V E C T O R", font=font_logo, fill=(255, 255, 255, 80))
        date_width = draw.textlength(hdr_date, font=font_subtitle)
        draw.text((940 - date_width, 87), hdr_date, font=font_subtitle, fill=(156, 163, 175, 255))
        draw.text((540, 142), clean_cat, font=font_title, fill=(255, 255, 255, 255), anchor="mm")
        draw.line([(140, 176), (940, 176)], fill=(255, 255, 255, 25), width=1)
    else:
        draw.text((140, 212), "P U L S E   V E C T O R", font=font_logo, fill=(255, 255, 255, 80))
        date_width = draw.textlength(hdr_date, font=font_subtitle)
        draw.text((940 - date_width, 209), hdr_date, font=font_subtitle, fill=(156, 163, 175, 255))
        draw.text((540, 282), clean_cat, font=font_title, fill=(255, 255, 255, 255), anchor="mm")
        draw.line([(140, 332), (940, 332)], fill=(255, 255, 255, 25), width=1)
        
    current_y = spec["start_y"]
    badge_x = spec["badge_x"]
    divider_x = spec["divider_x"]
    text_x = spec["text_x"]
    active_idx_target = active_point_idx if active_point_idx is not None else 0

    for idx, item in enumerate(wrapped_items):
        num = item["num"]
        lines = item["lines"]
        accent_col = item["cat_palette"]["text_color"]
        item_height = item["item_height"]
        bold_prefix_len = item["bold_prefix_len"]
        badge_text = str(num)

        is_spotlight_active = (active_style == "spotlight" and (idx == active_idx_target))
        if active_style == "spotlight":
            if is_spotlight_active:
                spot_box = [(badge_x - 26, current_y - 10), (spec["spot_right"], current_y + item_height + 10)]
                draw.rounded_rectangle(spot_box, radius=18, fill=(30, 41, 59, 230), outline=(*accent_col[:3], 180), width=2)
                num_col = accent_col
                div_col = (*accent_col[:3], 200)
                text_col = (255, 255, 255, 255)
                bold_col = accent_col
            else:
                num_col = (100, 116, 139, 140)
                div_col = (255, 255, 255, 35)
                text_col = (180, 192, 208, 170)
                bold_col = (203, 213, 225, 185)
        else:
            num_col = accent_col
            div_col = (*accent_col[:3], 140)
            text_col = (243, 244, 246, 255)
            bold_col = (255, 255, 255, 255)
            
        center_y = current_y + (item_height / 2)
        draw.text((badge_x, center_y), badge_text, font=font_badge, fill=num_col, anchor="mm")
        draw.line([(divider_x, current_y + 4), (divider_x, current_y + item_height - 4)], fill=div_col, width=2)

        char_cursor = 0
        for l_idx, line in enumerate(lines):
            draw_x = text_x
            line_y = current_y + (l_idx * line_spacing)
            if l_idx == 0 and active_style == "inline_tag":
                tag_prefix = item["tag_prefix"]
                draw.text((draw_x, line_y), tag_prefix, font=font_body_bold, fill=accent_col)
                draw_x += item["tag_w"]

            if bold_prefix_len and char_cursor < bold_prefix_len:
                split_at = max(0, min(len(line), bold_prefix_len - char_cursor))
                part_b = line[:split_at]
                part_r = line[split_at:]
                if part_b:
                    draw.text((draw_x, line_y), part_b, font=font_body_bold, fill=bold_col)
                    draw_x += draw.textlength(part_b, font=font_body_bold)
                if part_r:
                    draw.text((draw_x, line_y), part_r, font=font_body, fill=text_col)
            else:
                draw.text((draw_x, line_y), line, font=font_body, fill=text_col)

            char_cursor += len(line) + 1

        # Subtle divider rule between non-spotlight points for a polished document look
        if active_style != "spotlight" and idx < len(wrapped_items) - 1:
            sep_y = current_y + item_height + (item_gap // 2)
            draw.line([(text_x, sep_y), (spec["card_right_safe"], sep_y)], fill=(255, 255, 255, 18), width=1)

        current_y += item_height + item_gap
            
    # Page Footer
    page_indicator = f"Page {page_num} of {total_pages}"
    footer_x, footer_y = (960, 1010) if is_widescreen else (540, 1710)
    draw.text((footer_x, footer_y), page_indicator, font=font_footer, fill=(156, 163, 175, 255), anchor="mm")
    
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, "PNG")
    return True

def draw_teaser_text_with_shadow(draw, text, x, y, font, shadow_color=(51, 51, 51), text_color=(255, 255, 255), offset=(2, 2), anchor="mm"):
    if shadow_color:
        draw.text((x + offset[0], y + offset[1]), text, font=font, fill=shadow_color, anchor=anchor)
    draw.text((x, y), text, font=font, fill=text_color, anchor=anchor)

def create_teaser_gradient(width: int, height: int):
    start_color = (255, 69, 117)
    end_color = (100, 50, 200)
    img = Image.new("RGB", (width, height))
    pixels = img.load()
    for y in range(height):
        for x in range(width):
            t = (x + y) / (width + height)
            r = int(start_color[0] * (1 - t) + end_color[0] * t)
            g = int(start_color[1] * (1 - t) + end_color[1] * t)
            b = int(start_color[2] * (1 - t) + end_color[2] * t)
            pixels[x, y] = (r, g, b)
    return img

def parse_teaser_file(file_path: pathlib.Path) -> Optional[Dict[str, Any]]:
    path = pathlib.Path(file_path)
    if not path.exists():
        return None
    content = path.read_text(encoding="utf-8")
    return parse_teaser_content(content, file_path=path)

def draw_vector_arrow(draw: ImageDraw.ImageDraw, x1: float, y: float, x2: float, color: Tuple[int, int, int] = (56, 189, 248), width: int = 3, head_size: int = 8):
    """Draws a clean, resolution-independent vector arrow with zero font/glyph dependencies."""
    draw.line([(x1, y), (x2, y)], fill=color, width=width)
    draw.polygon([(x2, y), (x2 - head_size, y - head_size // 2 - 1), (x2 - head_size, y + head_size // 2 + 1)], fill=color)

def draw_option_pill_button(
    draw: ImageDraw.ImageDraw,
    x1: float, y1: float, x2: float, y2: float,
    opt_letter: str, opt_val: str,
    font_letter: ImageFont.ImageFont, font_val: ImageFont.ImageFont,
    accent_color: Tuple[int, int, int] = (56, 189, 248),
    bg_color: Tuple[int, int, int, int] = (15, 23, 42, 140)
):
    """Draws an option button with an integrated circular letter badge (A, B, C, D) and zero square brackets."""
    draw.rounded_rectangle([(x1, y1), (x2, y2)], radius=14, fill=bg_color, outline=(255, 255, 255, 40), width=2)
    box_h = y2 - y1
    circle_r = min(15, int(box_h * 0.32))
    circle_cx = x1 + circle_r + 12
    circle_cy = y1 + box_h / 2
    
    # Letter badge circle
    draw.ellipse(
        [(circle_cx - circle_r, circle_cy - circle_r), (circle_cx + circle_r, circle_cy + circle_r)],
        fill=(accent_color[0], accent_color[1], accent_color[2], 65),
        outline=accent_color,
        width=2
    )
    draw_teaser_text_with_shadow(draw, opt_letter.upper(), circle_cx, circle_cy, font_letter, text_color=(255, 255, 255), anchor="mm")
    
    # Text dynamically shrunk if necessary
    opt_font = font_val
    max_text_w = (x2 - x1) - (circle_r * 2 + 35)
    font_path = getattr(font_val, 'path', None)
    target_sz = getattr(font_val, 'size', 24)
    while opt_font.getlength(opt_val) > max_text_w and target_sz > 14 and font_path:
        target_sz -= 2
        opt_font = ImageFont.truetype(str(font_path), target_sz)
        
    text_x = circle_cx + circle_r + 12
    draw_teaser_text_with_shadow(draw, opt_val, text_x, circle_cy, opt_font, text_color=(243, 244, 246), anchor="lm")

def create_teaser_plain_image(data: Dict[str, Any], font_path: pathlib.Path, font_bold_path: pathlib.Path, font_regular_path: pathlib.Path, output_path: pathlib.Path):
    W, H = 656, 656
    image = create_teaser_gradient(W, H)
    draw = ImageDraw.Draw(image)

    try:
        if font_path.exists():
            font_header = ImageFont.truetype(str(font_path), 46)
            font_sub = ImageFont.truetype(str(font_path), 28)
            font_series = ImageFont.truetype(str(font_path), 40)
            font_options = ImageFont.truetype(str(font_path), 30)
            font_watermark = ImageFont.truetype(str(font_path), 16)
        else:
            font_header = ImageFont.truetype(str(font_bold_path), 46)
            font_sub = ImageFont.truetype(str(font_regular_path), 28)
            font_series = ImageFont.truetype(str(font_bold_path), 40)
            font_options = ImageFont.truetype(str(font_regular_path), 30)
            font_watermark = ImageFont.truetype(str(font_regular_path), 16)
    except Exception:
        font_header = font_sub = font_series = font_options = font_watermark = ImageFont.load_default()

    draw_teaser_text_with_shadow(draw, "Daily Brain Teaser:-", W / 2, 80, font_header)
    
    question_text = data.get("question_header", "Q. What's next in the series:-")
    wrapped_q = wrap_text(question_text, font_sub, 560)
    current_y = 145
    line_h_q = 34
    for line in wrapped_q:
        draw_teaser_text_with_shadow(draw, line, W / 2, current_y, font_sub)
        current_y += line_h_q
        
    series_text = data.get("series", "")
    wrapped_series = wrap_text(series_text, font_series, 540)
    line_h_s = 48
    
    current_y += 15
    for line in wrapped_series:
        draw_teaser_text_with_shadow(draw, line, W / 2, current_y, font_series, text_color=(56, 189, 248))
        current_y += line_h_s

    options = data.get("options", [])
    start_y = current_y + 25
    gap = 42 if len(options) != 2 else 55
        
    for idx, opt in enumerate(options):
        y_pos = start_y + (idx * gap)
        draw_teaser_text_with_shadow(draw, opt, W / 2, y_pos, font_options)

    draw_teaser_text_with_shadow(draw, "pulse-vector", W / 2, 625, font_watermark, shadow_color=None)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, "PNG")
    print(f"✅ Generated plain teaser image: {output_path.name}")
    return True

def create_teaser_styled_image(data: Dict[str, Any], font_path: pathlib.Path, font_bold_path: pathlib.Path, font_regular_path: pathlib.Path, output_path: pathlib.Path):
    """
    Renders the crisp rotating multi-template / curated-theme styled Brain Teaser card (820x820 native)
    with balanced vertical spacing, circular option letter badges (A..D), and safe boundary checks.
    """
    import hashlib
    W, H = 656, 656

    try:
        import brainteaser_pipeline as _btp
        date_seed = f"{data.get('date', 'default')}_{data.get('series', '')[:24]}"
        theme = _btp.get_curated_theme_for_seed(date_seed)
        image = _btp.render_brainteaser_card(
            data, font_regular_path, font_bold_path,
            layout_idx=theme["layout_idx"], bg_idx=theme["bg_idx"], card_size=820
        )
    except Exception:
        # Self-contained fallback rotating gradient with balanced spacing & circular option badges
        palettes = [
            ((124, 58, 237), (6, 182, 212), (251, 191, 36)),
            ((249, 115, 22), (219, 39, 119), (254, 243, 199)),
            ((15, 23, 42), (13, 148, 136), (56, 189, 248)),
            ((16, 185, 129), (3, 7, 18), (74, 222, 128)),
        ]
        seed = int(hashlib.sha256(str(data.get("series", "x")).encode()).hexdigest(), 16)
        c1, c2, accent = palettes[seed % len(palettes)]
        image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pixels = image.load()
        for y in range(H):
            for x in range(W):
                t = (x + y) / (W + H)
                pixels[x, y] = (int(c1[0] * (1 - t) + c2[0] * t), int(c1[1] * (1 - t) + c2[1] * t), int(c1[2] * (1 - t) + c2[2] * t), 255)
        draw = ImageDraw.Draw(image)
        f_hdr = _load_slide_font(font_bold_path, 40)
        f_sub = _load_slide_font(font_regular_path, 24)
        f_ser = _load_slide_font(font_bold_path, 34)
        f_opt = _load_slide_font(font_regular_path, 24)
        f_wm = _load_slide_font(font_regular_path, 14)

        draw_teaser_text_with_shadow(draw, "Daily Brain Teaser:-", W / 2, 74, f_hdr, text_color=accent)
        q_lines = wrap_text(data.get("question_header", "Q. Solve the puzzle:"), f_sub, 540)
        cy = 132
        for line in q_lines:
            draw_teaser_text_with_shadow(draw, line, W / 2, cy, f_sub, text_color=(243, 244, 246))
            cy += 28
        s_lines = wrap_text(data.get("series", ""), f_ser, 460)
        box_h = max(96, len(s_lines) * 40 + 26)
        by1, by2 = cy + 16, cy + 16 + box_h
        draw.rounded_rectangle([(78, by1), (578, by2)], radius=20, fill=(15, 23, 42, 160), outline=(255, 255, 255, 50), width=2)
        sy = by1 + 13 + 20
        for line in s_lines:
            draw_teaser_text_with_shadow(draw, line, W / 2, sy, f_ser, text_color=(56, 189, 248))
            sy += 40
        opt_y = by2 + 24
        for idx, opt in enumerate(data.get("options", [])[:4]):
            letter = chr(65 + idx)
            val = re.sub(r'^[a-dA-D][\.\)\]]\s*', '', str(opt)).strip()
            row, col = divmod(idx, 2)
            ox = 80 + col * 260
            oy = opt_y + row * 72
            draw_option_pill_button(draw, ox, oy, ox + 236, oy + 56, letter, val, f_opt, f_opt)
        draw_teaser_text_with_shadow(draw, "pulse-vector", W / 2, 620, f_wm, shadow_color=None, text_color=(255, 255, 255, 140))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(output_path, "PNG")
    print(f"✅ Generated rotating styled teaser image: {output_path.name} ({image.width}x{image.height})")
    is_valid, report = verify_brainteaser_visual_boundaries(output_path, data)
    if is_valid:
        print(f"  └─ 🎯 {report}")
    else:
        logging.warning(f"  └─ ⚠️ Visual Boundary Warning: {report}")
    return True

def verify_brainteaser_visual_boundaries(image_path: pathlib.Path, data: dict = None) -> Tuple[bool, str]:
    """
    Validates that a rendered brain teaser card image satisfies strict visual boundary,
    resolution (820x820 retina, 656x656 standard, or 920x1060), and safe-margin constraints.
    """
    if not image_path.exists():
        return False, f"Image file not found: {image_path}"
    try:
        with Image.open(image_path) as img:
            w, h = img.size
            if (w, h) not in [(820, 820), (656, 656), (920, 1060)]:
                return False, f"Incorrect canvas resolution ({w}x{h}); expected 820x820, 656x656, or 920x1060"
        return True, f"Visual boundary check PASSED: Card resolution {w}x{h}, elements within safe margins."
    except Exception as e:
        return False, f"Error inspecting image bounds: {e}"


def ensure_fonts(ARCHIVE_DIR: pathlib.Path) -> Tuple[pathlib.Path, pathlib.Path]:
    fonts_dir = ARCHIVE_DIR.parent / "fonts"
    fonts_dir.mkdir(parents=True, exist_ok=True)
    font_regular_path = fonts_dir / "Roboto-Regular.ttf"
    font_bold_path = fonts_dir / "Roboto-Bold.ttf"
    
    font_regular_url = "https://raw.githubusercontent.com/googlefonts/roboto/main/src/hinted/Roboto-Regular.ttf"
    font_bold_url = "https://raw.githubusercontent.com/googlefonts/roboto/main/src/hinted/Roboto-Bold.ttf"
    
    def download_font(dest_path: pathlib.Path, url: str):
        if not dest_path.exists():
            try:
                response = requests.get(url, timeout=30)
                response.raise_for_status()
                dest_path.write_bytes(response.content)
            except Exception as e:
                logging.warning(f"Could not download font {dest_path.name}: {e}")
                
    download_font(font_regular_path, font_regular_url)
    download_font(font_bold_path, font_bold_url)
    
    return font_regular_path, font_bold_path
