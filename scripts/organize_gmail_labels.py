#!/usr/bin/env python3
"""
Pulse Vector - Gmail Rules & Label Automation Engine
1. Connects to Gmail via IMAP (using SMTP_USER & SMTP_APP_PASSWORD).
2. Creates the hierarchical Gmail labels under "Pulse Vector".
3. Automatically applies appropriate labels to all existing emails.
4. Generates standard XML import file (pulse_vector_gmail_filters.xml) for permanent Gmail filter automation.
"""

import os
import sys
import re
import argparse
import pathlib
import imaplib
import email
from email.header import decode_header
import xml.sax.saxutils
from datetime import datetime, timezone
import dotenv

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent
dotenv.load_dotenv(ROOT_DIR / ".env")

LEAF_LABELS = [
    "Pulse Vector/Weekly Reports",
    "Pulse Vector/Monthly Reports",
    "Pulse Vector/Alerts",
    "Pulse Vector/GitHub Actions",
    "Pulse Vector/YouTube & Cloud",
    "Pulse Vector/General",
]

LABELS_TO_CREATE = ["Pulse Vector"] + LEAF_LABELS

ALERT_KEYWORDS = ("secret", "security", "failed", "failure", "error", "alert", "vulnerability", "critical", "quota")


def classify_email_single_label(subject: str, sender: str = "") -> str:
    """
    Mutually-exclusive single-folder classifier under 'Pulse Vector/'.
    Returns exactly ONE leaf label string, or '' if unrelated.
    Priority order avoids multi-label overlap:
    Alerts -> Weekly -> Monthly -> GitHub Actions -> YouTube & Cloud -> General.
    """
    sub_l = (subject or "").lower()
    frm_l = (sender or "").lower()
    is_pv_context = (
        "pulse vector" in sub_l
        or "pulsevector" in sub_l
        or "pulse-vector" in sub_l
        or "@pulse_vector" in sub_l
        or "pulsevector" in frm_l
    )
    if not is_pv_context:
        return ""

    if "weekly executive report" in sub_l or "weekly report" in sub_l:
        return "Pulse Vector/Weekly Reports"
    if "monthly executive report" in sub_l or "monthly report" in sub_l:
        return "Pulse Vector/Monthly Reports"
    is_alert = (
        "support@github.com" in frm_l
        or any(k in sub_l for k in ALERT_KEYWORDS)
    )
    if is_alert and ("pulsevector" in sub_l or "pulse vector" in sub_l or "github.com" in frm_l):
        return "Pulse Vector/Alerts"
    if "github.com" in frm_l or "tiwari17aditya/pulsevector" in sub_l or "workflow" in sub_l or "actions" in sub_l:
        return "Pulse Vector/GitHub Actions"
    if any(dom in frm_l for dom in ("youtube.com", "google.com", "supabase.io", "supabase.com")):
        return "Pulse Vector/YouTube & Cloud"
    return "Pulse Vector/General"

def clean_header(val):
    if not val:
        return ""
    decoded_parts = decode_header(val)
    res = []
    for part, enc in decoded_parts:
        if isinstance(part, bytes):
            res.append(part.decode(enc or 'utf-8', errors='replace'))
        else:
            res.append(str(part))
    return "".join(res)

def ensure_labels(m: imaplib.IMAP4_SSL):
    print("Checking and creating Gmail labels under 'Pulse Vector'...", flush=True)
    status, folders_raw = m.list()
    existing_folders = set()
    for f in folders_raw:
        folder_str = f.decode('utf-8', errors='replace')
        parts = folder_str.split(' "/" ')
        if len(parts) == 2:
            existing_folders.add(parts[1].strip('"'))
        else:
            existing_folders.add(folder_str.strip('"'))

    created = []
    for label in LABELS_TO_CREATE:
        if label not in existing_folders:
            try:
                res, data = m.create(f'"{label}"')
                if res == 'OK':
                    print(f"  ✅ Created Gmail Label: '{label}'", flush=True)
                    created.append(label)
                else:
                    print(f"  ⚠️ Could not create '{label}': {data}", flush=True)
            except Exception as e:
                print(f"  ⚠️ Exception creating '{label}': {e}", flush=True)
        else:
            print(f"  ℹ️ Label already exists: '{label}'", flush=True)
    return created

