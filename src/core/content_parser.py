"""
Pulse Vector - Robust Content & Markdown Parser
Handles extraction of news points, dates, YouTube metadata, and brain teasers
with high fault tolerance against LLM formatting variations.
"""

import re
import pathlib
import datetime
from typing import List, Dict, Tuple, Optional, Any
from .stage_interfaces import ContentPayload
from .config import BT_DATE_FMT

def clean_markdown_decorations(text: str) -> str:
    """Removes excessive markdown styling (bolding, headers, horizontal rules)."""
    if not text:
        return ""
    # Remove leading hashes
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)
    # Remove bold/italic markers
    text = re.sub(r"\*\*|\*|__|_", "", text)
    # Remove backticks
    text = re.sub(r"`", "", text)
    return text.strip()

# -------------------------------------------------------------
# QUALITY GATE & VALIDATION RULES
# -------------------------------------------------------------
class ContentValidationError(ValueError):
    """Raised when generated content fails strict quality, point count, or safety gates."""
    pass

MIN_REQUIRED_POINTS = {
    "daily": 15,
    "weekly": 15,
    "monthly": 50,
}

FORBIDDEN_CONTENT_PHRASES = [
    "please note",
    "due to the limited",
    "cannot generate",
    "customary 15 points",
    "customary 50 points",
    "as an ai",
    "i apologize",
    "apologies for",
    "limited verified news",
    "only 3 current affairs",
    "only 3 points",
    "unable to generate",
    "insufficient information",
    "no verified news",
    "limited news context",
]

def validate_content_payload(payload: ContentPayload, strict_point_count: bool = True) -> List[str]:
    """
    Validates a ContentPayload against strict quality, safety, and point-count gates.
    Returns a list of validation failure strings (empty if valid).
    """
    errors = []
    c_type = (payload.content_type or "").lower()
    min_points = MIN_REQUIRED_POINTS.get(c_type, 15)
    
    # 1. Point count gate
    actual_points = len(payload.points) if payload.points else 0
    if strict_point_count and actual_points < min_points:
        errors.append(
            f"Insufficient points for {c_type.upper()}: got {actual_points}, strictly require at least {min_points}"
        )
        
    # 2. Forbidden conversational phrases in news points
    if payload.points:
        for item in payload.points:
            if isinstance(item, (list, tuple)):
                idx = item[0] if len(item) > 0 else 0
                pt_text = str(item[1]) if len(item) > 1 else ""
            else:
                idx = 0
                pt_text = str(item)
            pt_lower = pt_text.lower()
            for phrase in FORBIDDEN_CONTENT_PHRASES:
                if phrase in pt_lower:
                    errors.append(f"Point {idx} contains forbidden conversational phrase: '{phrase}'")
                    
    # 3. Forbidden conversational phrases in title & description
    title_lower = (payload.title or "").lower()
    for phrase in FORBIDDEN_CONTENT_PHRASES:
        if phrase in title_lower:
            errors.append(f"Title contains forbidden conversational phrase: '{phrase}'")
            
    desc_lower = (payload.description or "").lower()
    for phrase in FORBIDDEN_CONTENT_PHRASES:
        if phrase in desc_lower:
            errors.append(f"Description contains forbidden conversational phrase: '{phrase}'")
            
    # 4. Mandatory non-empty fields
    if not (payload.title and payload.title.strip()):
        errors.append("Title is empty")
    if not (payload.description and payload.description.strip()):
        errors.append("Description is empty")
        
    return errors

def assert_content_valid_for_upload(payload: ContentPayload, strict_point_count: bool = True):
    """
    Asserts that content passes all quality gates.
    Raises ContentValidationError if any check fails, strictly blocking slide gen, video compile, and YouTube upload.
    """
    errors = validate_content_payload(payload, strict_point_count=strict_point_count)
    if errors:
        summary = "; ".join(errors)
        raise ContentValidationError(f"Content quality gate failed: {summary}")

def strip_metadata_section(content: str) -> str:
    """
    Returns the text content with YouTube metadata, horizontal rules,
    disclaimers, apology notes, and conversational preambles stripped out
    for clean news point parsing.
    """
    markers = [
        # Metadata headers with optional markdown styling (#, **, _, `, etc.)
        r"(?i)^[\s#*_`-]*YouTube\s+Metadata\b",
        r"(?i)^[\s#*_`-]*Metadata\s*:",
        r"(?i)^[\s#*_`-]*Title\s*:",
        r"(?i)^[\s#*_`-]*Reel\s+Description\s*:",
        r"(?i)^[\s#*_`-]*Description\s*:",
        r"(?i)^[\s#*_`-]*Hashtags\s*:",
        r"(?i)^[\s#*_`-]*Source\s+URLs\s*:",
        # Separator rules
        r"(?m)^\s*[-*_]{3,}\s*$",
        # Disclaimers, notes, and LLM apology preambles
        r"(?i)^\s*[*_#`\s]*(?:Please\s+)?Note\s*:",
        r"(?i)^\s*[*_#`\s]*Disclaimer\s*:",
        r"(?i)^\s*[*_#`\s]*Due to (?:the )?limited\b",
        r"(?i)^\s*[*_#`\s]*As an AI\b",
        r"(?i)^\s*[*_#`\s]*Apolog(?:y|ize|ies)\b",
    ]
    
    first_cut = len(content)
    found_marker = False
    
    for pattern in markers:
        match = re.search(pattern, content, re.MULTILINE)
        if match and match.start() < first_cut:
            first_cut = match.start()
            found_marker = True
            
    if found_marker:
        return content[:first_cut].strip()
    return content.strip()

SHORT_CATEGORY_TAGS = {
    "ECONOMY": "ECON",
    "DEFENCE": "DEF",
    "TECH & AI": "TECH",
    "GEOPOLITICS": "INTL",
    "ENVIRONMENT": "ENV",
    "NATIONAL": "NATL",
    "GLOBAL": "GLBL",
}

META_FLUFF_PHRASES = (
    "school assembly",
    "essential updates",
    "comprehensive updates",
    "spotlight trade",
    "spotlights trade",
    "emphasizes critical developments",
    "emphasize critical developments",
    "captures ongoing",
    "capture ongoing",
    "wrap-up provides",
    "highlights key developments",
    "highlight key developments",
    "educational platforms emphasize",
    "major news portals outline",
)

def find_meta_fluff_issues(payload: ContentPayload) -> List[str]:
    """Detects vague meta-commentary lacking real facts, metrics, or primary events."""
    issues: List[str] = []
    if not payload.points:
        return ["No points present"]
    fluff_hits = 0
    for item in payload.points:
        pt_text = str(item[1] if isinstance(item, (list, tuple)) and len(item) > 1 else item).lower()
        if any(phrase in pt_text for phrase in META_FLUFF_PHRASES):
            fluff_hits += 1
    if fluff_hits >= 2:
        issues.append(f"Detected {fluff_hits} vague meta-digest/fluff points without primary factual data")
    return issues

_MONTH_SHORTHAND = {
    "January": "Jan", "February": "Feb", "March": "Mar", "April": "Apr",
    "August": "Aug", "September": "Sep", "October": "Oct", "November": "Nov", "December": "Dec",
}

