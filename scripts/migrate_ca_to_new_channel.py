"""
Pulse Vector -> DailyPoints Current Affairs (@dpcurrrentaffairs)
Resumable, quota-safe Current Affairs & Brain Teaser migration tool.

Since YouTube Data API v3 does not support transferring video IDs across channels,
this script safely re-uploads existing Current Affairs items from pulse_archive/
(rendering missing .mp4 files locally from archived formatted .txt scripts if needed)
to @dpcurrrentaffairs (UCLrdjI-uePmbGGQdOjjf28Q), assigns playlists + thumbnails,
and optionally privatizes the legacy copy on @Pulse_vector.

Usage:
  python scripts/migrate_ca_to_new_channel.py --dry-run
  python scripts/migrate_ca_to_new_channel.py --execute --limit 5 --order newest
  python scripts/migrate_ca_to_new_channel.py --execute --limit 5 --privatize-source
"""

import os
import re
import sys
import json
import time
import pathlib
import argparse
import datetime
import subprocess
from typing import Dict, List, Any, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core.config import (
    ARCHIVE_DIR,
    CA_YOUTUBE_CHANNEL_ID,
    CA_YOUTUBE_HANDLE,
    CA_TOKEN_PATH,
)
from core.content_parser import (
    parse_news_content,
    format_brainteaser_description,
    format_teaser_challenge_comment,
    generate_dynamic_teaser_title,
)
from core.image_utils import parse_teaser_file
from core.pipeline_engine import PipelineEngine
from core.youtube_utils import (
    get_authenticated_service,
    upload_video_to_youtube,
    add_video_to_playlist,
    add_video_comment,
    format_daily_interactive_comment,
    get_pinned_comment,
    get_quarter_info,
    log_upload_details,
)

MIGRATION_LEDGER_PATH = ARCHIVE_DIR / "ca_migration_ledger.json"

_DAILY_RX = re.compile(r"^daily-(\d{1,2})([a-z]{3})-(\d{4})_formatted\.txt$", re.IGNORECASE)
_WEEKLY_RX = re.compile(r"^weekly-(\d{2})-([a-z]{3})-(\d{4})_formatted\.txt$", re.IGNORECASE)
_MONTHLY_RX = re.compile(r"^monthly-([a-z]{3})-(\d{4})_formatted\.txt$", re.IGNORECASE)
_BT_RX = re.compile(r"^brainteaser-(\d{2})([a-z]{3})(\d{2})(?:_(\d+))?\.txt$", re.IGNORECASE)
_MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def load_migration_ledger(ledger_path: pathlib.Path = MIGRATION_LEDGER_PATH) -> Dict[str, Any]:
    """Loads persistent resumable migration state from JSON."""
    if ledger_path.exists():
        try:
            data = json.loads(ledger_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("migrated", {})
                return data
        except Exception:
            pass
    return {"target_channel_id": CA_YOUTUBE_CHANNEL_ID, "migrated": {}}


def save_migration_ledger(ledger: Dict[str, Any], ledger_path: pathlib.Path = MIGRATION_LEDGER_PATH) -> None:
    """Persists migration ledger atomically."""
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = ledger_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ledger, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ledger_path)


def _parse_archive_date(filename: str) -> Optional[Tuple[str, datetime.datetime, int]]:
    m_d = _DAILY_RX.match(filename)
    if m_d:
        day, mon, yr = int(m_d.group(1)), _MONTH_MAP.get(m_d.group(2).lower()), int(m_d.group(3))
        if mon:
            return "daily", datetime.datetime(yr, mon, day), 1
    m_w = _WEEKLY_RX.match(filename)
    if m_w:
        day, mon, yr = int(m_w.group(1)), _MONTH_MAP.get(m_w.group(2).lower()), int(m_w.group(3))
        if mon:
            return "weekly", datetime.datetime(yr, mon, day), 1
    m_m = _MONTHLY_RX.match(filename)
    if m_m:
        mon, yr = _MONTH_MAP.get(m_m.group(1).lower()), int(m_m.group(2))
        if mon:
            return "monthly", datetime.datetime(yr, mon, 1), 1
    m_bt = _BT_RX.match(filename)
    if m_bt:
        day, mon, yr = int(m_bt.group(1)), _MONTH_MAP.get(m_bt.group(2).lower()), 2000 + int(m_bt.group(3))
        slot = int(m_bt.group(4)) if m_bt.group(4) else 1
        if mon:
            return "brainteaser", datetime.datetime(yr, mon, day), slot
    return None


