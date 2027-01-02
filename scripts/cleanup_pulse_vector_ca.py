"""
Pulse Vector (@Pulse_vector) — Current Affairs Removal & Playlist Hygiene Tool

Safely audits, records, privatizes, and/or deletes legacy Daily Current Affairs
videos & playlists on @Pulse_vector (UCt154eXNnEfKtRNBrAnay7A), maintaining an
immutable audit ledger in Research/pulse_vector_daily_removal_ledger.{json,md}.

Usage:
  python scripts/cleanup_pulse_vector_ca.py --export-ledger
  python scripts/cleanup_pulse_vector_ca.py --privatize-playlists --dry-run
  python scripts/cleanup_pulse_vector_ca.py --delete-daily --limit 150 --dry-run
"""

import sys
import json
import pathlib
import argparse
import datetime
from typing import Dict, List, Any, Set

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core.youtube_utils import get_authenticated_service

LEDGER_JSON = ROOT_DIR / "Research" / "pulse_vector_daily_removal_ledger.json"
LEDGER_MD = ROOT_DIR / "Research" / "pulse_vector_daily_removal_ledger.md"

DAILY_PLAYLIST_IDS = [
    ("PLfK1SWZ_R-wE", "Daily Current Affairs - ( Jan to March )- 2027"),
    ("PLKaPhI3LucGw", "Daily Current Affairs - ( Oct to Dec )- 2026"),
    ("PLOdUTUEs2aW4", "Daily Current Affairs - ( July to Sep )- 2026"),
    ("PL4PQLXRi54n07Q9sEz4AOBBop8aOkd2gj", "Daily Current Affairs - ( Apr to June )- 2026"),
    ("PL4PQLXRi54n2W9LxdZHTT3MGDGtDuhiYR", "⚡ Pulse Vector: Daily Current Affairs 2025 Playlist"),
]

CA_AND_BT_PLAYLIST_IDS = {
    "PLfK1SWZ_R-wE",
    "PLKaPhI3LucGw",
    "PLOdUTUEs2aW4",
    "PL4PQLXRi54n07Q9sEz4AOBBop8aOkd2gj",
    "PL4PQLXRi54n2W9LxdZHTT3MGDGtDuhiYR",
    "PL4PQLXRi54n0f5deGjKOCuz3VbMOMzmxO",
    "PL4PQLXRi54n0N77FH_C4UuQ-CbLOrlM6x",
    "PL4PQLXRi54n1yNf_BLrMTDtNcOibvznfP",
    "PLbdqq9rh1r0Q",
    "PLENP5DyB-lS4",
}

GAMING_VEDAS_SHORTS_PLAYLIST_IDS = {
    "PLANiUkUQoBvc",
    "PLIq1JbUM6ehE",
    "PLUw-dsbR04tA",
}


def write_markdown_ledger(data: Dict[str, Any]) -> None:
    """Renders the JSON removal manifest into human-readable Markdown."""
    videos = list(data.get("videos", {}).values())
    deleted_cnt = sum(1 for v in videos if v.get("status") == "DELETED")
    lines = [
        "# Pulse Vector (`@Pulse_vector`) — Daily Current Affairs Removal Audit",
        "",
        f"- **Updated (UTC)**: `{datetime.datetime.now(datetime.timezone.utc).isoformat()}`",
        f"- **Playlists Targeted**: `{len(data.get('playlists', []))}`",
        f"- **Total Inventoried Daily Videos**: `{len(videos)}` (`Deleted: {deleted_cnt}`, `Pending: {len(videos) - deleted_cnt}`)",
        "",
        "## Daily Playlists",
        "| Playlist ID | Title | Status |",
        "| :--- | :--- | :--- |",
    ]
    for p in data.get("playlists", []):
        lines.append(f"| `{p['playlist_id']}` | {p['title']} | {p.get('status', 'PENDING_REMOVAL')} |")
    lines.extend([
        "",
        "## Daily Videos Inventory",
        "| # | Video ID | Published | Playlist | Title | Status |",
        "| :---: | :--- | :--- | :--- | :--- | :--- |",
    ])
    for idx, v in enumerate(videos, 1):
        title_clean = str(v.get("title", "")).replace("|", "/")
        lines.append(
            f"| {idx} | `{v['video_id']}` | `{str(v.get('published_at', ''))[:10]}` | `{v.get('playlist_id', '')}` | {title_clean} | {v.get('status', 'PENDING_REMOVAL')} |"
        )
    LEDGER_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_daily_manifest(yt=None) -> Dict[str, Any]:
    """Exports or refreshes the full manifest of Daily CA videos & playlists on @Pulse_vector."""
    if LEDGER_JSON.exists():
        data = json.loads(LEDGER_JSON.read_text(encoding="utf-8"))
        if yt is None:
            write_markdown_ledger(data)
            return data

    yt = yt or get_authenticated_service(interactive=False)
    existing = json.loads(LEDGER_JSON.read_text(encoding="utf-8")) if LEDGER_JSON.exists() else {}
    manifest: Dict[str, Any] = {
        "channel": "@Pulse_vector",
        "playlists": [],
        "videos": dict(existing.get("videos", {})),
    }
    prev_pls = {p["playlist_id"]: p for p in existing.get("playlists", [])}
    for pid, ptitle in DAILY_PLAYLIST_IDS:
        p_entry = dict(prev_pls.get(pid, {"playlist_id": pid, "title": ptitle, "status": "PENDING_REMOVAL"}))
        manifest["playlists"].append(p_entry)
        pt = None
        while True:
            try:
                r = yt.playlistItems().list(playlistId=pid, part="snippet,contentDetails", maxResults=50, pageToken=pt).execute()
            except Exception:
                break
            for it in r.get("items", []):
                vid = it["contentDetails"]["videoId"]
                if vid not in manifest["videos"]:
                    manifest["videos"][vid] = {
                        "video_id": vid,
                        "title": it["snippet"]["title"],
                        "published_at": it["snippet"].get("publishedAt", ""),
                        "playlist_id": pid,
                        "playlist_title": ptitle,
                        "status": "PENDING_REMOVAL",
                    }
            pt = r.get("nextPageToken")
            if not pt:
                break

    LEDGER_JSON.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    write_markdown_ledger(manifest)
    return manifest