def condense_exam_note(text: str, strip_trailing_date: bool = False) -> str:
    """
    Condenses current affairs points into crisp, space-efficient student exam notes:
    - Trims empty lead preambles ('In a major move,', 'Reports indicate that')
    - Converts full months with dates to compact form ('December 4, 2026' -> 'Dec 4, 2026', 'December 4' -> 'Dec 4')
    - Abbreviates standard exam terms (Reserve Bank of India -> RBI, Supreme Court -> SC,
      Prime Minister -> PM, Government -> Govt, percent -> %, billion -> Bn, million -> Mn, crore -> Cr, versus -> vs)
    - When `strip_trailing_date=True` (Daily Shorts), removes redundant per-point dates like '(Dec 13)'.
    """
    if not text:
        return ""
    out = re.sub(r"\s+", " ", text).strip()

    # Strip empty filler openers
    out = re.sub(
        r"^(?:In a (?:major|landmark|historic|significant) (?:move|step|development)|Reports (?:indicate|suggest) that|According to (?:official )?(?:sources|reports)),?\s+",
        "",
        out,
        flags=re.IGNORECASE,
    )

    # Month + day / year shorthands: 'December 4' -> 'Dec 4', '04 December 2026' -> '04 Dec 2026'
    for full_m, short_m in _MONTH_SHORTHAND.items():
        out = re.sub(rf"\b{full_m}\s+(\d{{1,2}}(?:st|nd|rd|th)?)\b", rf"{short_m} \1", out, flags=re.IGNORECASE)
        out = re.sub(rf"\b(\d{{1,2}})\s+{full_m}\b", rf"\1 {short_m}", out, flags=re.IGNORECASE)
        out = re.sub(rf"\b{full_m}\s+(\d{{4}})\b", rf"{short_m} \1", out, flags=re.IGNORECASE)

    # Standard exam & institutional shorthands
    replacements = [
        (r"\bReserve Bank of India\b", "RBI"),
        (r"\bSupreme Court\b", "SC"),
        (r"\bPrime Minister\b", "PM"),
        (r"\bUnited Nations Security Council\b", "UNSC"),
        (r"\bUnited Nations\b", "UN"),
        (r"\bInternational Monetary Fund\b", "IMF"),
        (r"\bEuropean Union\b", "EU"),
        (r"\bMinistry of Defence\b", "MoD"),
        (r"\bMinistry of Finance\b", "MoF"),
        (r"\bGovernment\b", "Govt"),
        (r"\bversus\b", "vs"),
        (r"(\d+(?:\.\d+)?)\s*(?:per\s*cent|percent)\b", r"\1%"),
        (r"\bper\s*cent\b|\bpercent\b", "%"),
        (r"(\d+(?:\.\d+)?)\s+billion\b", r"\1 Bn"),
        (r"(\d+(?:\.\d+)?)\s+million\b", r"\1 Mn"),
        (r"(\d+(?:\.\d+)?)\s+crore\b", r"\1 Cr"),
        (r"(\d+(?:\.\d+)?)\s+lakh\b", r"\1 L"),
    ]
    for pattern, repl in replacements:
        out = re.sub(pattern, repl, out, flags=re.IGNORECASE)

    if strip_trailing_date:
        _months_rx = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
        _date_core_rx = (
            rf"(?:{_months_rx}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s*,?\s*\d{{4}})?|"
            rf"\d{{1,2}}(?:st|nd|rd|th)?\s+{_months_rx}(?:\s*,?\s*\d{{4}})?)"
        )
        # Strip parenthetical dates anywhere in point, e.g. '(Dec 13)' or '(on 13 Dec, 2026)'
        out = re.sub(rf"\s*\((?:(?:on|of|dated|as of)\s+)?{_date_core_rx}\)", "", out, flags=re.IGNORECASE)
        # Strip inline trailing/clause-end dates, e.g. 'on Dec 13;' or 'effective Dec 4.' or before '[Source: ...]'
        out = re.sub(
            rf"(?:,|\s+(?:on|dated|effective|as of|for))?\s+{_date_core_rx}(?=\s*(?:[\.\;\!\?]|\[Source:|$))",
            "",
            out,
            flags=re.IGNORECASE,
        )
        out = re.sub(r"\s+([.;,])", r"\1", out)

    return re.sub(r"\s+", " ", out).strip()


