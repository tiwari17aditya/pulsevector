# Pulse Vector - Gmail Rules & Filter Setup Guide

This guide details the **mutually-exclusive single-folder** categorization, Gmail labels, and filter rules for all Pulse Vector automated emails (`Skip Inbox` + `Never mark important` + `Never send to Spam`).

---

## 📊 1. Mutually-Exclusive Label Categories (1 Folder Per Email)

Every email matches **strictly ONE** leaf folder under `Pulse Vector/` (never duplicated in parent `Pulse Vector` + multiple subfolders):

| Category Folder (Leaf Label) | What Routes Here | Excluded From Overlapping Folders |
| :--- | :--- | :--- |
| `Pulse Vector/Weekly Reports` | `[Pulse Vector] Weekly Executive Report ...` | Excluded from `General` |
| `Pulse Vector/Monthly Reports` | `[Pulse Vector] Monthly Executive Report ...` | Excluded from `General` |
| `Pulse Vector/Alerts` | GitHub/Pipeline/Security alerts (`secret`, `failed`, `error`, `alert`, `quota`, `support@github.com`) | Excluded from `GitHub Actions` & `General` |
| `Pulse Vector/GitHub Actions` | Routine `notifications@github.com` / `[tiwari17aditya/pulsevector]` runs | Excludes failures/secrets/alerts |
| `Pulse Vector/YouTube & Cloud` | YouTube, Google Cloud, or Supabase notices referencing `Pulse Vector` / `@Pulse_vector` | Excludes `[Pulse Vector]` SMTP reports |
| `Pulse Vector/General` | Other `[Pulse Vector]` digests, logs & test emails | Excludes Weekly, Monthly & Alerts |

```text
📁 Pulse Vector
   ├── 📂 Weekly Reports      (Weekly executive reports only)
   ├── 📂 Monthly Reports     (Monthly executive reports only)
   ├── 📂 Alerts              (Pipeline failures, security & secret alerts)
   ├── 📂 GitHub Actions      (Routine workflow notifications only)
   ├── 📂 YouTube & Cloud     (YouTube / Google / Supabase platform notices)
   └── 📂 General             (Other Pulse Vector digests & logs)
```

---

## ⚡ 2. Import Clean Filters (`pulse_vector_gmail_filters.xml`)

Every `<entry>` in `pulse_vector_gmail_filters.xml` enforces:
- **Skip the Inbox (Archive it)** (`shouldArchive='true'`)
- **Never mark it as important** (`shouldNeverMarkAsImportant='true'`)
- **Never send to Spam** (`shouldNeverSpam='true'`)

1. Open **[Gmail Settings → Filters and Blocked Addresses](https://mail.google.com/mail/u/0/#settings/filters)**.
2. **Delete old duplicate Pulse Vector filters** first so old overlapping rules don't keep multi-labeling mails.
3. Click **Import filters** → select `pulse_vector_gmail_filters.xml` → **Open file**.
4. Check **Apply filter to matching conversations** (applies to existing threads too) → **Create filters**.

---

## 🛠️ 3. Apply Retroactively to All Existing Mails & Strip Duplicate Labels

Note: Self-sent emails (`send_report_email()`) no longer force-append copies into `INBOX` unless `FORCE_SELF_SENT_INBOX=true` is explicitly set.

To clean up **all existing emails** in Gmail (strip old duplicate labels + archive out of `INBOX` + unmark `Important` + assign single leaf label):

```bash
# 1. Make sure .env has an active Google App Password in SMTP_APP_PASSWORD
# 2. Preview without changes:
python scripts/organize_gmail_labels.py --dry-run

# 3. Apply to all existing emails in [Gmail]/All Mail:
python scripts/organize_gmail_labels.py
```