def privatize_playlists(yt, target_ids: Set[str], dry_run: bool = True) -> List[str]:
    """Sets selected public playlists on @Pulse_vector to private, pausing cleanly on quota limits."""
    updated = []
    pls = yt.playlists().list(mine=True, part="snippet,status", maxResults=50).execute().get("items", [])
    for p in pls:
        pid = p["id"]
        ptitle = p["snippet"]["title"]
        pstat = p["status"]["privacyStatus"]
        if pid in target_ids and pstat != "private":
            if dry_run:
                print(f"  [DRY-RUN] Would set playlist PRIVATE: {pid} | {ptitle}")
                updated.append(pid)
            else:
                try:
                    yt.playlists().update(
                        part="snippet,status",
                        body={
                            "id": pid,
                            "snippet": {"title": ptitle, "description": p["snippet"].get("description", "")},
                            "status": {"privacyStatus": "private"},
                        },
                    ).execute()
                    print(f"  🔒 Set PRIVATE: {pid} | {ptitle}")
                    updated.append(pid)
                except Exception as err:
                    err_s = str(err)
                    print(f"  ⚠️ Playlist update stopped ({pid}): {err_s}")
                    if "quotaExceeded" in err_s:
                        print("⏸️ YouTube daily quota exceeded during playlist privatization; retry after daily quota reset (1:30 PM IST).")
                        break
    return updated


def delete_daily_videos_batch(yt, limit: int = 150, dry_run: bool = True) -> Dict[str, Any]:
    """Quota-bounded deletion of inventoried Daily CA videos & playlists on @Pulse_vector."""
    data = export_daily_manifest(yt if not LEDGER_JSON.exists() else None)
    pending_vids = [v for v in data["videos"].values() if v.get("status") != "DELETED"]
    batch = pending_vids[:limit]
    deleted_ids = []
    errors = []

    if dry_run:
        print(f"  [DRY-RUN] Would delete {len(batch)}/{len(pending_vids)} pending Daily CA videos.")
        return {"deleted": [], "pending": len(pending_vids)}

    for v in batch:
        vid = v["video_id"]
        try:
            yt.videos().delete(id=vid).execute()
            v["status"] = "DELETED"
            v["deleted_at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            deleted_ids.append(vid)
        except Exception as err:
            err_s = str(err)
            if "videoNotFound" in err_s or "404" in err_s:
                v["status"] = "DELETED"
                deleted_ids.append(vid)
            elif "quotaExceeded" in err_s:
                errors.append(err_s)
                print("⏸️ YouTube daily quota exceeded during deletion; ledger saved.")
                break
            else:
                errors.append(f"{vid}: {err_s}")

    # Delete empty Daily CA playlists once all videos are deleted
    remaining = [v for v in data["videos"].values() if v.get("status") != "DELETED"]
    if not remaining:
        for p in data["playlists"]:
            if p.get("status") != "DELETED":
                try:
                    yt.playlists().delete(id=p["playlist_id"]).execute()
                    p["status"] = "DELETED"
                except Exception as p_err:
                    errors.append(f"{p['playlist_id']}: {p_err}")

    LEDGER_JSON.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    write_markdown_ledger(data)
    print(f"✅ Deleted {len(deleted_ids)} Daily videos; remaining pending: {len(remaining)}")
    return {"deleted": deleted_ids, "remaining": len(remaining), "errors": errors}


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit and clean up legacy CA/BT content on @Pulse_vector")
    parser.add_argument("--export-ledger", action="store_true")
    parser.add_argument("--privatize-ca-bt", action="store_true", help="Privatize Weekly/Monthly/BT playlists")
    parser.add_argument("--privatize-shorts", action="store_true", help="Also privatize Gaming/Vedas Shorts playlists")
    parser.add_argument("--delete-daily", action="store_true", help="Delete inventoried Daily CA videos & playlists")
    parser.add_argument("--limit", type=int, default=150)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    dry = not args.execute
    try:
        yt = get_authenticated_service(interactive=False)

        if args.export_ledger:
            m = export_daily_manifest(yt)
            print(f"📋 Exported {len(m['videos'])} Daily videos across {len(m['playlists'])} playlists -> {LEDGER_MD}")
        if args.privatize_ca_bt or args.privatize_shorts:
            targets: Set[str] = set()
            if args.privatize_ca_bt:
                targets |= CA_AND_BT_PLAYLIST_IDS
            if args.privatize_shorts:
                targets |= GAMING_VEDAS_SHORTS_PLAYLIST_IDS
            privatize_playlists(yt, targets, dry_run=dry)
        if args.delete_daily:
            delete_daily_videos_batch(yt, limit=args.limit, dry_run=dry)
    except Exception as err:
        if "quotaExceeded" in str(err):
            print("⏸️ YouTube daily quota exceeded; existing progress saved to Research/pulse_vector_daily_removal_ledger.md.")
            return
        raise


if __name__ == "__main__":
    main()