def strip_point_dates_from_raw_text(raw_text: str) -> str:
    """
    Removes appended per-point dates (e.g. '(Dec 3)', 'effective Dec 4') strictly from
    numbered Current Affairs point lines while preserving title/header dates and [Source: ...] tags.
    """
    if not raw_text:
        return ""
    _months_rx = (
        r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
        r"Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    )
    _date_core_rx = (
        rf"(?:{_months_rx}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s*,?\s*\d{{4}})?|"
        rf"\d{{1,2}}(?:st|nd|rd|th)?\s+{_months_rx}(?:\s*,?\s*\d{{4}})?)"
    )
    lines = []
    for line in raw_text.splitlines():
        m = re.match(r"^(\s*\d+[\.\)]\s+)(.+)$", line)
        if m:
            prefix, body = m.group(1), m.group(2)
            # Keep [Source: ...] suffix intact while cleaning dates in the factual body
            src_match = re.search(r"\s*(\[Source:[^\]]+\])\s*$", body, flags=re.IGNORECASE)
            src_suffix = f" {src_match.group(1).strip()}" if src_match else ""
            fact_part = body[:src_match.start()].strip() if src_match else body.strip()
            fact_part = re.sub(rf"\s*\((?:(?:on|of|dated|as of)\s+)?{_date_core_rx}\)", "", fact_part, flags=re.IGNORECASE)
            fact_part = re.sub(
                rf"(?:,|\s+(?:on|dated|effective|as of|for))?\s+{_date_core_rx}(?=\s*(?:[\.\;\!\?]|$))",
                "",
                fact_part,
                flags=re.IGNORECASE,
            )
            fact_part = re.sub(r"\s+([.;,])", r"\1", fact_part)
            fact_part = re.sub(r"\s{2,}", " ", fact_part).strip()
            line = f"{prefix}{fact_part}{src_suffix}"
        lines.append(line)
    return "\n".join(lines)

def extract_news_points(content: str) -> List[Tuple[int, str, Optional[str]]]:
    """
    Extracts numbered news points.
    Returns list of tuples: (point_number, clean_text, source_name)
    Guarantees zero metadata bleed, disclaimer bleed, or trailing artifacts.
    """
    clean_body = strip_metadata_section(content)
    # Match numbered items e.g., 1. text or 1) text
    point_pattern = re.compile(r"^\s*(\d+)[\.\)]\s+(.*?)(?=\n\s*\d+[\.\)]|\Z)", re.MULTILINE | re.DOTALL)
    matches = point_pattern.findall(clean_body)
    
    points = []
    for num_str, raw_text in matches:
        num = int(num_str)
        flat_text = re.sub(r"\s+", " ", raw_text).strip()
        # Clean markdown decorations from point text
        flat_text = re.sub(r"\*\*|\*|__|_", "", flat_text).strip()
        
        # Extract Source if present
        source_match = re.search(r"\[Source:\s*([^\]]+)\]", flat_text, re.IGNORECASE)
        source_name = None
        if source_match:
            source_name = source_match.group(1).strip()
            # Truncate at source_match.end() to guarantee zero conversational/metadata bleed
            flat_text = flat_text[:source_match.end()].strip()
        else:
            # Secondary defense: strip any trailing horizontal rules, disclaimers or notes
            flat_text = re.split(r"(?i)\s*(?:---|___|\*\*\*|Please Note|Disclaimer|Due to the limited)\b", flat_text)[0].strip()
        
        points.append((num, flat_text, source_name))
        
    return points

CATEGORY_PALETTES = {
    "ECONOMY": {"pill_bg": (234, 179, 8, 45), "pill_border": (234, 179, 8, 180), "text_color": (253, 224, 71)},     # Gold/Amber
    "DEFENCE": {"pill_bg": (239, 68, 68, 45), "pill_border": (239, 68, 68, 180), "text_color": (252, 165, 165)},     # Crimson/Coral
    "TECH & AI": {"pill_bg": (6, 182, 212, 45), "pill_border": (6, 182, 212, 180), "text_color": (103, 232, 249)},   # Cyan
    "GEOPOLITICS": {"pill_bg": (139, 92, 246, 45), "pill_border": (139, 92, 246, 180), "text_color": (196, 181, 253)}, # Purple/Violet
    "ENVIRONMENT": {"pill_bg": (34, 197, 94, 45), "pill_border": (34, 197, 94, 180), "text_color": (134, 239, 172)}, # Emerald Green
    "NATIONAL": {"pill_bg": (59, 130, 246, 45), "pill_border": (59, 130, 246, 180), "text_color": (147, 197, 253)},   # Blue
    "GLOBAL": {"pill_bg": (148, 163, 184, 45), "pill_border": (148, 163, 184, 180), "text_color": (226, 232, 240)}   # Slate
}

def classify_news_category(headline_text: str) -> str:
    """Classifies a news headline into a primary domain category using high-precision keyword patterns."""
    text_lower = headline_text.lower()
    
    # Defence & Security
    if re.search(r"\b(military|defence|defense|missile|army|navy|air force|drdo|pentagon|war|weapon|nato|combat|troops|frigate|carrier|iaf|ins )\b", text_lower):
        return "DEFENCE"
        
    # Economy & Finance
    if re.search(r"\b(gdp|inflation|rbi|fed|economy|market|sensex|nifty|stock|trade|tariff|billion|trillion|export|import|fiscal|rupee|dollar|imf|world bank|interest rate)\b", text_lower):
        return "ECONOMY"
        
    # Tech & AI & Science
    if re.search(r"\b(ai|artificial intelligence|tech|technology|space|isro|nasa|satellite|quantum|semiconductor|chip|google|microsoft|apple|openai|cyber|robot|deepseek)\b", text_lower):
        return "TECH & AI"
        
    # Environment & Energy & Climate
    if re.search(r"\b(climate|emission|solar|renewable|carbon|cop\d+|green|energy|monsoon|wildlife|forest|cyclone|pollution|ev|battery|biodiversity)\b", text_lower):
        return "ENVIRONMENT"
        
    # Geopolitics & Foreign Relations
    if re.search(r"\b(un|unsc|summit|treaty|bilateral|diplomatic|envoy|g20|brics|sanction|iran|china|russia|ukraine|us-india|taiwan|israel|gaza|middle east)\b", text_lower):
        return "GEOPOLITICS"
        
    # National / Governance / Policy
    if re.search(r"\b(parliament|supreme court|cabinet|bill|election|pm |president|ministry|scheme|constitution|delhi|lok sabha|rajya sabha|policy|judiciary)\b", text_lower):
        return "NATIONAL"
        
    return "GLOBAL"

def extract_metadata_fields(content: str) -> Dict[str, Any]:
    """
    Extracts Title, Reel Description, Hashtags, and Source URLs.
    """
    result = {
        "title": "",
        "description": "",
        "hashtags": [],
        "source_urls": {}
    }
    
    # 1. Title
    title_match = re.search(r"(?i)\*?\*?Title\*?\*?:\s*['\"`]?(.*?)['\"`]?\s*$", content, re.MULTILINE)
    if title_match:
        result["title"] = title_match.group(1).strip().strip("'\"`")
        
    # 2. Description
    desc_match = re.search(r"(?i)\*?\*?(?:Reel\s+)?Description\*?\*?:\s*(.+)", content, re.DOTALL)
    if desc_match:
        desc_raw = desc_match.group(1)
        stop_match = re.search(r"(?i)\n+\s*\*?\*?(?:Hashtags|Source\s+URLs)\*?\*?", desc_raw)
        if stop_match:
            desc_raw = desc_raw[:stop_match.start()]
        
        # Check if hashtags were appended directly inside Reel Description with dots / spaces
        ht_in_desc = re.findall(r"#\w+", desc_raw)
        if ht_in_desc and not result["hashtags"]:
            result["hashtags"] = [t.lstrip("#") for t in ht_in_desc]
            
        # Clean off trailing . . . . . and hashtags from desc_raw
        desc_cleaned = re.sub(r"(\s*\.\s*){2,}.*", "", desc_raw, flags=re.DOTALL)
        desc_cleaned = re.sub(r"(?:\s*#\w+)+$", "", desc_cleaned).strip()
        
        desc = desc_cleaned if desc_cleaned else desc_raw.strip()
        if len(desc) > 4950:
            desc = desc[:4947] + "..."
        result["description"] = desc
        
    # 3. Hashtags
    # NOTE: We extract the raw #Word tokens from LLM output, then immediately
    # strip the '#' prefix. The YouTube Data API snippet.tags field requires plain
    # keyword strings — passing '#Word' causes HTTP 400 invalidTags errors.
    ht_match = re.search(r"(?i)\*?\*?Hashtags\*?\*?:\s*(.+?)(?=\n+\s*\*?\*?Source\s+URLs|\Z)", content, re.DOTALL)
    if ht_match:
        ht_text = ht_match.group(1)
        raw_tags = re.findall(r"#\w+", ht_text)
        # Strip '#' — keep plain keywords for YouTube API tags array
        parsed_tags = [t.lstrip("#") for t in raw_tags]
        if parsed_tags:
            result["hashtags"] = parsed_tags
        
    # 4. Source URLs
    src_match = re.search(r"(?i)\*?\*?Source\s+URLs\*?\*?:\s*(.+)", content, re.DOTALL)
    if src_match:
        src_text = src_match.group(1)
        lines = src_text.splitlines()
        for line in lines:
            line_clean = line.strip().lstrip("*-• ")
            md_match = re.search(r"\[([^\]]+)\]\((https?://[^\)]+)\)", line_clean)
            if md_match:
                result["source_urls"][md_match.group(1).strip()] = md_match.group(2).strip()
                continue
            if ":" in line_clean:
                parts = line_clean.split(":", 1)
                pub = parts[0].strip()
                url = parts[1].strip()
                if url.startswith("http") or url.startswith("www"):
                    result["source_urls"][pub] = url
            elif " - " in line_clean:
                parts = line_clean.split(" - ", 1)
                pub = parts[0].strip()
                url = parts[1].strip()
                if url.startswith("http") or url.startswith("www"):
                    result["source_urls"][pub] = url
                    
    return result

def extract_date_str(content: str, content_type: str, fallback_date: Optional[datetime.datetime] = None) -> str:
    """Extracts clean uppercase header date string without unwanted punctuation."""
    if content_type == "daily":
        date_match = re.search(r"(?i)Daily Current Affairs\s*[:-]?\s*(\d{1,2}\s+[A-Za-z]+\s+\d{4})", content)
        if date_match:
            return date_match.group(1).upper().strip()
        if fallback_date:
            return fallback_date.strftime("%d %B %Y").upper()
        return ""
        
    elif content_type == "weekly":
        date_match = re.search(r"(?i)Weekly Current Affairs\s*[:-]?\s*(.+?)(?=\n|\Z)", content)
        if date_match:
            raw_d = date_match.group(1).strip()
            # Clean parentheses, colons, dashes
            raw_d = re.sub(r"^[\(\:\-\s]+|[\)\:\-\s]+$", "", raw_d)
            return raw_d.upper().strip()
        if fallback_date:
            start_d = fallback_date - datetime.timedelta(days=6)
            return f"{start_d.strftime('%d %B %Y')} - {fallback_date.strftime('%d %B %Y')}".upper()
        return ""
        
    elif content_type == "monthly":
        date_match = re.search(r"(?i)Monthly Current Affairs\s*[:-]?\s*(.+?)(?=\n|\Z)", content)
        if date_match:
            raw_d = date_match.group(1).strip()
            # Remove leading hyphens or colons
            raw_d = re.sub(r"^[\(\:\-\s]+|[\)\:\-\s]+$", "", raw_d)
            return raw_d.upper().strip()
        if fallback_date:
            return fallback_date.strftime("%B %Y").upper()
        return ""
        
    return ""

def _fit_title_hook(hook: str, max_len: int) -> str:
    """Truncates a title hook cleanly at a word boundary without trailing incomplete connectors."""
    clean = hook.strip()
    if len(clean) <= max_len:
        return clean
    if clean[max_len].isspace():
        trimmed = clean[:max_len].rstrip()
    else:
        trimmed = clean[:max_len].rsplit(' ', 1)[0].strip()
        if len(trimmed) < 12:
            trimmed = clean[:max_len].strip()
    # Avoid awkward truncated clause endings like ': What Is The' or 'on'
    no_dangling = re.sub(
        r"[:\-–—]\s*(?:What|Is|The|A|An|To|In|Of|For|On|By|At|How|Can|You)(?:\s+(?:What|Is|The|A|An|To|In|Of|For|On|By|At|How|Can|You))*\s*$",
        "",
        trimmed,
        flags=re.IGNORECASE,
    ).strip(" :-–—")
    if len(no_dangling) >= 12:
        trimmed = no_dangling
    return trimmed


def optimize_youtube_title(
    raw_title: str,
    content_type: str,
    target_date: datetime.datetime,
    points: List[Tuple[int, str]]
) -> str:
    """
    Transforms generic calendar titles into high-CTR curiosity-driven YouTube titles.
    Item 2: Front-loads the hook and enforces strict mobile viewport clamp (<= 52 chars).
    """
    date_compact = target_date.strftime("%d %b %Y")
    
    # Generic prefixes and filler phrases to strip or detect
    GENERIC_PATTERNS = [
        r"^daily current affairs[:\s\-]*(?:\d{1,2}\s+[a-zA-Z]+\s+\d{4})?[:\s\-]*",
        r"^weekly current affairs[:\s\-]*(?:\d{1,2}\s+[a-zA-Z]+\s+\d{4})?[:\s\-]*",
        r"^monthly current affairs[:\s\-]*(?:[a-zA-Z]+\s+\d{4})?[:\s\-]*",
        r"^top\s+\d+\s+current affairs[:\s\-]*",
        r"^today'?s current affairs[:\s\-]*",
        r"^daily news[:\s\-]*",
        r"^pulse vector[:\s\|\-]*",
    ]
    
    clean_raw = raw_title.strip() if raw_title else ""
    is_generic = not clean_raw
    for pat in GENERIC_PATTERNS:
        if re.search(pat, clean_raw, flags=re.IGNORECASE):
            is_generic = True
            clean_raw = re.sub(pat, "", clean_raw, flags=re.IGNORECASE).strip()
            break

    if content_type == "daily":
        # Target budget: <= 52 characters total including compact date for easy Studio/playlist management
        date_tag = target_date.strftime("%d %b %y")
        suffix = f" | {date_tag} #Shorts"
        max_hook_len = 52 - len(suffix)  # 32 characters
        
        hook = ""
        # 1. Use cleaned raw title if it contains meaningful news hook
        if not is_generic and clean_raw:
            clean_candidate = re.sub(r'#Shorts\b', '', clean_raw, flags=re.IGNORECASE).strip()
            clean_candidate = re.sub(r'\|\s*\d{1,2}\s+[a-zA-Z]{3,9}(?:\s+\d{2,4})?\s*$', '', clean_candidate).strip()
            clean_candidate = re.sub(r'(&\s*top news|\(\d{1,2}\s+[a-zA-Z]+(?:\s+\d{4})?\))', '', clean_candidate, flags=re.IGNORECASE).strip()
            if len(clean_candidate) >= 8:
                hook = clean_candidate
                
        # 2. Extract lead story hook from first news point if hook is still empty
        if not hook and points:
            lead_text = points[0][1] if isinstance(points[0], (list, tuple)) else str(points[0])
            lead_text = re.sub(r'\[Source:.*?\]', '', lead_text, flags=re.IGNORECASE).strip()
            lead_clean = re.sub(r'[\.\:\;\-\"\'\`]', '', lead_text).strip()
            lead_clean = re.sub(r'^(the|in a major move|today|as per reports|govt)\s+', '', lead_clean, flags=re.IGNORECASE).strip()
            hook = lead_clean

        # 3. Fallback if still empty
        if not hook:
            hook = "Top Headlines"

        # Ensure hook has an attention emoji if it doesn't already have one
        if not re.match(r'^[\U00010000-\U0010ffff\u2600-\u27ff]', hook):
            hook = f"🔥 {hook}"

        # Truncate hook strictly at word boundary to fit max_hook_len (32 chars)
        hook = _fit_title_hook(hook, max_hook_len)

        candidate = f"{hook}{suffix}"
        if len(candidate) > 52:
            candidate = f"{candidate[:52-len(suffix)].strip()}{suffix}"
            
        return candidate
        
    elif content_type == "weekly":
        start_d = target_date - datetime.timedelta(days=6)
        return f"Weekly Current Affairs Masterclass ({start_d.strftime('%d %b')} - {target_date.strftime('%d %b %Y')}) | Full Revision"
        
    elif content_type == "monthly":
        return f"Monthly Current Affairs Masterclass - {target_date.strftime('%B %Y')} | Complete Revision"
        
    return raw_title[:100] if raw_title else f"Pulse Vector | {content_type.title()} ({date_compact})"

def format_structured_description(
    content_type: str,
    target_date: datetime.datetime,
    points: List[Tuple[int, str]],
    raw_desc: str = "",
    hashtags: Optional[List[str]] = None,
    source_urls: Optional[Dict[str, str]] = None
) -> str:
    """
    Builds a beautifully structured, multi-section YouTube description:
      1. Clean header with date & exam/general awareness summary.
      2. Key headlines / highlights cleanly formatted with bullet points & line breaks.
      3. Community discussion / question of the day prompt.
      4. Standard social media connectivity block (YouTube, Telegram, Discord).
      5. Curated hashtag row placed neatly at the bottom.
    """
    sections = []
    date_str = target_date.strftime("%d %B %Y")
    
    # 1. Header / Intro Block
    if content_type == "daily":
        sections.append(
            f"📌 Daily Current Affairs — {date_str}\n"
            "Stay ahead with today's essential national and international developments curated for competitive exams (UPSC, SSC, Banking, Railways) and rapid daily awareness."
        )
    elif content_type == "weekly":
        start_d = target_date - datetime.timedelta(days=6)
        sections.append(
            f"📚 Weekly Current Affairs Masterclass — {start_d.strftime('%d %B %Y')} to {date_str}\n"
            "Comprehensive 16:9 widescreen revision covering the defining developments of the week for UPSC, SSC CGL, Banking, and State PSC aspirants."
        )
    elif content_type == "monthly":
        month_name = target_date.strftime("%B %Y")
        sections.append(
            f"🏆 Monthly Current Affairs Masterclass — {month_name}\n"
            "Complete deep-dive monthly revision covering all critical milestones across National, International, Economy, Science & Tech, and Governance."
        )
    else:
        sections.append(f"📌 Pulse Vector Current Affairs — {date_str}")
        
    # 2. Key Stories / Highlights (Clean Bulleted Points)
    if points:
        if content_type == "monthly":
            heading = "⚡ COMPLETE MONTHLY BREAKDOWN:"
        elif content_type == "weekly":
            heading = "⚡ MAJOR TOPICS COVERED:"
        else:
            heading = "⚡ KEY HEADLINES TODAY:"
        stories_lines = [heading]
        for idx, pt in points:
            clean_pt = re.sub(r"\[Source:[^\]]+\]", "", str(pt)).strip()
            clean_pt = clean_pt.rstrip(".- ")
            stories_lines.append(f"• {idx:02d}. {clean_pt}")
        sections.append("\n".join(stories_lines))
    elif raw_desc:
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', raw_desc) if s.strip()]
        if len(sentences) > 1:
            sections.append("⚡ TODAY'S HIGHLIGHTS:\n" + "\n".join([f"• {s}" for s in sentences]))
        else:
            sections.append(raw_desc)
            
    # 3. Verified Sources & Coverage (Moved from slide face to description)
    if source_urls:
        source_lines = ["🔗 VERIFIED SOURCES & COVERAGE:"]
        for pub_name, pub_url in source_urls.items():
            p_name = pub_name.strip()
            p_url = pub_url.strip()
            if p_url.startswith("http://") or p_url.startswith("https://"):
                source_lines.append(f"• {p_name}: {p_url}")
            elif p_url.startswith("www."):
                source_lines.append(f"• {p_name}: https://{p_url}")
            else:
                source_lines.append(f"• {p_name}")
        if len(source_lines) > 1:
            sections.append("\n".join(source_lines))

    # 4. Discussion / Call to Action
    if content_type == "daily":
        sections.append(
            "💬 QUESTION OF THE DAY:\n"
            "Which of today's stories do you believe will have the greatest impact? Share your thoughts and perspective below — top analytical comments get pinned! 📌"
        )
    else:
        sections.append(
            "💬 DISCUSSION:\n"
            "Which key topic covered in this masterclass do you want an in-depth breakdown for next? Drop your request in the comments below! 👇"
        )
        
    # 5. Social Media Connectivity Block (routes Current Affairs to @dpcurrrentaffairs)
    from .config import CA_YOUTUBE_URL
    social_block = get_social_links_block("plain", youtube_url=CA_YOUTUBE_URL)
    sections.append(social_block)
    
    # 6. Curated Hashtags (Clean list of 8-10 primary tags at the bottom)
    if hashtags:
        top_tags = [f"#{t.lstrip('#')}" for t in hashtags[:10]]
        sections.append(" ".join(top_tags))
    else:
        default_tags = ["#DailyCurrentAffairs", "#CurrentAffairs", "#UPSC", "#SSC", "#Banking", "#PulseVector", "#GeneralKnowledge"]
        if content_type == "daily":
            default_tags.append("#Shorts")
        sections.append(" ".join(default_tags))
        
    full_desc = "\n\n".join(sections).strip()
    if len(full_desc) > 4950:
        full_desc = full_desc[:4947] + "..."
    return full_desc

def parse_news_content(raw_text: str, content_type: str, target_date: datetime.datetime, file_path: Optional[pathlib.Path] = None) -> ContentPayload:
    """Parses raw LLM text into a structured ContentPayload."""
    points_data = extract_news_points(raw_text)
    points_tuples = [(p[0], p[1]) for p in points_data]
    
    meta = extract_metadata_fields(raw_text)
    
    # Curiosity & Packaging Title Optimization for YouTube
    raw_title = meta["title"]
    title = optimize_youtube_title(raw_title, content_type, target_date, points_tuples)
            
    # Fallback tags if missing — plain keywords, no '#' prefix (YouTube API requirement)
    tags = meta["hashtags"]
    if not tags:
        default_tags = ["CurrentAffairs", "GlobalNews", "PulseVector", "Education"]
        if content_type == "daily":
            default_tags.append("Shorts")
        elif content_type == "weekly":
            default_tags.append("WeeklyCurrentAffairs")
        elif content_type == "monthly":
            default_tags.append("MonthlyCurrentAffairs")
        tags = default_tags  # Already plain strings, no '#'
        
    # Formatted multi-section description with clean line breaks & bulleted headlines
    desc = format_structured_description(
        content_type=content_type,
        target_date=target_date,
        points=points_tuples,
        raw_desc=meta["description"],
        hashtags=tags,
        source_urls=meta["source_urls"]
    )
        
    date_header = extract_date_str(raw_text, content_type, target_date)
    
    return ContentPayload(
        content_type=content_type,
        target_date=target_date,
        raw_text=raw_text,
        points=points_tuples,
        title=title,
        description=desc,
        hashtags=tags,
        source_urls=meta["source_urls"],
        text_file_path=file_path,
        extra_metadata={"date_header": date_header}
    )

def classify_teaser_archetype(data: Dict[str, Any]) -> str:
    """
    Classifies a brain teaser into one of the core presentation archetypes:
    'grid', 'detective', 'pin_crack', 'symbol_swap', 'formula', 'scale', 'sequence',
    'oddone', 'cipher', 'relations', 'direction', 'syllogism', 'calendar_clock', or 'riddle'.
    """
    series = data.get("series", "")
    q = data.get("question_header", "")
    full_text = f"{q}\n{series}".lower()
    
    # 1. 3x3 Grid / Matrix
    if any(k in full_text for k in ["grid", "matrix", "magic square"]) or ("\n" in series and ("|" in series or ("[" in series and "]" in series))):
        return "grid"
    # 2. 3-Digit Vault PIN Cracker
    if any(k in full_text for k in ["pin", "vault", "digit right", "well placed", "wrong spot", "passcode", "padlock"]):
        return "pin_crack"
    # 3. Detective / Whodunnit
    if any(k in full_text for k in ["who is lying", "who lied", "stolen", "heist", "curator", "suspect", "alibi", "murder"]):
        return "detective"
    # 4. Operator Swap Equations (check before generic formula)
    if any(k in full_text for k in ["operator swap", "means '+'", "means '-'", "means '×'", "means '*'", "means '÷'", "means '/'", "replaced by"]):
        return "symbol_swap"
    # 5. Formula / BODMAS / Matchstick
    if any(k in full_text for k in ["matchstick", "bodmas", "pemdas", "order of operations"]) or ("=" in series and any(op in series for op in ["+", "-", "*", "×", "÷"])):
        return "formula"
    # 6. Weighing / Scale Balance
    if any(k in full_text for k in ["scale", "weighing", "balance", "apples", "bananas"]):
        return "scale"
    # 7. Sequence
    if any(k in full_text for k in ["sequence", "what comes next", "next in"]) or (re.search(r'\d+,\s*\d+,\s*\d+', series) and "?" in series):
        return "sequence"
    # 8. Odd One Out
    if any(k in full_text for k in ["odd one out", "odd one", "not belong", "impostor", "pattern breaker"]):
        return "oddone"
    # 9. Cipher
    if any(k in full_text for k in ["cipher", "alphanumeric", "letter-math", "decode"]):
        return "cipher"
    # 10. Blood Relations
    if any(k in full_text for k in ["blood relation", "mother-in-law", "daughter", "father", "sister", "brother", "pointing to a woman"]):
        return "relations"
    # 11. Direction Sense & Compass Path
    if any(k in full_text for k in ["north", "south", "east", "west", "clockwise", "compass", "from start"]):
        return "direction"
    # 12. Quick Syllogisms & Venn Traps
    if any(k in full_text for k in ["syllogism", "venn", "conclusion", "follows", "does 'some"]):
        return "syllogism"
    # 13. Calendar Day & Leap-Year Modulo
    if any(k in full_text for k in ["leap year", "what day", "odd day", "calendar", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]):
        return "calendar_clock"
    # 14. Lateral Riddle / Paradox
    return "riddle"

def parse_teaser_content(raw_text: str, target_date: Optional[datetime.datetime] = None, file_path: Optional[pathlib.Path] = None) -> Dict[str, Any]:
    """Robust parser for Brain Teasers supporting multi-category archetypes."""
    clean_content = raw_text
    for marker in ['---', 'image generation', 'image_generation', 'Image Generation']:
        idx = clean_content.lower().find(marker.lower())
        if idx != -1:
            clean_content = clean_content[:idx]
            
    lines = [line.strip() for line in clean_content.splitlines() if line.strip()]
    if not lines:
        return {}
        
    # Date
    date_text = ""
    first_line = lines[0]
    match_date = re.search(r"(?:Daily Brain Teaser|Brain Teaser)\s*-\s*(\d{1,2}\s+[A-Za-z]+\s+\d{4})", first_line, re.IGNORECASE)
    if match_date:
        date_text = match_date.group(1).strip()
    elif target_date:
        date_text = target_date.strftime("%d %B %Y")
    else:
        date_text = datetime.datetime.now().strftime("%d %B %Y")
        
    # Options: strip hashtags and answer line first to prevent false matches
    content_for_opts = re.sub(r'#.*', '', clean_content, flags=re.DOTALL)
    content_for_opts = re.sub(r'(?:Correct Answer|Answer):.*', '', content_for_opts, flags=re.DOTALL | re.IGNORECASE)
    option_matches = re.findall(r'^[ \t]*(?:\[|\()?\b([a-d])(?:[\.\)\]]|\b\]|\b\))\s*([^\n]+)', content_for_opts, re.MULTILINE | re.IGNORECASE)
    options = []
    for opt_letter, opt_val in option_matches:
        v = opt_val.strip()
        v = re.sub(r'^[\[\(](.+)[\]\)]$', r'\1', v).strip()
        options.append(f"{opt_letter.lower()}. {v}")
    
    # Question and Series / Puzzle Content
    q_s_content = clean_content
    # Remove header line and emojis
    q_s_content = re.sub(r'^(?:Daily Brain Teaser|Brain Teaser)\s*-[^\n]+', '', q_s_content, flags=re.IGNORECASE)
    opt_start = re.search(r'(?:^|\n)\s*(?:\[|\()?[a-d][\.\)\]]', q_s_content, re.IGNORECASE)
    if opt_start:
        q_s_content = q_s_content[:opt_start.start()]
    q_s_content = re.sub(r'#\w+', '', q_s_content)
    
    q_s_lines = [l.strip() for l in q_s_content.splitlines() if l.strip()]
    question_header = "Q. Solve the puzzle:-"
    series_text = ""
    full_text = "\n".join(q_s_lines)
    
    tag_pattern = r'^[ \t]*(?:Series|Puzzle|Equation|Grid|Expression|Sequence|Problem|Formula|Suspects|Scenario|Quote|Cipher|Numbers|Words):\s*'
    series_match = re.search(rf'{tag_pattern}(.+)', full_text, re.IGNORECASE | re.MULTILINE | re.DOTALL)
    q_match = re.search(r'^[ \t]*Q\.\s*(.+?)(?=\n[ \t]*(?:Series|Puzzle|Equation|Grid|Expression|Sequence|Problem|Formula|Suspects|Scenario|Quote|Cipher|Numbers|Words):|\Z)', full_text, re.IGNORECASE | re.MULTILINE | re.DOTALL)
    
    if series_match:
        series_text = series_match.group(1).strip()
        if q_match:
            question_header = f"Q. {q_match.group(1).strip()}"
        else:
            parts = re.split(tag_pattern, full_text, flags=re.IGNORECASE | re.MULTILINE)
            before_series = parts[0].strip() if parts else ""
            if before_series:
                before_series = re.sub(r'^Q\.\s*', '', before_series, flags=re.IGNORECASE).strip()
                question_header = f"Q. {before_series}"
    else:
        if q_s_lines:
            first_val = q_s_lines[0]
            first_val_clean = re.sub(r'^Q\.\s*', '', first_val, flags=re.IGNORECASE).strip()
            if len(q_s_lines) > 1:
                question_header = f"Q. {first_val_clean}"
                series_text = "\n".join(q_s_lines[1:])
            else:
                if ":" in first_val_clean:
                    parts = first_val_clean.split(":", 1)
                    q_part = parts[0].strip()
                    s_part = parts[1].strip()
                    if "what number comes next" in q_part.lower() or "what's next" in q_part.lower():
                        question_header = "Q. What's next in the series"
                    else:
                        question_header = f"Q. {q_part}"
                    series_text = s_part
                else:
                    series_text = first_val_clean
                    
    series_text = re.sub(r'(?:^|\n)\s*[a-d][\.\)].*', '', series_text, flags=re.IGNORECASE | re.DOTALL).strip()
    question_header = question_header.strip()
    if not question_header.endswith(":-"):
        if question_header.endswith("?"):
            question_header = question_header + " :-"
        elif question_header.endswith(":"):
            question_header = question_header + "-"
        else:
            question_header = question_header + ":-"
            
    if question_header.startswith("Q. "):
        rest = question_header[3:]
        if rest:
            question_header = "Q. " + rest[0].upper() + rest[1:]
            
    hashtags = re.findall(r'#\w+', raw_text)
    answer_match = re.search(r'(?:Correct Answer|Answer):\s*([a-d])', clean_content, re.IGNORECASE)
    correct_answer = answer_match.group(1).lower() if answer_match else None
    
    parsed_data = {
        "question_header": question_header,
        "series": series_text,
        "options": options,
        "date": date_text,
        "hashtags": hashtags,
        "correct_answer": correct_answer,
        "file_path": file_path
    }
    
    # Enrich with archetype and structured sub-fields
    archetype = classify_teaser_archetype(parsed_data)
    parsed_data["archetype"] = archetype
    
    # 1. Suspects extraction for detective puzzles
    if archetype == "detective":
        suspect_list = []
        for line in series_text.splitlines():
            line_s = line.strip()
            if not line_s:
                continue
            if ":" in line_s:
                parts = line_s.split(":", 1)
                suspect_list.append((parts[0].strip(), parts[1].strip().strip('"').strip("'")))
            elif "claims" in line_s or "states" in line_s or "saw" in line_s:
                # e.g., "Ben claims he saw David..."
                suspect_list.append((line_s.split()[0], line_s))
        if suspect_list:
            parsed_data["suspects"] = suspect_list
            
    # 2. Grid extraction for matrix puzzles
    elif archetype == "grid":
        grid_rows = []
        for line in series_text.splitlines():
            line_s = line.strip()
            if not line_s:
                continue
            cells = [c.strip() for c in re.split(r'[\s|,]+', line_s.replace('[', '').replace(']', '')) if c.strip()]
            if len(cells) == 3:
                grid_rows.append(cells)
        if len(grid_rows) == 3:
            parsed_data["grid"] = grid_rows
            
    # 3. Sequence nodes extraction
    elif archetype == "sequence":
        nodes = [t.strip() for t in re.split(r'->|➔|,|\s{2,}', series_text) if t.strip()]
        if len(nodes) >= 3:
            parsed_data["sequence_nodes"] = nodes
            
    return parsed_data

def format_community_poll_text(data: Dict[str, Any]) -> str:
    """
    Formats a ready-to-post YouTube Community Poll text snippet.
    Includes Question, Puzzle/Equation, cleanly enumerated Poll options, and tags.
    """
    date_str = data.get("date", "")
    q_header = data.get("question_header", "Daily Brain Teaser")
    series = data.get("series", "").strip()
    options = data.get("options", [])
    hashtags = " ".join(data.get("hashtags", ["#BrainTeaser", "#Quiz", "#PulseVector", "#Puzzle"]))
    
    poll_lines = [
        f"🧠 Daily Brain Teaser ({date_str})",
        f"{q_header}",
    ]
    if series:
        poll_lines.append(f"\n{series}\n")
        
    poll_lines.append("Vote for your answer below! 👇")
    poll_lines.append("")
    for opt in options:
        poll_lines.append(f"• {opt}")
        
    poll_lines.append("\n" + hashtags)
    return "\n".join(poll_lines)

def format_teaser_challenge_comment(data: Dict[str, Any]) -> str:
    """Formats the initial challenge comment posted when a Brain Teaser Short is published."""
    date_str = data.get("date", "")
    options = data.get("options", [])
    
    opts_lines = []
    if options:
        for opt in options:
            opt_clean = re.sub(r'^[a-d][\.\)]\s*', '', opt, flags=re.IGNORECASE).strip()
            letter_match = re.match(r'^([a-d])[\.\)]', opt, flags=re.IGNORECASE)
            letter = letter_match.group(1).upper() if letter_match else chr(65 + len(opts_lines))
            opts_lines.append(f"  [{letter}] {opt_clean}")
            
    opts_block = ""
    if opts_lines:
        opts_block = "Cast your vote:\n" + "\n".join(opts_lines) + "\n\n"

    return (
        f"🧠 Daily Brain Teaser Challenge ({date_str})!\n\n"
        f"{opts_block}"
        "Can you solve it before time runs out? Drop your answer and reasoning in the comments below! 👇\n\n"
        "⏳ The verified step-by-step solution will be pinned right here in 24 hours. Turn on notifications so you don't miss it! 🔔"
    )

def format_solution_reveal_comment(yesterday_data: Dict[str, Any]) -> str:
    """Formats the official solution reveal comment for yesterday's Brain Teaser."""
    date_str = yesterday_data.get("date", "Yesterday")
    ans_letter = yesterday_data.get("correct_answer", "")
    options = yesterday_data.get("options", [])
    
    ans_display = ""
    if ans_letter:
        for opt in options:
            if opt.lower().startswith(f"{ans_letter.lower()}."):
                ans_display = opt
                break
        if not ans_display:
            ans_display = f"Option ({ans_letter.upper()})"
    else:
        ans_display = "Revealed in community discussion"
        
    return (
        f"💡 OFFICIAL SOLUTION REVEAL ({date_str}):\n\n"
        f"✅ Correct Answer: {ans_display}\n\n"
        f"Did you crack it? Try today's fresh brain teaser on the channel! 🧠🔥"
    )

def get_social_links_block(
    format_type: str = "plain",
    youtube_url: Optional[str] = None,
    telegram_url: Optional[str] = None,
    discord_url: Optional[str] = None,
    instagram_url: Optional[str] = None,
    x_url: Optional[str] = None,
    include_divider: bool = True
) -> str:
    """
    Constructs a standardized, unified social media links block.
    Supports formats:
      - 'plain' / 'text' / 'youtube': Plain text URLs (for YouTube descriptions)
      - 'html' / 'telegram': HTML <a> tags (for Telegram captions)
      - 'markdown' / 'discord': Markdown [Label](url) links (for Discord embeds)
    
    Includes:
      - YouTube channel
      - Telegram community channel
      - Discord community server
    
    Explicitly excludes bot handles (@PulseVectorOfficial_bot) and interactive web play links.
    """
    from .config import (
        PULSE_YOUTUBE_URL, PULSE_TELEGRAM_URL, PULSE_DISCORD_URL,
        PULSE_INSTAGRAM_URL, PULSE_X_URL
    )
    
    yt = youtube_url or PULSE_YOUTUBE_URL or "https://www.youtube.com/@Pulse_vector"
    tg = telegram_url or PULSE_TELEGRAM_URL or "https://t.me/pulsevector_daily"
    dc = discord_url if discord_url is not None else (PULSE_DISCORD_URL or "https://discord.gg/pulsevector")
    insta = instagram_url or PULSE_INSTAGRAM_URL
    x = x_url or PULSE_X_URL
    
    fmt = (format_type or "plain").lower()
    
    if fmt in ("html", "telegram"):
        lines = []
        if include_divider:
            lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("🌐 <b>CONNECT WITH PULSE VECTOR:</b>")
        lines.append(f"📺 <a href=\"{yt}\">Subscribe on YouTube</a>")
        lines.append(f"💬 <a href=\"{tg}\">Telegram Community</a>")
        if dc:
            lines.append(f"👾 <a href=\"{dc}\">Discord Community</a>")
        if insta:
            lines.append(f"📸 <a href=\"{insta}\">Instagram</a>")
        if x:
            lines.append(f"🐦 <a href=\"{x}\">X (Twitter)</a>")
        if include_divider:
            lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        return "\n".join(lines)
        
    elif fmt in ("markdown", "md", "discord"):
        lines = []
        if include_divider:
            lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("🌐 **CONNECT WITH PULSE VECTOR:**")
        lines.append(f"📺 **[Subscribe on YouTube]({yt})**")
        lines.append(f"💬 **[Telegram Community]({tg})**")
        if dc:
            lines.append(f"👾 **[Discord Community]({dc})**")
        if insta:
            lines.append(f"📸 **[Instagram]({insta})**")
        if x:
            lines.append(f"🐦 **[X (Twitter)]({x})**")
        if include_divider:
            lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        return "\n".join(lines)
        
    else:  # 'plain', 'text', 'youtube'
        lines = []
        if include_divider:
            lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("🌐 CONNECT WITH PULSE VECTOR:")
        lines.append(f"📺 Subscribe on YouTube: {yt}")
        lines.append(f"💬 Telegram Community: {tg}")
        if dc:
            lines.append(f"👾 Discord Community: {dc}")
        if insta:
            lines.append(f"📸 Instagram: {insta}")
        if x:
            lines.append(f"🐦 X (Twitter): {x}")
        if include_divider:
            lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        return "\n".join(lines)


def format_brainteaser_description(
    data: Dict[str, Any],
    date_str: str,
    formatted_hashtags: List[str],
    date_file_str: str = "",
    play_url: Optional[str] = None,
    telegram_url: Optional[str] = None,
    youtube_url: Optional[str] = None,
    discord_url: Optional[str] = None,
    instagram_url: Optional[str] = None,
    x_url: Optional[str] = None
) -> str:
    """
    Constructs the official, rich YouTube description for a Daily Brain Teaser Short.
    Includes question details, series, options, answer call-to-action,
    and verified social media & community handles.
    """
    from .config import PULSE_PLAY_BASE_URL, CA_YOUTUBE_URL
    
    if play_url is None:
        if date_file_str:
            play_url = f"{PULSE_PLAY_BASE_URL.rstrip('/')}/?challenge={date_file_str}"
        else:
            play_url = PULSE_PLAY_BASE_URL
            
    desc_lines = [
        f"Daily Brain Teaser - {date_str} 🧠",
        "",
        data.get("question_header", ""),
        data.get("series", ""),
        ""
    ]
    for opt in data.get("options", []):
        desc_lines.append(opt)
        
    social_block = get_social_links_block(
        format_type="plain",
        youtube_url=youtube_url or CA_YOUTUBE_URL,
        telegram_url=telegram_url,
        discord_url=discord_url,
        instagram_url=instagram_url,
        x_url=x_url,
        include_divider=True
    )
        
    desc_lines.extend([
        "",
        "Comment your answer below! 👇",
        "Correct answer pinned in 24 hours.",
        "",
        f"🎮 Play Interactively: {play_url}",
        "",
        social_block,
        "",
        " ".join(formatted_hashtags)
    ])
    
    description = "\n".join(desc_lines)
    if len(description) > 4950:
        description = description[:4947] + "..."
    return description


def generate_dynamic_teaser_title(
    data: Dict[str, Any],
    target_date: Optional[datetime.datetime] = None,
    slot_num: int = 1
) -> str:
    """
    Generates dynamic, archetype-driven, mobile-optimized (< 52 chars) YouTube Shorts titles.
    Strictly eliminates repetitive static title templates (such as '🧩 Genius IQ Puzzle: Find the Missing Value!')
    by tailoring the curiosity hook to the specific puzzle archetype (grid, detective, formula, sequence, etc.).
    """
    if target_date is None:
        target_date = datetime.datetime.now()
        
    archetype = data.get("archetype") or classify_teaser_archetype(data)
    day = target_date.day
    
    # Archetype-specific title pools (all designed strictly <= 43 chars before #Shorts)
    ARCHETYPE_TITLES: Dict[str, List[str]] = {
        "grid": [
            "🧩 Find The Missing Matrix Number!",
            "⚡ Can You Solve This 3x3 Grid?",
            "🧠 95% Miss The Grid Pattern! Can You?",
            "🔥 Tough Number Matrix: Spot The Value!"
        ],
        "detective": [
            "🕵️ Who Is Lying? Spot The Impostor!",
            "🔍 Can You Catch The Liar In 8s?",
            "🧠 Whodunnit? Spot The Flaw Fast!",
            "⚡ One Statement Is A Lie: Find It!"
        ],
        "formula": [
            "🔥 90% Fail This Simple Math Rule!",
            "⚡ Quick BODMAS Test: Can You Solve?",
            "🧠 Only Geniuses Balance This Equation!",
            "🔢 What Is The Missing Math Value?"
        ],
        "scale": [
            "⚖️ Balance The Scale: What Is Missing?",
            "🧠 Can You Balance This In 8 Seconds?",
            "⚡ Tricky Weight Puzzle: Spot The Value!"
        ],
        "sequence": [
            "🔢 What Number Comes Next? (8s Test)",
            "⚡ Spot The Pattern In 8 Seconds!",
            "🧠 95% Miss The Pattern! Can You?",
            "🔥 Fast Sequence Test: What Replaces '?'"
        ],
        "oddone": [
            "🎯 Spot The Odd One Out In 8s!",
            "⚡ Which One Doesn't Belong Here?",
            "🧠 90% Pick The Wrong Impostor!",
            "🔥 Quick Brain Test: Spot The Outlier!"
        ],
        "cipher": [
            "🔐 Crack This Secret Code In 8s!",
            "⚡ Can You Decode The Word Pattern?",
            "🧠 Only 5% Decode This In Time!",
            "🔍 Alphanumeric Cipher: Find The Word!"
        ],
        "relations": [
            "🧠 Family Logic Riddle: Who Is He?",
            "⚡ Blood Relation Puzzle: Can You Solve?",
            "🔍 Tricky Relation Test: Spot The Answer!"
        ],
        "pin_crack": [
            "🔐 Crack The 3-Digit Vault PIN!",
            "🧠 Only 1% Unlock This PIN In 8s!",
            "⚡ Spot The 3-Digit Code Fast!"
        ],
        "symbol_swap": [
            "🔀 Operators Swapped! 90% Fail This!",
            "⚡ Swap Signs & Solve In 8 Seconds!",
            "🔥 Sign-Swap Trap: What Is The Value?"
        ],
        "direction": [
            "🧭 Quick Direction Sense Challenge!",
            "⚡ How Far From Start? (8s Test)",
            "🧠 90% Miss This Compass Turn!"
        ],
        "syllogism": [
            "🎯 Quick Syllogism Trap (8s Test)",
            "🧠 Spot The Valid Conclusion Fast!",
            "⚡ Venn Logic Test: What Follows?"
        ],
        "calendar_clock": [
            "📅 Leap Year Modulo: What Day Is It?",
            "⚡ Spot The Weekday Shift In 8s!",
            "🧠 95% Miss This Calendar Trap!"
        ],
        "riddle": [
            "🧠 Lateral Thinking Riddle (In 8s)!",
            "⚡ Think You're A Genius? Solve This!",
            "🔥 95% Get This Wrong! Can You Win?",
            "🧩 Fast Logic Riddle: What Am I?"
        ]
    }
    
    pool = ARCHETYPE_TITLES.get(archetype, ARCHETYPE_TITLES["riddle"])
    date_tag = target_date.strftime("%d %b %y")
    suffix = f" | {date_tag} #Shorts"
    max_hook_len = 52 - len(suffix)

    if slot_num > 1:
        # Slot 2 Evening variant: pick offset index and add evening emoji/hook
        alt_idx = (day + 1) % len(pool)
        raw_hook = pool[alt_idx]
        clean_text = re.sub(r'^[^\w\s]+\s*', '', raw_hook)
        base_hook = f"🌙 {clean_text}"
    else:
        base_hook = pool[day % len(pool)]

    # Strict Mobile Clamp: <= 52 characters at word boundary
    base_hook = _fit_title_hook(base_hook, max_hook_len)

    return f"{base_hook}{suffix}"

