"""
Pulse Vector - Production Brain Teaser Showcase Card Engine (v3.0.0)
Adopts the standardized high-impact format showcase templates into the daily production pipeline:
- High-impact category and archetype badge headers
- Archetype-specific graphical visual structures (3x3 matrix cells, hero formulas,
  suspect dossiers, sequence nodes, scale balance statements, cipher decoders, impostors)
- Sleek option buttons with circular letter badges (A, B, C, D) and zero square brackets
- Contextual clue bar / footer notes
- Dynamic color themes and glowing card borders
- Full 920x1060 Shorts resolution with crisp vector rendering and zero tofu (.notdef) glyphs
"""

import math
import pathlib
import re
from typing import Dict, Any, List, Tuple, Optional
from PIL import Image, ImageDraw, ImageFont

# Vector element helpers
def draw_vector_arrow(
    draw: ImageDraw.ImageDraw,
    x1: float, y: float, x2: float,
    color: Tuple[int, int, int] = (56, 189, 248),
    width: int = 3,
    head_size: int = 10
) -> None:
    """Draws a resolution-independent vector arrow with zero font/glyph dependencies."""
    draw.line([(x1, y), (x2, y)], fill=color, width=width)
    draw.polygon(
        [(x2, y), (x2 - head_size, y - head_size // 2 - 2), (x2 - head_size, y + head_size // 2 + 2)],
        fill=color
    )

def draw_option_button(
    draw: ImageDraw.ImageDraw,
    ox: float, oy: float, b_w: float, b_h: float,
    letter: str, text: str,
    f_bold: ImageFont.ImageFont, f_reg: ImageFont.ImageFont,
    accent: Tuple[int, int, int]
) -> None:
    """Draws a modern option button with a circular letter badge (A, B, C, D) and zero square brackets."""
    # Background pill container
    draw.rounded_rectangle(
        [(ox, oy), (ox + b_w, oy + b_h)],
        radius=16,
        fill=(15, 23, 42, 230),
        outline=(255, 255, 255, 60),
        width=2
    )
    # Circle badge on the left for the letter
    circle_r = 17
    circle_cx = ox + 30
    circle_cy = oy + b_h / 2
    draw.ellipse(
        [(circle_cx - circle_r, circle_cy - circle_r), (circle_cx + circle_r, circle_cy + circle_r)],
        fill=(accent[0], accent[1], accent[2], 65),
        outline=accent,
        width=2
    )
    draw.text((circle_cx, circle_cy), letter.upper(), font=f_bold, fill=(255, 255, 255), anchor="mm")
    
    # Text label cleanly offset
    draw.text((circle_cx + circle_r + 14, circle_cy), text, font=f_reg, fill=(243, 244, 246), anchor="lm")

def map_teaser_data_to_template(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Transforms any parsed brain teaser dictionary into a complete showcase template specification.
    Infers archetype, visual type, badges, accent colors, and structural layout elements.
    """
    raw_archetype = (data.get("archetype") or "").lower().strip()
    series_text = data.get("series", "").strip()
    q_header = data.get("question_header", "Find the missing value:").strip()
    clean_q = re.sub(r'^Q\.\s*', '', q_header, flags=re.IGNORECASE).rstrip(":-").strip()
    if not clean_q.endswith("?"):
        clean_q += "?"
        
    # Extract clean options [(A, val), (B, val), ...]
    raw_options = data.get("options", [])
    parsed_options: List[Tuple[str, str]] = []
    for idx, opt in enumerate(raw_options):
        opt_str = str(opt).strip()
        letter = chr(65 + idx)
        val = opt_str
        m = re.match(r'^(?:\[|\()?([a-dA-D])(?:[\.\)\]]|\b\]|\b\))\s*(.*)', opt_str)
        if m:
            letter = m.group(1).upper()
            val = m.group(2).strip()
        val = re.sub(r'^[\[\(](.+)[\]\)]$', r'\1', val).strip()
        parsed_options.append((letter, val))
        
    if not parsed_options:
        parsed_options = [("A", "Option A"), ("B", "Option B"), ("C", "Option C"), ("D", "Option D")]

    tmpl: Dict[str, Any] = {
        "question": clean_q,
        "options": parsed_options,
        "footer_note": "Hint: Analyze the relationship between given values.",
        "accent_color": (56, 189, 248),
        "card_bg": (15, 23, 42, 235),
        "badge": "LOGICAL REASONING CHALLENGE",
        "type": "scenario_riddle",
        "lines": [series_text] if series_text else []
    }

    # 1. 3x3 Grid / Matrix
    if raw_archetype == "grid" or data.get("grid"):
        grid = data.get("grid")
        if not grid:
            # Fallback parse 3x3 from series
            grid_rows = []
            for line in series_text.splitlines():
                cells = [c.strip() for c in re.split(r'[\s|,]+', line.replace('[', '').replace(']', '')) if c.strip()]
                if len(cells) == 3:
                    grid_rows.append(cells)
            if len(grid_rows) == 3:
                grid = grid_rows
        if grid:
            tmpl.update({
                "type": "matrix_cells",
                "grid": grid,
                "badge": "MATRIX LOGIC // LEVEL: MEDIUM",
                "accent_color": (56, 189, 248),  # Sky blue
                "card_bg": (15, 23, 42, 235),
                "footer_note": "Hint: Check row and column interactions."
            })
            return tmpl

    # 2. Detective / Whodunit / Alibi Contradiction
    if raw_archetype == "detective" or data.get("suspects") or "lying" in clean_q.lower() or "alibi" in series_text.lower():
        suspects = data.get("suspects")
        if not suspects:
            suspects = []
            for l in series_text.splitlines():
                if ":" in l:
                    p = l.split(":", 1)
                    suspects.append((p[0].strip(), p[1].strip().strip('"').strip("'")))
                elif l.strip():
                    suspects.append((f"Suspect {len(suspects)+1}", l.strip()))
        if suspects:
            tmpl.update({
                "type": "detective_dossier",
                "suspects": suspects[:3],
                "badge": "CASE DOSSIER // SPOT THE CONTRADICTION",
                "accent_color": (244, 63, 94),  # Rose
                "card_bg": (25, 18, 30, 235),
                "footer_note": "Who is caught in a direct physical contradiction?"
            })
            return tmpl

    # 3. Hero Formula / Order of Operations / BODMAS
    if raw_archetype == "formula" or any(op in series_text for op in ["×", "÷", "+", "-", "*", "/"]) and "=" in series_text:
        tmpl.update({
            "type": "hero_formula",
            "formula": series_text,
            "badge": "ORDER OF OPERATIONS TRAP",
            "accent_color": (239, 68, 68),  # Crimson Red
            "card_bg": (35, 15, 20, 235),
            "footer_note": "Warning: Apply standard BODMAS / PEMDAS precedence rules!"
        })
        return tmpl

    # 4. Sequence & Progression Nodes
    if raw_archetype == "sequence" or data.get("sequence_nodes") or "->" in series_text or "," in series_text:
        nodes = data.get("sequence_nodes")
        if not nodes:
            nodes = [t.strip() for t in re.split(r'->|➔|,|\s{2,}', series_text) if t.strip()]
        if len(nodes) >= 3:
            tmpl.update({
                "type": "sequence_nodes",
                "nodes": nodes[:6],
                "badge": "NUMBER SERIES CHALLENGE",
                "accent_color": (59, 130, 246),  # Blue
                "card_bg": (15, 25, 45, 235),
                "footer_note": "Pattern clue: Look at step interval progression."
            })
            return tmpl

    # 5. Scales & Balance
    if raw_archetype == "scale" or "scale" in series_text.lower() or "balance" in clean_q.lower() or "weight" in clean_q.lower():
        lines = [l.strip() for l in series_text.splitlines() if l.strip()]
        tmpl.update({
            "type": "scale_balance",
            "lines": lines if lines else [series_text],
            "badge": "BALANCE SCALE EQUILIBRIUM",
            "accent_color": (16, 185, 129),  # Emerald Green
            "card_bg": (15, 30, 22, 235),
            "footer_note": "Substitute equivalent weights to solve the final scale."
        })
        return tmpl

    # 6. Odd One Out
    if raw_archetype == "oddone" or "odd" in clean_q.lower() or "impostor" in clean_q.lower():
        items = [i.strip() for i in re.split(r'[,|\s]+', series_text) if i.strip()]
        if len(items) >= 4:
            tmpl.update({
                "type": "odd_one_out",
                "items": items[:4],
                "badge": "SPOT THE ODD ONE OUT",
                "accent_color": (168, 85, 247),  # Purple
                "card_bg": (25, 18, 40, 235),
                "footer_note": "Which item breaks the hidden mathematical rule?"
            })
            return tmpl

    # 7. Cipher / Decoder Box
    if raw_archetype == "cipher" or "cipher" in clean_q.lower() or "code" in clean_q.lower():
        lines = [l.strip() for l in series_text.splitlines() if l.strip()]
        tmpl.update({
            "type": "cipher_box",
            "lines": lines if lines else [series_text],
            "badge": "DECODE THE CIPHER",
            "accent_color": (236, 72, 153),  # Pink
            "card_bg": (35, 18, 30, 235),
            "footer_note": "Rule: Letter values follow alphabet positions (A=1...)"
        })
        return tmpl

    # 8. Blood Relations & Pedigree Riddles
    if raw_archetype == "relations" or "mother" in series_text.lower() or "father" in series_text.lower() or "brother" in series_text.lower():
        clean_quote = series_text.strip('\'"')
        tmpl.update({
            "type": "quote_riddle",
            "quote": f'"{clean_quote}"',
            "badge": "BLOOD RELATIONS PUZZLE",
            "accent_color": (245, 158, 11),  # Amber
            "card_bg": (30, 22, 15, 235),
            "footer_note": "Trace the family tree link by link to find the kinship."
        })
        return tmpl

    # 9. General Lateral Scenario Riddle
    lines = [l.strip() for l in series_text.splitlines() if l.strip()]
    tmpl.update({
        "type": "scenario_riddle",
        "lines": lines if lines else [series_text],
        "badge": "LOGICAL DEDUCTION PUZZLE",
        "accent_color": (99, 102, 241),  # Indigo
        "card_bg": (20, 20, 38, 235),
        "footer_note": "Think laterally! The obvious answer is usually a trap."
    })
    return tmpl


def render_showcase_card(
    tmpl_or_data: Dict[str, Any],
    w: int = 920,
    h: int = 1060,
    font_bold_path: Optional[pathlib.Path] = None,
    font_regular_path: Optional[pathlib.Path] = None
) -> Image.Image:
    """
    Renders a 920x1060 showcase card adhering to the official Pulse Vector Format Showcase design:
    - Glowing outer border and accent header line
    - Category & Level badge pill at top
    - High-legibility question statement
    - Graphical archetype hero container
    - Sleek circular option badges (A, B, C, D)
    - Bottom clue bar / footer note
    """
    tmpl = tmpl_or_data if "type" in tmpl_or_data and "accent_color" in tmpl_or_data else map_teaser_data_to_template(tmpl_or_data)
    
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)
    
    accent = tmpl.get("accent_color", (56, 189, 248))
    bg_color = tmpl.get("card_bg", (15, 23, 42, 235))
    
    # Outer Card Background with rounded corners & glowing border
    draw.rounded_rectangle([(0, 0), (w, h)], radius=32, fill=bg_color, outline=(accent[0], accent[1], accent[2], 140), width=3)
    draw.line([(60, 4), (w - 60, 4)], fill=(accent[0], accent[1], accent[2], 220), width=4)
    
    # Fonts
    if not font_bold_path or not font_bold_path.exists():
        font_bold_path = pathlib.Path("fonts/Roboto-Bold.ttf")
    if not font_regular_path or not font_regular_path.exists():
        font_regular_path = pathlib.Path("fonts/Roboto-Regular.ttf")
        
    try:
        f_badge = ImageFont.truetype(str(font_bold_path), 24)
        f_title = ImageFont.truetype(str(font_bold_path), 32)
        f_body = ImageFont.truetype(str(font_regular_path), 26)
        f_body_bold = ImageFont.truetype(str(font_bold_path), 26)
        f_hero = ImageFont.truetype(str(font_bold_path), 44)
        f_grid_num = ImageFont.truetype(str(font_bold_path), 38)
        f_opt_letter = ImageFont.truetype(str(font_bold_path), 24)
        f_opt_text = ImageFont.truetype(str(font_regular_path), 24)
        f_note = ImageFont.truetype(str(font_regular_path), 24)
    except Exception:
        f_badge = f_title = f_body = f_body_bold = f_hero = f_grid_num = f_opt_letter = f_opt_text = f_note = ImageFont.load_default()
        
    # 1. Category & Level Badge
    badge_text = tmpl.get("badge", "LOGICAL REASONING // DAILY")
    b_len = f_badge.getlength(badge_text) if hasattr(f_badge, "getlength") else len(badge_text) * 14
    badge_w = b_len + 44
    badge_x = (w - badge_w) / 2
    badge_y = 35
    draw.rounded_rectangle([(badge_x, badge_y), (badge_x + badge_w, badge_y + 44)], radius=22, fill=(accent[0], accent[1], accent[2], 55), outline=accent, width=2)
    draw.text((badge_x + 22, badge_y + 8), badge_text, font=f_badge, fill=(255, 255, 255))
    
    # 2. Question Context Header
    q_text = tmpl.get("question", "Solve the puzzle:")
    draw.text((w / 2, 115), q_text, font=f_title, fill=(243, 244, 246), anchor="mt")
    
    # 3. Main Hero Area (Y: 180 to 540)
    t_type = tmpl.get("type", "scenario_riddle")
    
    if t_type == "matrix_cells":
        grid = tmpl.get("grid", [["?", " ", " "], [" ", " ", " "], [" ", " ", " "]])
        c_w, c_h = 130, 95
        gap_x, gap_y = 25, 18
        tot_w = 3 * c_w + 2 * gap_x
        start_x = (w - tot_w) / 2
        for r_idx, row in enumerate(grid[:3]):
            r_y = 190 + r_idx * (c_h + gap_y)
            for c_idx, val in enumerate(row[:3]):
                cx = start_x + c_idx * (c_w + gap_x)
                is_target = "?" in str(val)
                fill_c = (accent[0], accent[1], accent[2], 70) if is_target else (30, 41, 59, 190)
                border_c = accent if is_target else (255, 255, 255, 70)
                draw.rounded_rectangle([(cx, r_y), (cx + c_w, r_y + c_h)], radius=18, fill=fill_c, outline=border_c, width=3 if is_target else 2)
                f_color = accent if is_target else (255, 255, 255)
                draw.text((cx + c_w / 2, r_y + c_h / 2), str(val), font=f_grid_num, fill=f_color, anchor="mm")

    elif t_type == "matrix_pills":
        rows = tmpl.get("rows", [[" ", " ", " "], [" ", " ", " "], [" ", " ", " "]])
        p_w, p_h = 160, 75
        gap_x, gap_y = 30, 20
        total_w = 3 * p_w + 2 * gap_x
        start_x = (w - total_w) / 2
        for r_idx, row in enumerate(rows[:3]):
            r_y = 195 + r_idx * (p_h + gap_y)
            for c_idx, val in enumerate(row[:3]):
                c_x = start_x + c_idx * (p_w + gap_x)
                is_target = "?" in str(val)
                p_border = accent if is_target else (255, 255, 255, 80)
                p_fill = (accent[0], accent[1], accent[2], 65) if is_target else (30, 41, 59, 180)
                draw.rounded_rectangle([(c_x, r_y), (c_x + p_w, r_y + p_h)], radius=18, fill=p_fill, outline=p_border, width=3 if is_target else 2)
                f_color = accent if is_target else (255, 255, 255)
                draw.text((c_x + p_w / 2, r_y + p_h / 2), str(val), font=f_hero, fill=f_color, anchor="mm")

    elif t_type == "hero_formula":
        formula = tmpl.get("formula", "Equation = ?")
        f_box_w = 760
        f_box_h = 130
        bx = (w - f_box_w) / 2
        by = 240
        draw.rounded_rectangle([(bx, by), (bx + f_box_w, by + f_box_h)], radius=24, fill=(15, 23, 42, 210), outline=accent, width=3)
        draw.text((w / 2, by + f_box_h / 2), formula, font=f_hero, fill=accent, anchor="mm")

    elif t_type == "detective_dossier":
        suspects = tmpl.get("suspects", [])
        for idx, (name, alibi) in enumerate(suspects[:3]):
            s_y = 190 + idx * 88
            draw.rounded_rectangle([(60, s_y), (w - 60, s_y + 75)], radius=16, fill=(15, 23, 42, 210), outline=accent if idx == 0 else (255, 255, 255, 45), width=2)
            draw.text((85, s_y + 24), str(name), font=f_body_bold, fill=accent if idx == 0 else (255, 255, 255), anchor="lm")
            draw.text((85, s_y + 52), f'"{alibi}"', font=f_body, fill=(209, 213, 219), anchor="lm")

    elif t_type == "sequence_nodes":
        nodes = tmpl.get("nodes", ["1", "2", "3", "?"])
        n_w, n_h = 90, 80
        gap = 45
        total_w = len(nodes) * n_w + (len(nodes) - 1) * gap
        start_x = (w - total_w) / 2
        n_y = 240
        for idx, n in enumerate(nodes):
            nx = start_x + idx * (n_w + gap)
            is_target = "?" in str(n)
            n_border = accent if is_target else (255, 255, 255, 80)
            n_fill = (accent[0], accent[1], accent[2], 70) if is_target else (30, 41, 59, 190)
            draw.rounded_rectangle([(nx, n_y), (nx + n_w, n_y + n_h)], radius=20, fill=n_fill, outline=n_border, width=3 if is_target else 2)
            draw.text((nx + n_w / 2, n_y + n_h / 2), str(n), font=f_hero, fill=accent if is_target else (255, 255, 255), anchor="mm")
            if idx < len(nodes) - 1:
                ax1 = nx + n_w + 8
                ax2 = ax1 + gap - 16
                draw_vector_arrow(draw, ax1, n_y + n_h / 2, ax2, accent, width=3)

    elif t_type == "scale_balance":
        lines = tmpl.get("lines", [])
        for idx, l in enumerate(lines[:3]):
            l_y = 200 + idx * 80
            is_target = "?" in str(l)
            draw.rounded_rectangle([(70, l_y), (w - 70, l_y + 65)], radius=16, fill=(30, 41, 59, 180), outline=accent if is_target else (255, 255, 255, 45), width=2)
            draw.text((w / 2, l_y + 32), str(l), font=f_title, fill=accent if is_target else (243, 244, 246), anchor="mm")

    elif t_type == "cipher_box":
        lines = tmpl.get("lines", [])
        for idx, l in enumerate(lines[:3]):
            l_y = 200 + idx * 75
            is_target = "target" in str(l).lower() or "?" in str(l)
            draw.rounded_rectangle([(70, l_y), (w - 70, l_y + 62)], radius=16, fill=(30, 41, 59, 180), outline=accent if is_target else (255, 255, 255, 45), width=2)
            draw.text((w / 2, l_y + 31), str(l), font=f_title, fill=accent if is_target else (243, 244, 246), anchor="mm")

    elif t_type == "odd_one_out":
        items = tmpl.get("items", ["A", "B", "C", "D"])
        box_w, box_h = 170, 95
        gap = 35
        total_w = len(items) * box_w + (len(items) - 1) * gap
        start_x = (w - total_w) / 2
        by = 240
        for idx, item in enumerate(items[:4]):
            ix = start_x + idx * (box_w + gap)
            draw.rounded_rectangle([(ix, by), (ix + box_w, by + box_h)], radius=20, fill=(30, 41, 59, 200), outline=(255, 255, 255, 70), width=2)
            draw.text((ix + box_w / 2, by + box_h / 2), str(item), font=f_hero, fill=(255, 255, 255), anchor="mm")

    elif t_type == "quote_riddle":
        quote = tmpl.get("quote", "")
        q_box_w = 780
        q_box_h = 130
        bx = (w - q_box_w) / 2
        by = 220
        draw.rounded_rectangle([(bx, by), (bx + q_box_w, by + q_box_h)], radius=22, fill=(30, 41, 59, 210), outline=accent, width=2)
        draw.text((w / 2, by + q_box_h / 2), quote, font=f_title, fill=accent, anchor="mm")

    else:
        # Default scenario riddle
        lines = tmpl.get("lines", [])
        for idx, l in enumerate(lines[:4]):
            l_y = 220 + idx * 65
            draw.text((w / 2, l_y), str(l), font=f_title, fill=(243, 244, 246), anchor="mt")

    # 4. Footer Note / Clue Bar
    note_text = tmpl.get("footer_note", "Hint: Analyze the relationship between given values.")
    draw.rounded_rectangle([(60, 560), (w - 60, 615)], radius=14, fill=(15, 23, 42, 160), outline=(255, 255, 255, 30), width=1)
    draw.text((w / 2, 587), note_text, font=f_note, fill=(209, 213, 219), anchor="mm")

    # 5. Options: Dynamic Layout (1 column if long text > 18 chars, 2x2 grid if short text)
    options = tmpl.get("options", [("A", "Option A"), ("B", "Option B"), ("C", "Option C"), ("D", "Option D")])
    max_len = max(len(str(opt_text)) for _, opt_text in options) if options else 0
    use_single_column = max_len > 18 or len(options) != 4

    if use_single_column:
        b_w = w - 140
        b_h = 58
        start_y = 650
        gap_y = 12
        for idx, (letter, opt_text) in enumerate(options[:4]):
            oy = start_y + idx * (b_h + gap_y)
            draw_option_button(draw, 70, oy, b_w, b_h, letter, str(opt_text), f_opt_letter, f_opt_text, accent)
    else:
        b_w = (w - 180) // 2
        b_h = 70
        gap_x = 24
        gap_y = 18
        opt_y = 660
        positions = [
            (70, opt_y),
            (70 + b_w + gap_x, opt_y),
            (70, opt_y + b_h + gap_y),
            (70 + b_w + gap_x, opt_y + b_h + gap_y)
        ]
        for idx, (letter, opt_text) in enumerate(options[:4]):
            ox, oy = positions[idx]
            draw_option_button(draw, ox, oy, b_w, b_h, letter, str(opt_text), f_opt_letter, f_opt_text, accent)

    draw.text((w / 2, h - 35), "PULSE VECTOR // DAILY BRAIN TEASER", font=f_note, fill=(156, 163, 175, 160), anchor="mm")
    return card