def discover_migration_candidates(
    archive_dir: pathlib.Path = ARCHIVE_DIR,
    content_type_filter: str = "weekly_monthly_bt",
    order: str = "newest",
    year_filter: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Discovers formatted Current Affairs and Brain Teaser archives eligible for migration."""
    engine = PipelineEngine(archive_dir=archive_dir)
    candidates: List[Dict[str, Any]] = []
    if content_type_filter == "weekly_monthly_bt":
        allowed_types = {"weekly", "monthly", "brainteaser"}
    elif content_type_filter == "weekly_monthly":
        allowed_types = {"weekly", "monthly"}
    elif content_type_filter == "all":
        allowed_types = {"daily", "weekly", "monthly", "brainteaser"}
    else:
        allowed_types = {content_type_filter}

    for txt_path in archive_dir.glob("**/*.txt"):
        parsed = _parse_archive_date(txt_path.name)
        if not parsed:
            continue
        ctype, target_dt, slot_num = parsed
        if ctype not in allowed_types:
            continue
        if year_filter is not None and target_dt.year != year_filter:
            continue
        if ctype == "brainteaser":
            bt_base = txt_path.parent.parent
            stem = txt_path.stem
            vid_path = bt_base / "Videos" / f"{stem}.mp4"
            img_dir = bt_base / "Images"
            slot_tag = f":s{slot_num}" if slot_num > 1 else ""
            candidates.append({
                "key": f"brainteaser:{target_dt.strftime('%Y-%m-%d')}{slot_tag}",
                "content_type": ctype,
                "target_date": target_dt,
                "slot": slot_num,
                "text_file": txt_path,
                "img_dir": img_dir,
                "video_file": vid_path,
                "has_video": vid_path.exists(),
            })
        else:
            paths = engine.get_paths(ctype, target_dt)
            candidates.append({
                "key": f"{ctype}:{target_dt.strftime('%Y-%m-%d')}",
                "content_type": ctype,
                "target_date": target_dt,
                "slot": 1,
                "text_file": paths["text_file"],
                "img_dir": paths["img_dir"],
                "video_file": paths["video_file"],
                "has_video": paths["video_file"].exists(),
            })

    # Prioritize Weekly & Monthly Current Affairs ahead of Brain Teasers;
    # rank Monthly editions by their month-end date so December 2026 (#1/#2 with Dec 27 weekly) runs first.
    def _effective_ordinal(c: Dict[str, Any]) -> int:
        dt = c["target_date"]
        if c["content_type"] == "monthly":
            nxt = (dt.replace(day=28) + datetime.timedelta(days=4))
            month_end = nxt - datetime.timedelta(days=nxt.day)
            return month_end.toordinal()
        return dt.toordinal()

    if order == "newest":
        candidates.sort(
            key=lambda c: (
                0 if c["content_type"] in ("weekly", "monthly") else 1,
                -_effective_ordinal(c),
                c.get("slot", 1),
            )
        )
    else:
        candidates.sort(
            key=lambda c: (
                0 if c["content_type"] in ("weekly", "monthly") else 1,
                _effective_ordinal(c),
                c.get("slot", 1),
            )
        )
    return candidates


def _find_source_video_id(
    title: str,
    ctype: str,
    target_dt: datetime.datetime,
    source_titles: Dict[str, str],
) -> Optional[str]:
    """Matches an existing source upload on @Pulse_vector by exact title or Weekly/Monthly date token."""
    if title in source_titles:
        return source_titles[title]
    if ctype == "weekly":
        date_token = target_dt.strftime("%d %b %Y").lower()
        for src_title, src_id in source_titles.items():
            if "weekly" in src_title.lower() and date_token in src_title.lower():
                return src_id
    elif ctype == "monthly":
        month_year = target_dt.strftime("%B %Y").lower()
        for src_title, src_id in source_titles.items():
            if "monthly" in src_title.lower() and month_year in src_title.lower():
                return src_id
    elif ctype == "brainteaser":
        date_short = target_dt.strftime("%d %b %y").lower()
        for src_title, src_id in source_titles.items():
            if date_short in src_title.lower() and "affairs" not in src_title.lower():
                return src_id
    return None


def _list_channel_titles(youtube, max_items: int = 200) -> Dict[str, str]:
    """Returns {title: video_id} for recent uploads on the authenticated channel."""
    titles: Dict[str, str] = {}
    ch_res = youtube.channels().list(part="contentDetails", mine=True).execute()
    items = ch_res.get("items", [])
    if not items:
        return titles
    uploads_pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    page_token = None
    while len(titles) < max_items:
        resp = youtube.playlistItems().list(
            part="snippet,contentDetails",
            playlistId=uploads_pl,
            maxResults=50,
            pageToken=page_token,
        ).execute()
        for it in resp.get("items", []):
            t = it.get("snippet", {}).get("title", "")
            vid = it.get("contentDetails", {}).get("videoId") or it.get("snippet", {}).get("resourceId", {}).get("videoId")
            if t and vid and t not in titles:
                titles[t] = vid
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return titles


def ensure_rendered_video(engine: PipelineEngine, item: Dict[str, Any], enable_tts: bool = True) -> pathlib.Path:
    """Ensures slides and .mp4 video exist locally from archived .txt without calling Gemini."""
    ctype = item["content_type"]
    target_dt = item["target_date"]
    video_path = item["video_file"]
    if ctype == "brainteaser":
        slot_num = item.get("slot", 1)
        import brainteaser_pipeline as bp
        bp.generate_brainteaser_slides(target_dt, slot=slot_num)
        if not video_path.exists():
            video_path = bp.generate_brainteaser_video(target_dt, slot=slot_num)
        thumb_p = item["img_dir"] / f"{item['text_file'].stem}_thumb.png"
        if not thumb_p.exists():
            bp.generate_brainteaser_thumbnail(target_dt, slot=slot_num)
        return video_path

    if video_path.exists():
        return video_path

    raw_text = item["text_file"].read_text(encoding="utf-8")
    payload = parse_news_content(raw_text, ctype, target_dt, item["text_file"])
    slides = list(item["img_dir"].glob("*_page-*.png"))
    if not slides:
        engine.stage_generate_slides(ctype, target_dt, payload=payload)
    compiled = engine.stage_compile_video(ctype, target_dt, enable_tts=enable_tts)
    return compiled.video_path


def disable_scheduled_task(task_name: str) -> bool:
    """Disables the Windows Scheduled Task once migration is 100% complete."""
    if os.name != "nt" or not task_name:
        return False
    try:
        res = subprocess.run(
            ["schtasks", "/Change", "/TN", task_name, "/DISABLE"],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            print(f"🏁 Migration 100% complete! Disabled scheduled task '{task_name}'.")
            return True
        print(f"⚠️ Could not disable scheduled task '{task_name}': {res.stderr.strip()}")
    except Exception as err:
        print(f"⚠️ Task disable skipped ({task_name}): {err}")
    return False


def _build_item_metadata(item: Dict[str, Any]) -> Dict[str, Any]:
    """Builds upload metadata (title, description, tags, thumb, playlist, comment) for any migration item."""
    ctype = item["content_type"]
    target_dt = item["target_date"]
    year_str = target_dt.strftime("%Y")

    if ctype == "brainteaser":
        slot_num = item.get("slot", 1)
        data = parse_teaser_file(item["text_file"]) or {}
        title = generate_dynamic_teaser_title(data, target_date=target_dt, slot_num=slot_num)
        raw_tags = data.get("hashtags") or ["#BrainTeaser", "#DailyPuzzle", "#LogicPuzzle", "#IQTest", "#Shorts"]
        formatted_hashtags = [t if t.startswith("#") else f"#{t}" for t in raw_tags]
        clean_tags = [t.lstrip("#") for t in formatted_hashtags][:20]
        description = format_brainteaser_description(
            data=data,
            date_str=target_dt.strftime("%B %d, %Y"),
            formatted_hashtags=formatted_hashtags,
            date_file_str=target_dt.strftime("%d%b%y").lower(),
        )
        thumb = item["img_dir"] / f"{item['text_file'].stem}_thumb.png"
        return {
            "title": title,
            "description": description,
            "tags": clean_tags,
            "thumb": thumb,
            "playlist_title": f"Daily Brain Teasers - {year_str}",
            "video_type": "Short (9:16)",
            "comment": format_teaser_challenge_comment(data),
        }

    raw = item["text_file"].read_text(encoding="utf-8")
    payload = parse_news_content(raw, ctype, target_dt, item["text_file"])
    if ctype == "daily":
        _, playlist_title = get_quarter_info(target_dt)
        video_type = "Short (9:16)"
        comment = format_daily_interactive_comment(
            payload.points[0][1] if payload.points else "Global Events",
            target_dt.strftime("%d %B %Y"),
        )
    elif ctype == "weekly":
        playlist_title = f"Weekly Current Affairs - {year_str}"
        video_type = "Weekly Masterclass"
        comment = get_pinned_comment()
    else:
        playlist_title = f"Monthly Current Affairs - {year_str}"
        video_type = "Monthly Masterclass"
        comment = get_pinned_comment()

    return {
        "title": payload.title,
        "description": payload.description,
        "tags": payload.hashtags,
        "thumb": item["img_dir"] / "thumbnail.png",
        "playlist_title": playlist_title,
        "video_type": video_type,
        "comment": comment,
    }


def migrate_items(
    execute: bool = False,
    limit: int = 2,
    content_type: str = "weekly_monthly_bt",
    order: str = "newest",
    privatize_source: bool = False,
    enable_tts: bool = True,
    archive_dir: pathlib.Path = ARCHIVE_DIR,
    auto_disable_task: Optional[str] = None,
    year_filter: Optional[int] = 2026,
    target_keys: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Runs dry-run preview or quota-bounded live migration to @dpcurrrentaffairs."""
    ledger = load_migration_ledger(archive_dir / "ca_migration_ledger.json")
    candidates = discover_migration_candidates(archive_dir, content_type, order, year_filter=year_filter)
    if target_keys:
        wanted = set(target_keys)
        candidates = [c for c in candidates if c["key"] in wanted]

    summary = {
        "total_discovered": len(candidates),
        "already_migrated": 0,
        "pending": 0,
        "remaining_pending": 0,
        "planned_batch": 0,
        "uploaded": [],
        "skipped": [],
        "errors": [],
        "quota_stopped": False,
        "task_disabled": False,
    }
    pending = [c for c in candidates if c["key"] not in ledger["migrated"]]
    summary["already_migrated"] = len(candidates) - len(pending)
    summary["pending"] = len(pending)
    summary["remaining_pending"] = len(pending)
    summary["planned_batch"] = min(limit, len(pending))

    print(f"📦 Migration Queue ({CA_YOUTUBE_HANDLE} / {CA_YOUTUBE_CHANNEL_ID})")
    print(f"   Discovered: {summary['total_discovered']} | Already migrated: {summary['already_migrated']} | Pending: {summary['pending']}")
    batch = pending[:limit]

    if execute and not pending:
        print("✅ All scoped 2026 Weekly, Monthly & Brain Teaser items are migrated!")
        if auto_disable_task:
            summary["task_disabled"] = disable_scheduled_task(auto_disable_task)
        return summary

    if not execute:
        print(f"🧪 DRY-RUN PREVIEW (next {len(batch)} items, max {limit}/run):")
        for idx, item in enumerate(batch, 1):
            meta = _build_item_metadata(item)
            mode = "cached .mp4" if item["has_video"] else "will render from .txt"
            print(f"  {idx}. [{item['key']}] {meta['title']} ({mode})")
        return summary

    yt_target = None
    target_titles: Dict[str, str] = {}
    try:
        yt_target = get_authenticated_service(
            token_file=CA_TOKEN_PATH,
            env_secret_name="YOUTUBE_CA_TOKEN_JSON",
            expected_channel_id=CA_YOUTUBE_CHANNEL_ID,
            strict_channel=True,
            interactive=False,
        )
        target_titles = _list_channel_titles(yt_target, max_items=150)
    except Exception as auth_or_quota_err:
        err_s = str(auth_or_quota_err)
        if any(k in err_s.lower() for k in ("quotaexceeded", "uploadlimitexceeded")):
            summary["quota_stopped"] = True
            summary["errors"].append({"key": "preflight", "error": err_s})
            print("⏸️ YouTube daily quota exceeded before migration batch; pausing cleanly until quota reset.")
            return summary
        raise

    yt_source = None
    source_titles: Dict[str, str] = {}
    if privatize_source:
        try:
            yt_source = get_authenticated_service(interactive=False)
            source_titles = _list_channel_titles(yt_source, max_items=100)
        except Exception as src_err:
            print(f"  ⚠️ Source channel lookup skipped (non-fatal, migration continues): {src_err}")
            yt_source = None

    engine = PipelineEngine(archive_dir=archive_dir)
    for item in batch:
        key = item["key"]
        ctype = item["content_type"]
        target_dt = item["target_date"]
        try:
            meta = _build_item_metadata(item)
            title = meta["title"]

            if title in target_titles:
                existing_id = target_titles[title]
                ledger["migrated"][key] = {
                    "target_video_id": existing_id,
                    "title": title,
                    "status": "ALREADY_ON_TARGET",
                    "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                }
                save_migration_ledger(ledger, archive_dir / "ca_migration_ledger.json")
                summary["skipped"].append({"key": key, "video_id": existing_id})
                print(f"  ⏭️ Skipped [{key}] (already live on target: {existing_id})")
                continue

            video_path = ensure_rendered_video(engine, item, enable_tts=enable_tts)
            thumb_path = meta["thumb"]
            new_vid = upload_video_to_youtube(
                yt_target,
                str(video_path),
                title,
                meta["description"],
                meta["tags"],
                thumbnail_path=str(thumb_path) if thumb_path.exists() else None,
            )

            add_video_to_playlist(yt_target, new_vid, meta["playlist_title"])
            add_video_comment(yt_target, new_vid, meta["comment"])
            log_upload_details(
                title=f"[Migrated -> {CA_YOUTUBE_HANDLE}] {title}",
                category_name="Education (27)",
                video_type=meta["video_type"],
                related_video_setting="Migrated Playlist",
                pinned_comment_status="Interactive Comment Posted",
                video_id=new_vid,
            )

            privatized_src_id = None
            if privatize_source and yt_source:
                src_id = _find_source_video_id(title, ctype, target_dt, source_titles)
                if src_id:
                    cur = yt_source.videos().list(part="status", id=src_id).execute().get("items", [])
                    if cur:
                        st = cur[0]["status"]
                        st["privacyStatus"] = "private"
                        yt_source.videos().update(part="status", body={"id": src_id, "status": st}).execute()
                        privatized_src_id = src_id

            ledger["migrated"][key] = {
                "target_video_id": new_vid,
                "title": title,
                "privatized_source_id": privatized_src_id,
                "status": "MIGRATED",
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }
            save_migration_ledger(ledger, archive_dir / "ca_migration_ledger.json")
            summary["uploaded"].append({"key": key, "video_id": new_vid})
            print(f"  ✅ Migrated [{key}] -> https://youtu.be/{new_vid}")
        except Exception as err:
            err_str = str(err)
            summary["errors"].append({"key": key, "error": err_str})
            print(f"  ❌ Migration failed for [{key}]: {err_str}")
            err_lower = err_str.lower()
            if any(k in err_lower for k in ("quotaexceeded", "uploadlimitexceeded", "exceeded your", "daily limit")):
                summary["quota_stopped"] = True
                print("⏸️ YouTube daily quota/upload limit reached; pausing batch cleanly until next startup.")
                break

    remaining_pending = len([c for c in candidates if c["key"] not in ledger["migrated"]])
    summary["remaining_pending"] = remaining_pending
    if execute and auto_disable_task and remaining_pending == 0:
        summary["task_disabled"] = disable_scheduled_task(auto_disable_task)

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate Current Affairs videos to @dpcurrrentaffairs")
    parser.add_argument("--execute", action="store_true", help="Perform live uploads (default is --dry-run)")
    parser.add_argument("--dry-run", action="store_true", help="Preview migration batch without uploading")
    parser.add_argument("--limit", type=int, default=2, help="Max uploads per run (default 2 to preserve live Daily/BT quota)")
    parser.add_argument("--type", choices=["weekly_monthly_bt", "weekly_monthly", "all", "daily", "weekly", "monthly", "brainteaser"], default="weekly_monthly_bt")
    parser.add_argument("--year", type=int, default=2026, help="Filter archive year to migrate (use 0 for all years)")
    parser.add_argument("--order", choices=["newest", "oldest"], default="newest")
    parser.add_argument("--privatize-source", action="store_true", help="Privatize matching source video on @Pulse_vector after upload")
    parser.add_argument("--no-tts", action="store_true", help="Render without TTS if missing .mp4")
    parser.add_argument("--auto-disable-task", type=str, default=None, help="Windows Scheduled Task name to disable once 0 pending items remain")
    parser.add_argument("--keys", nargs="+", default=None, help="Optional exact migration keys (e.g. weekly:2026-12-27 monthly:2026-12-01)")
    args = parser.parse_args()

    year_filter = None if args.year == 0 else args.year
    run_live = args.execute and not args.dry_run
    lock_file = ROOT_DIR / "logs" / "ca_migration.lock"
    if run_live:
        lock_file.parent.mkdir(parents=True, exist_ok=True)
        if lock_file.exists():
            age_secs = time.time() - lock_file.stat().st_mtime
            if age_secs < 4 * 3600:
                print(f"⚠️ Migration lock active ({lock_file}, age={int(age_secs)}s). Skipping duplicate startup run.")
                return
        lock_file.write_text(str(os.getpid()), encoding="utf-8")

    try:
        migrate_items(
            execute=run_live,
            limit=args.limit,
            content_type=args.type,
            order=args.order,
            privatize_source=args.privatize_source,
            enable_tts=not args.no_tts,
            auto_disable_task=args.auto_disable_task,
            year_filter=year_filter,
            target_keys=args.keys,
        )
    finally:
        if run_live and lock_file.exists():
            try:
                lock_file.unlink()
            except Exception:
                pass


if __name__ == "__main__":
    main()