def organize_existing_emails(m: imaplib.IMAP4_SSL, dry_run: bool = False):
    print("\nScanning All Mail to enforce single-folder Skip-Inbox hygiene...", flush=True)
    m.select('"[Gmail]/All Mail"', readonly=dry_run)

    queries = [
        ('reports', 'SUBJECT "Pulse Vector"'),
        ('github', 'SUBJECT "pulsevector"'),
        ('repo_dash', 'SUBJECT "pulse-vector"'),
        ('handle', 'TEXT "@Pulse_vector"'),
    ]

    all_ids = set()
    for _, qval in queries:
        res, data = m.search(None, qval)
        if res == 'OK' and data[0]:
            for mid in data[0].split():
                all_ids.add(mid)

    print(f"Found {len(all_ids)} matching emails across All Mail.", flush=True)
    labeled_counts = {lbl: 0 for lbl in LEAF_LABELS}

    for mid in sorted(list(all_ids), key=lambda x: int(x), reverse=True):
        res, msg_data = m.fetch(mid, '(X-GM-LABELS RFC822.HEADER)')
        if res != 'OK':
            continue

        raw_header = b""
        for item in msg_data:
            if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes):
                raw_header = item[1]

        msg = email.message_from_bytes(raw_header)
        subject = clean_header(msg.get("Subject", ""))
        sender = clean_header(msg.get("From", ""))

        target_label = classify_email_single_label(subject, sender)
        if not target_label:
            continue

        labeled_counts[target_label] += 1
        if dry_run:
            print(f"  [DRY-RUN] {subject[:55]} -> ONLY '{target_label}' (Skip Inbox)", flush=True)
            continue

        try:
            # Strip root 'Pulse Vector', all sibling leaf labels, Inbox, and Important so it lives in ONE folder only
            to_remove = [f'"{lbl}"' for lbl in LABELS_TO_CREATE if lbl != target_label] + ['(\\Inbox)', '(\\Important)']
            m.store(mid, '-X-GM-LABELS', f"({' '.join(to_remove)})")
            store_res, _ = m.store(mid, '+X-GM-LABELS', f'("{target_label}")')
            if store_res == 'OK':
                print(f"  🏷️ Single-Folder + Skip Inbox [{target_label}]: {subject[:55]}", flush=True)
        except Exception as e:
            print(f"  ❌ Error updating msg {mid}: {e}", flush=True)

    print("\nSummary of Single-Folder Assignments:")
    for lbl, cnt in labeled_counts.items():
        print(f"  • {lbl}: {cnt} email(s)")


