"""
Pulse Vector - Production Brain Teaser Showcase Card Engine (v3.1.0)
Adopts the standardized high-impact format showcase templates into the daily production pipeline:
- High-impact category and archetype badge headers
- Complete 20-template structural parity (3x3 matrix cells, matrix pills, matrix arrow steps,
  magic square sums, hero formulas, suspect dossiers, sequence nodes, dual progressions,
  scale balance statements, cipher decoders, odd-one-out comparisons, quote & lateral riddles)
- Adaptive text wrapping and font sizing preventing any horizontal or vertical edge clipping
- Sleek option buttons with circular letter badges (A, B, C, D) and zero square brackets
- Contextual clue bar / footer notes
- Dynamic color themes and glowing card borders
- Full 920x1060 Shorts resolution with crisp vector rendering and zero tofu (.notdef) glyphs
"""

import pathlib
import re
from typing import Dict, Any, List, Tuple, Optional
from PIL import Image, ImageDraw, ImageFont


# Typography & Text Fitting Helpers
def _load_font(font_path: Optional[pathlib.Path], size: int) -> ImageFont.ImageFont:
    try:
        if font_path and font_path.exists():
            return ImageFont.truetype(str(font_path), size)
    except Exception:
        pass
    return ImageFont.load_default()


def _text_width(font: ImageFont.ImageFont, text: str) -> float:
    if hasattr(font, "getlength"):
        return font.getlength(text)
    return len(text) * 12.0


def _wrap_lines(text: str, font: ImageFont.ImageFont, max_width: int) -> List[str]:
    """Wraps text cleanly on word boundaries to fit within max_width pixels."""
    lines: List[str] = []
    for raw_line in str(text).splitlines():
        words = raw_line.split()
        if not words:
            continue
        cur = words[0]
        for word in words[1:]:
            candidate = f"{cur} {word}"
            if _text_width(font, candidate) <= max_width:
                cur = candidate
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines or [str(text).strip()]


def _fit_single_line_font(
    text: str,
    font_path: Optional[pathlib.Path],
    max_width: int,
    base_size: int,
    min_size: int = 14
) -> ImageFont.ImageFont:
    """Shrinks font size step-by-step until single-line text fits inside max_width."""
    for sz in range(base_size, min_size - 1, -2):
        font = _load_font(font_path, sz)
        if _text_width(font, text) <= max_width:
            return font
    return _load_font(font_path, min_size)


def _fit_multiline_layout(
    text: str,
    font_path: Optional[pathlib.Path],
    max_width: int,
    max_height: int,
    base_size: int = 32,
    min_size: int = 18,
    max_lines: int = 4
) -> Tuple[ImageFont.ImageFont, List[str], int]:
    """Finds optimal font size, wrapped lines, and line height within a bounding box."""
    for sz in range(base_size, min_size - 1, -2):
        font = _load_font(font_path, sz)
        lines = _wrap_lines(text, font, max_width)
        line_h = int(sz * 1.28)
        if len(lines) <= max_lines and len(lines) * line_h <= max_height:
            return font, lines, line_h
    font = _load_font(font_path, min_size)
    lines = _wrap_lines(text, font, max_width)[:max_lines]
    return font, lines, int(min_size * 1.28)


# Vector Element Helpers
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
    accent: Tuple[int, int, int],
    font_reg_path: Optional[pathlib.Path] = None
) -> None:
    """Draws a modern option button with a circular letter badge (A, B, C, D) and auto-fitted label."""
    draw.rounded_rectangle(
        [(ox, oy), (ox + b_w, oy + b_h)],
        radius=16,
        fill=(15, 23, 42, 230),
        outline=(255, 255, 255, 60),
        width=2
    )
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

    text_x = circle_cx + circle_r + 14
    max_label_w = max(80, int((ox + b_w) - text_x - 16))
    fitted_font = f_reg
    if _text_width(f_reg, text) > max_label_w:
        base_sz = getattr(f_reg, "size", 24)
        reg_path = font_reg_path or (pathlib.Path(f_reg.path) if getattr(f_reg, "path", None) else None)
        fitted_font = _fit_single_line_font(text, reg_path, max_label_w, base_sz, min_size=14)
    draw.text((text_x, circle_cy), text, font=fitted_font, fill=(243, 244, 246), anchor="lm")


def _parse_row_steps(series_text: str) -> Optional[List[Tuple[str, List[str]]]]:
    """Extracts Row-by-Row arrow steps like 'Row 1: 3 -> 12 -> 48' if present."""
    steps: List[Tuple[str, List[str]]] = []
    for idx, raw_line in enumerate(series_text.splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        m = re.match(r'^(Row\s*\d+|Line\s*\d+|Step\s*\d+)\s*:\s*(.+)$', line, flags=re.IGNORECASE)
        if m and ("->" in m.group(2) or "➔" in m.group(2) or "," in m.group(2)):
            tokens = [t.strip() for t in re.split(r'->|➔|,|\|', m.group(2)) if t.strip()]
            if 2 <= len(tokens) <= 4:
                steps.append((m.group(1).title(), tokens))
    return steps if len(steps) >= 2 else None


def _parse_matrix_sums(series_text: str) -> Optional[List[Tuple[str, str]]]:
    """Extracts sum-annotated matrix rows like '2 | 7 | 6 -> Sum = 15'."""
    parsed: List[Tuple[str, str]] = []
    for line in series_text.splitlines():
        s = line.strip()
        if not s:
            continue
        m = re.match(r'^(.+?)\s*(?:->|➔|=>|=|:)\s*((?:Sum|Total)\s*=\s*\S+|\d+\s*$)', s, flags=re.IGNORECASE)
        if m and ("|" in m.group(1) or "," in m.group(1)):
            left = m.group(1).strip()
            right = m.group(2).strip()
            if not re.search(r'(sum|total)', right, flags=re.IGNORECASE):
                right = f"Sum = {right}"
            parsed.append((left, right))
    return parsed if len(parsed) >= 2 else None


def map_teaser_data_to_template(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Transforms any parsed brain teaser dictionary into a complete showcase template specification.
    Infers archetype, visual type (including all 20 showcase structures), badges, accent colors,
    and structural layout elements.
    """
    raw_archetype = (data.get("archetype") or "").lower().strip()
    series_text = data.get("series", "").strip()
    q_header = data.get("question_header", "Find the missing value:").strip()
    clean_q = re.sub(r'^Q\.\s*', '', q_header, flags=re.IGNORECASE).rstrip(":-").strip()
    if clean_q and not clean_q.endswith("?"):
        clean_q += "?"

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
        "question": clean_q or "Solve the puzzle?",
        "options": parsed_options,
        "footer_note": "Hint: Analyze the relationship between given values.",
        "accent_color": (56, 189, 248),
        "card_bg": (15, 23, 42, 235),
        "badge": "LOGICAL REASONING CHALLENGE",
        "type": "scenario_riddle",
        "lines": [series_text] if series_text else []
    }

    # Explicit / Detected Matrix Sub-Templates: Matrix Sums, Matrix Arrow Steps, Matrix Pills, 3x3 Matrix Cells
    if data.get("matrix_sums") or "sum =" in series_text.lower():
        sum_lines = data.get("matrix_sums") or _parse_matrix_sums(series_text)
        if sum_lines:
            tmpl.update({
                "type": "matrix_sums",
                "lines": sum_lines[:3],
                "badge": "TARGET MATRIX SUM CHALLENGE",
                "accent_color": (34, 197, 94),
                "card_bg": (15, 30, 25, 235),
                "footer_note": "Every row satisfies the exact target sum constraint."
            })
            return tmpl

    if data.get("steps") or _parse_row_steps(series_text):
        steps = data.get("steps") or _parse_row_steps(series_text)
        if steps:
            tmpl.update({
                "type": "matrix_arrow_steps",
                "steps": steps[:3],
                "badge": "SOLVE THE ROW PATTERN",
                "accent_color": (234, 179, 8),
                "card_bg": (28, 25, 23, 235),
                "footer_note": "Logic: Progression moves horizontally left to right."
            })
            return tmpl

    if raw_archetype == "grid" or data.get("grid") or data.get("rows"):
        if data.get("rows"):
            tmpl.update({
                "type": "matrix_pills",
                "rows": data["rows"][:3],
                "badge": "NUMBER MATRIX CHALLENGE",
                "accent_color": (168, 85, 247),
                "card_bg": (24, 24, 38, 235),
                "footer_note": "Rule: Progression moves horizontally across rows."
            })
            return tmpl
        grid = data.get("grid")
        if not grid:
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
                "accent_color": (56, 189, 248),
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
                "accent_color": (244, 63, 94),
                "card_bg": (25, 18, 30, 235),
                "footer_note": "Who is caught in a direct physical contradiction?"
            })
            return tmpl

    # 3. Hero Formula / Order of Operations / BODMAS
    if raw_archetype == "formula" or (any(op in series_text for op in ["×", "÷", "+", "-", "*", "/"]) and "=" in series_text):
        tmpl.update({
            "type": "hero_formula",
            "formula": series_text,
            "badge": "ORDER OF OPERATIONS TRAP",
            "accent_color": (239, 68, 68),
            "card_bg": (35, 15, 20, 235),
            "footer_note": "Warning: Apply standard BODMAS / PEMDAS precedence rules!"
        })
        return tmpl

    # 4. Dual Letter-Number Progression & Sequence Nodes
    raw_seq_tokens = data.get("dual_tokens") or data.get("sequence_nodes") or [
        t.strip() for t in re.split(r'->|➔|,|\s{2,}', series_text) if t.strip()
    ]
    if data.get("dual_tokens") or (
        len(raw_seq_tokens) >= 4
        and any("-" in tok for tok in raw_seq_tokens)
        and any(re.search(r'[A-Za-z]-\d+', tok) for tok in raw_seq_tokens)
    ):
        tmpl.update({
            "type": "dual_progression",
            "tokens": raw_seq_tokens[:5],
            "badge": "DUAL PROGRESSION",
            "accent_color": (14, 165, 233),
            "card_bg": (15, 25, 38, 235),
            "footer_note": "Track both letter shifts and numeric multipliers independently."
        })
        return tmpl

    if raw_archetype == "sequence" or data.get("sequence_nodes") or "->" in series_text or "," in series_text:
        if len(raw_seq_tokens) >= 3:
            tmpl.update({
                "type": "sequence_nodes",
                "nodes": raw_seq_tokens[:6],
                "badge": "NUMBER SERIES CHALLENGE",
                "accent_color": (59, 130, 246),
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
            "accent_color": (16, 185, 129),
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
                "accent_color": (168, 85, 247),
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
            "accent_color": (236, 72, 153),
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
            "accent_color": (245, 158, 11),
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
        "accent_color": (99, 102, 241),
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
    - Adaptive multi-line question statement
    - Archetype-specific hero container across all 20 template styles
    - Sleek circular option badges (A, B, C, D)
    - Contextual clue bar / footer note
    """
    tmpl = (
        tmpl_or_data
        if "type" in tmpl_or_data and "accent_color" in tmpl_or_data
        else map_teaser_data_to_template(tmpl_or_data)
    )

    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)

    accent = tmpl.get("accent_color", (56, 189, 248))
    bg_color = tmpl.get("card_bg", (15, 23, 42, 235))

    draw.rounded_rectangle([(0, 0), (w, h)], radius=32, fill=bg_color, outline=(accent[0], accent[1], accent[2], 140), width=3)
    draw.line([(60, 4), (w - 60, 4)], fill=(accent[0], accent[1], accent[2], 220), width=4)

    if not font_bold_path or not font_bold_path.exists():
        font_bold_path = pathlib.Path("fonts/Roboto-Bold.ttf")
    if not font_regular_path or not font_regular_path.exists():
        font_regular_path = pathlib.Path("fonts/Roboto-Regular.ttf")

    f_badge = _load_font(font_bold_path, 24)
    f_body = _load_font(font_regular_path, 26)
    f_body_bold = _load_font(font_bold_path, 26)
    f_hero = _load_font(font_bold_path, 44)
    f_grid_num = _load_font(font_bold_path, 38)
    f_opt_letter = _load_font(font_bold_path, 24)
    f_opt_text = _load_font(font_regular_path, 24)

    # 1. Category & Level Badge
    badge_text = tmpl.get("badge", "LOGICAL REASONING // DAILY")
    b_len = _text_width(f_badge, badge_text)
    badge_w = min(w - 80, b_len + 44)
    badge_x = (w - badge_w) / 2
    badge_y = 32
    draw.rounded_rectangle([(badge_x, badge_y), (badge_x + badge_w, badge_y + 44)], radius=22, fill=(accent[0], accent[1], accent[2], 55), outline=accent, width=2)
    draw.text((w / 2, badge_y + 22), badge_text, font=f_badge, fill=(255, 255, 255), anchor="mm")

    # 2. Question Context Header (adaptive wrapping up to 2 lines within Y: 96..182)
    q_text = tmpl.get("question", "Solve the puzzle:")
    q_font, q_lines, q_lh = _fit_multiline_layout(
        q_text, font_bold_path, max_width=w - 100, max_height=82, base_size=32, min_size=22, max_lines=2
    )
    q_start_y = 104 if len(q_lines) == 1 else 96
    for idx, line in enumerate(q_lines):
        draw.text((w / 2, q_start_y + idx * q_lh), line, font=q_font, fill=(243, 244, 246), anchor="mt")

    # 3. Main Hero Area (Y: 190 to 545)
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
                cell_font = _fit_single_line_font(str(val), font_bold_path, c_w - 20, 38, 18)
                draw.text((cx + c_w / 2, r_y + c_h / 2), str(val), font=cell_font, fill=f_color, anchor="mm")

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
                pill_font = _fit_single_line_font(str(val), font_bold_path, p_w - 24, 42, 18)
                draw.text((c_x + p_w / 2, r_y + p_h / 2), str(val), font=pill_font, fill=f_color, anchor="mm")

    elif t_type == "matrix_arrow_steps":
        steps = tmpl.get("steps", [])
        f_lbl = _load_font(font_bold_path, 30)
        for idx, (label, tokens) in enumerate(steps[:3]):
            l_y = 195 + idx * 92
            draw.text((75, l_y + 34), f"{label}:", font=f_lbl, fill=(209, 213, 219), anchor="lm")
            tok_list = list(tokens)[:4]
            start_x = 225
            avail_w = (w - 75) - start_x
            arrow_gap = 46
            p_w = min(130, int((avail_w - arrow_gap * max(0, len(tok_list) - 1)) / max(1, len(tok_list))))
            p_h = 68
            for t_idx, tok in enumerate(tok_list):
                px = start_x + t_idx * (p_w + arrow_gap)
                is_target = "?" in str(tok)
                p_fill = (accent[0], accent[1], accent[2], 70) if is_target else (30, 41, 59, 190)
                p_border = accent if is_target else (255, 255, 255, 70)
                draw.rounded_rectangle([(px, l_y), (px + p_w, l_y + p_h)], radius=16, fill=p_fill, outline=p_border, width=3 if is_target else 2)
                tok_font = _fit_single_line_font(str(tok), font_bold_path, p_w - 16, 32, 16)
                draw.text((px + p_w / 2, l_y + p_h / 2), str(tok), font=tok_font, fill=accent if is_target else (255, 255, 255), anchor="mm")
                if t_idx < len(tok_list) - 1:
                    ax1 = px + p_w + 8
                    ax2 = ax1 + arrow_gap - 16
                    draw_vector_arrow(draw, ax1, l_y + p_h / 2, ax2, accent, width=3)

    elif t_type == "matrix_sums":
        lines = tmpl.get("lines", [])
        for idx, (grid_row, sum_label) in enumerate(lines[:3]):
            l_y = 200 + idx * 85
            draw.rounded_rectangle([(65, l_y), (w - 65, l_y + 68)], radius=16, fill=(30, 41, 59, 180), outline=(255, 255, 255, 50), width=2)
            row_font = _fit_single_line_font(str(grid_row), font_bold_path, 400, 38, 22)
            draw.text((100, l_y + 34), str(grid_row), font=row_font, fill=(243, 244, 246), anchor="lm")
            draw_vector_arrow(draw, 520, l_y + 34, 590, accent, width=3)
            draw.rounded_rectangle([(610, l_y + 10), (w - 85, l_y + 58)], radius=12, fill=(accent[0], accent[1], accent[2], 60), outline=accent, width=2)
            sum_font = _fit_single_line_font(str(sum_label), font_bold_path, 200, 28, 18)
            draw.text(((610 + (w - 85)) / 2, l_y + 34), str(sum_label), font=sum_font, fill=(255, 255, 255), anchor="mm")

    elif t_type == "hero_formula":
        formula = tmpl.get("formula", "Equation = ?")
        f_box_w = 780
        f_box_h = 180
        bx = (w - f_box_w) / 2
        by = 225
        draw.rounded_rectangle([(bx, by), (bx + f_box_w, by + f_box_h)], radius=24, fill=(15, 23, 42, 210), outline=accent, width=3)
        f_font, f_lines, f_lh = _fit_multiline_layout(
            formula, font_bold_path, max_width=f_box_w - 60, max_height=f_box_h - 32, base_size=44, min_size=22, max_lines=3
        )
        total_h = len(f_lines) * f_lh
        start_y = by + (f_box_h - total_h) / 2 + f_lh / 2
        for idx, line in enumerate(f_lines):
            draw.text((w / 2, start_y + idx * f_lh), line, font=f_font, fill=accent, anchor="mm")

    elif t_type == "detective_dossier":
        suspects = tmpl.get("suspects", [])
        for idx, (name, alibi) in enumerate(suspects[:3]):
            s_y = 190 + idx * 96
            box_h = 84
            draw.rounded_rectangle([(60, s_y), (w - 60, s_y + box_h)], radius=16, fill=(15, 23, 42, 210), outline=accent if idx == 0 else (255, 255, 255, 45), width=2)
            draw.text((85, s_y + 22), str(name), font=f_body_bold, fill=accent if idx == 0 else (255, 255, 255), anchor="lm")
            alibi_text = f'"{alibi}"'
            alibi_font, alibi_lines, alibi_lh = _fit_multiline_layout(
                alibi_text, font_regular_path, max_width=w - 170, max_height=46, base_size=24, min_size=16, max_lines=2
            )
            if len(alibi_lines) == 1:
                draw.text((85, s_y + 54), alibi_lines[0], font=alibi_font, fill=(209, 213, 219), anchor="lm")
            else:
                for l_idx, a_line in enumerate(alibi_lines[:2]):
                    draw.text((85, s_y + 42 + l_idx * alibi_lh), a_line, font=alibi_font, fill=(209, 213, 219), anchor="lm")

    elif t_type == "sequence_nodes":
        nodes = tmpl.get("nodes", ["1", "2", "3", "?"])[:6]
        count = len(nodes)
        gap = 36 if count <= 5 else 24
        n_w = min(105, int((w - 140 - (count - 1) * gap) / max(1, count)))
        n_h = 82
        total_w = count * n_w + (count - 1) * gap
        start_x = (w - total_w) / 2
        n_y = 250
        for idx, n in enumerate(nodes):
            nx = start_x + idx * (n_w + gap)
            is_target = "?" in str(n)
            n_border = accent if is_target else (255, 255, 255, 80)
            n_fill = (accent[0], accent[1], accent[2], 70) if is_target else (30, 41, 59, 190)
            draw.rounded_rectangle([(nx, n_y), (nx + n_w, n_y + n_h)], radius=20, fill=n_fill, outline=n_border, width=3 if is_target else 2)
            node_font = _fit_single_line_font(str(n), font_bold_path, n_w - 16, 40, 18)
            draw.text((nx + n_w / 2, n_y + n_h / 2), str(n), font=node_font, fill=accent if is_target else (255, 255, 255), anchor="mm")
            if idx < count - 1:
                ax1 = nx + n_w + 6
                ax2 = ax1 + gap - 12
                draw_vector_arrow(draw, ax1, n_y + n_h / 2, ax2, accent, width=3)

    elif t_type == "dual_progression":
        tokens = tmpl.get("tokens", ["A-2", "C-4", "F-8", "?"])[:5]
        count = len(tokens)
        gap = 36
        n_w = min(130, int((w - 130 - (count - 1) * gap) / max(1, count)))
        n_h = 80
        total_w = count * n_w + (count - 1) * gap
        start_x = (w - total_w) / 2
        n_y = 250
        for idx, t_val in enumerate(tokens):
            nx = start_x + idx * (n_w + gap)
            is_target = "?" in str(t_val)
            draw.rounded_rectangle(
                [(nx, n_y), (nx + n_w, n_y + n_h)],
                radius=18,
                fill=(accent[0], accent[1], accent[2], 70) if is_target else (30, 41, 59, 190),
                outline=accent if is_target else (255, 255, 255, 80),
                width=3 if is_target else 2
            )
            tok_font = _fit_single_line_font(str(t_val), font_bold_path, n_w - 14, 30, 16)
            draw.text((nx + n_w / 2, n_y + n_h / 2), str(t_val), font=tok_font, fill=accent if is_target else (255, 255, 255), anchor="mm")
            if idx < count - 1:
                ax1 = nx + n_w + 6
                ax2 = ax1 + gap - 12
                draw_vector_arrow(draw, ax1, n_y + n_h / 2, ax2, accent, width=3)

    elif t_type == "scale_balance":
        lines = tmpl.get("lines", [])
        for idx, l in enumerate(lines[:3]):
            l_y = 200 + idx * 84
            is_target = "?" in str(l)
            draw.rounded_rectangle([(70, l_y), (w - 70, l_y + 68)], radius=16, fill=(30, 41, 59, 180), outline=accent if is_target else (255, 255, 255, 45), width=2)
            row_font = _fit_single_line_font(str(l), font_bold_path, w - 180, 30, 18)
            draw.text((w / 2, l_y + 34), str(l), font=row_font, fill=accent if is_target else (243, 244, 246), anchor="mm")

    elif t_type == "cipher_box":
        lines = tmpl.get("lines", [])
        for idx, l in enumerate(lines[:3]):
            l_y = 200 + idx * 80
            is_target = "target" in str(l).lower() or "?" in str(l)
            draw.rounded_rectangle([(70, l_y), (w - 70, l_y + 66)], radius=16, fill=(30, 41, 59, 180), outline=accent if is_target else (255, 255, 255, 45), width=2)
            row_font = _fit_single_line_font(str(l), font_bold_path, w - 180, 30, 18)
            draw.text((w / 2, l_y + 33), str(l), font=row_font, fill=accent if is_target else (243, 244, 246), anchor="mm")

    elif t_type == "odd_one_out":
        items = tmpl.get("items", ["A", "B", "C", "D"])[:4]
        box_w, box_h = 175, 100
        gap = 32
        total_w = len(items) * box_w + (len(items) - 1) * gap
        start_x = (w - total_w) / 2
        by = 245
        for idx, item in enumerate(items):
            ix = start_x + idx * (box_w + gap)
            draw.rounded_rectangle([(ix, by), (ix + box_w, by + box_h)], radius=20, fill=(30, 41, 59, 200), outline=(255, 255, 255, 70), width=2)
            item_font = _fit_single_line_font(str(item), font_bold_path, box_w - 24, 40, 18)
            draw.text((ix + box_w / 2, by + box_h / 2), str(item), font=item_font, fill=(255, 255, 255), anchor="mm")

    elif t_type == "quote_riddle":
        quote = tmpl.get("quote", "")
        q_box_w = 780
        q_box_h = 180
        bx = (w - q_box_w) / 2
        by = 220
        draw.rounded_rectangle([(bx, by), (bx + q_box_w, by + q_box_h)], radius=22, fill=(30, 41, 59, 210), outline=accent, width=2)
        q_box_font, q_box_lines, q_box_lh = _fit_multiline_layout(
            quote, font_bold_path, max_width=q_box_w - 64, max_height=q_box_h - 32, base_size=30, min_size=18, max_lines=4
        )
        total_h = len(q_box_lines) * q_box_lh
        start_y = by + (q_box_h - total_h) / 2 + q_box_lh / 2
        for idx, line in enumerate(q_box_lines):
            draw.text((w / 2, start_y + idx * q_box_lh), line, font=q_box_font, fill=accent, anchor="mm")

    else:
        lines_raw = "\n".join(str(l) for l in tmpl.get("lines", []))
        r_font, r_lines, r_lh = _fit_multiline_layout(
            lines_raw, font_bold_path, max_width=w - 140, max_height=310, base_size=32, min_size=20, max_lines=7
        )
        total_h = len(r_lines) * r_lh
        box_y1 = max(190, 355 - max(total_h + 44, 140) // 2)
        box_y2 = min(535, box_y1 + max(total_h + 44, 140))
        draw.rounded_rectangle([(65, box_y1), (w - 65, box_y2)], radius=22, fill=(15, 23, 42, 180), outline=(accent[0], accent[1], accent[2], 95), width=2)
        text_start_y = box_y1 + (box_y2 - box_y1 - total_h) / 2 + r_lh / 2
        for idx, l in enumerate(r_lines):
            draw.text((w / 2, text_start_y + idx * r_lh), l, font=r_font, fill=(243, 244, 246), anchor="mm")

    # 4. Footer Note / Clue Bar
    note_text = tmpl.get("footer_note", "Hint: Analyze the relationship between given values.")
    draw.rounded_rectangle([(60, 560), (w - 60, 615)], radius=14, fill=(15, 23, 42, 160), outline=(255, 255, 255, 30), width=1)
    f_note = _fit_single_line_font(note_text, font_regular_path, w - 160, 24, 16)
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
            draw_option_button(draw, 70, oy, b_w, b_h, letter, str(opt_text), f_opt_letter, f_opt_text, accent, font_regular_path)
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
            draw_option_button(draw, ox, oy, b_w, b_h, letter, str(opt_text), f_opt_letter, f_opt_text, accent, font_regular_path)

    f_watermark = _load_font(font_regular_path, 22)
    draw.text((w / 2, h - 35), "PULSE VECTOR // DAILY BRAIN TEASER", font=f_watermark, fill=(156, 163, 175, 160), anchor="mm")
    return card