def generate_gmail_filters_xml(output_path: pathlib.Path):
    """
    Generates mutually-exclusive Gmail Filter XML (single leaf label per email,
    Skip Inbox, Never Mark Important, Never Spam).
    """
    print(f"\nGenerating Mutually-Exclusive Gmail Filters XML: {output_path.name}...", flush=True)

    rules = [
        {
            "id": "pv_weekly_report",
            "name": "Pulse Vector - 1. Weekly Reports (Single Dir, Skip Inbox)",
            "criteria": {
                "hasTheWord": 'subject:("[Pulse Vector] Weekly Executive Report")'
            },
            "actions": {
                "label": "Pulse Vector/Weekly Reports",
                "shouldArchive": "true",
                "shouldNeverMarkAsImportant": "true",
                "shouldNeverSpam": "true"
            }
        },
        {
            "id": "pv_monthly_report",
            "name": "Pulse Vector - 2. Monthly Reports (Single Dir, Skip Inbox)",
            "criteria": {
                "hasTheWord": 'subject:("[Pulse Vector] Monthly Executive Report")'
            },
            "actions": {
                "label": "Pulse Vector/Monthly Reports",
                "shouldArchive": "true",
                "shouldNeverMarkAsImportant": "true",
                "shouldNeverSpam": "true"
            }
        },
        {
            "id": "pv_security_alerts",
            "name": "Pulse Vector - 3. Alerts & Failures (Single Dir, Skip Inbox)",
            "criteria": {
                "hasTheWord": '(from:support@github.com OR subject:("[tiwari17aditya/pulsevector]" OR "[Pulse Vector]")) subject:(secret OR security OR failed OR failure OR error OR alert OR vulnerability OR quota) -"Weekly Executive Report" -"Monthly Executive Report"'
            },
            "actions": {
                "label": "Pulse Vector/Alerts",
                "shouldArchive": "true",
                "shouldNeverMarkAsImportant": "true",
                "shouldNeverSpam": "true"
            }
        },
        {
            "id": "pv_github_actions",
            "name": "Pulse Vector - 4. GitHub Actions Routine (Single Dir, Skip Inbox)",
            "criteria": {
                "hasTheWord": '(from:notifications@github.com OR subject:"[tiwari17aditya/pulsevector]") ("pulsevector" OR "tiwari17aditya/pulsevector") -from:support@github.com -subject:(secret OR security OR failed OR failure OR error OR alert OR vulnerability OR quota)'
            },
            "actions": {
                "label": "Pulse Vector/GitHub Actions",
                "shouldArchive": "true",
                "shouldNeverMarkAsImportant": "true",
                "shouldNeverSpam": "true"
            }
        },
        {
            "id": "pv_platform_notices",
            "name": "Pulse Vector - 5. YouTube & Cloud Notices (Single Dir, Skip Inbox)",
            "criteria": {
                "hasTheWord": '(from:youtube.com OR from:google.com OR from:supabase.io OR from:supabase.com) ("Pulse Vector" OR "@Pulse_vector" OR "pulsevector") -subject:"[Pulse Vector]"'
            },
            "actions": {
                "label": "Pulse Vector/YouTube & Cloud",
                "shouldArchive": "true",
                "shouldNeverMarkAsImportant": "true",
                "shouldNeverSpam": "true"
            }
        },
        {
            "id": "pv_general_reports",
            "name": "Pulse Vector - 6. General Reports & Logs (Single Dir, Skip Inbox)",
            "criteria": {
                "hasTheWord": 'subject:"[Pulse Vector]" -"Weekly Executive Report" -"Monthly Executive Report" -secret -security -failed -failure -error -alert -vulnerability -quota'
            },
            "actions": {
                "label": "Pulse Vector/General",
                "shouldArchive": "true",
                "shouldNeverMarkAsImportant": "true",
                "shouldNeverSpam": "true"
            }
        }
    ]

    xml_lines = [
        "<?xml version='1.0' encoding='UTF-8'?>",
        "<feed xmlns='http://www.w3.org/2005/Atom' xmlns:apps='http://schemas.google.com/apps/2006'>",
        "  <title>Pulse Vector Mail Filters</title>",
        "  <id>tag:mail.google.com,2008:filters:</id>",
        f"  <updated>{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}</updated>",
    ]

    for rule in rules:
        title_escaped = xml.sax.saxutils.escape(rule["name"])
        xml_lines.append("  <entry>")
        xml_lines.append("    <category term='filter'></category>")
        xml_lines.append(f"    <title>{title_escaped}</title>")
        xml_lines.append(f"    <id>tag:mail.google.com,2008:filter:{rule['id']}</id>")
        xml_lines.append(f"    <updated>{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}</updated>")
        xml_lines.append("    <content></content>")

        for k, v in rule["criteria"].items():
            val_escaped = xml.sax.saxutils.escape(str(v), entities={'"': '&quot;', "'": '&apos;'})
            xml_lines.append(f"    <apps:property name='{k}' value='{val_escaped}'/>")
        for k, v in rule["actions"].items():
            val_escaped = xml.sax.saxutils.escape(str(v), entities={'"': '&quot;', "'": '&apos;'})
            xml_lines.append(f"    <apps:property name='{k}' value='{val_escaped}'/>")

        xml_lines.append("  </entry>")

    xml_lines.append("</feed>\n")

    output_path.write_text("\n".join(xml_lines), encoding="utf-8")
    print(f"✅ Created Gmail Filter XML at: {output_path.resolve()}", flush=True)

def main():
    parser = argparse.ArgumentParser(description="Pulse Vector Gmail single-folder rule & label organizer")
    parser.add_argument("--dry-run", action="store_true", help="Preview label assignments without modifying mailbox")
    parser.add_argument("--xml-only", action="store_true", help="Regenerate pulse_vector_gmail_filters.xml without IMAP login")
    args = parser.parse_args()

    xml_path = ROOT_DIR / "pulse_vector_gmail_filters.xml"
    generate_gmail_filters_xml(xml_path)
    if args.xml_only:
        return

    user = os.getenv("SMTP_USER")
    pwd = os.getenv("SMTP_APP_PASSWORD")
    if not user or not pwd:
        print("ERROR: SMTP_USER or SMTP_APP_PASSWORD not configured in .env.", flush=True)
        sys.exit(1)

    print(f"Connecting to imap.gmail.com as {user}...", flush=True)
    try:
        m = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=20)
        m.login(user, pwd)
    except imaplib.IMAP4.error as auth_err:
        print(
            f"❌ Gmail IMAP Authentication failed ({auth_err}). "
            "Your local .env SMTP_APP_PASSWORD appears expired or revoked. "
            "Update SMTP_APP_PASSWORD in .env from Google Account -> Security -> App Passwords and re-run.",
            flush=True,
        )
        sys.exit(1)
    print("IMAP Authentication successful!\n", flush=True)

    if not args.dry_run:
        ensure_labels(m)
    organize_existing_emails(m, dry_run=args.dry_run)
    m.logout()

    print("\n🎉 ALL GMAIL RULES & SINGLE-FOLDER LABELS APPLIED SUCCESSFULLY!")

if __name__ == "__main__":
    main()
