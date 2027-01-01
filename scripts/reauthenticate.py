import os
import sys
import pathlib
import argparse
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SRC_DIR = pathlib.Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core.config import CA_YOUTUBE_CHANNEL_ID, CA_YOUTUBE_HANDLE, CA_TOKEN_PATH

SCOPES = [
    'https://www.googleapis.com/auth/youtube.upload',
    'https://www.googleapis.com/auth/youtube.force-ssl'
]


def main():
    parser = argparse.ArgumentParser(description="Authorize Pulse Vector / DailyPoints YouTube OAuth token")
    parser.add_argument(
        "--channel",
        choices=["pulse", "ca"],
        default="pulse",
        help="Target channel profile: 'pulse' (token.json for @Pulse_vector) or 'ca' (ca_token.json for @dpcurrrentaffairs)",
    )
    args = parser.parse_args()

    is_ca = args.channel == "ca"
    if is_ca:
        token_file = CA_TOKEN_PATH
        secret_name = "YOUTUBE_CA_TOKEN_JSON"
        target_label = f"DailyPoints Current Affairs ({CA_YOUTUBE_HANDLE} / {CA_YOUTUBE_CHANNEL_ID})"
    else:
        token_file = 'credentials/token.json' if os.path.exists('credentials') else 'token.json'
        secret_name = "YOUTUBE_TOKEN_JSON"
        target_label = "Pulse Vector (@Pulse_vector)"

    client_secrets_file = (
        'credentials/client_secrets.json'
        if os.path.exists('credentials/client_secrets.json')
        else 'client_secrets.json'
    )

    if os.path.exists(token_file):
        print(f"Removing old {token_file}...")
        try:
            os.remove(token_file)
        except Exception as e:
            print(f"Warning: Could not remove {token_file}: {e}")

    print(f"Starting local OAuth flow for: {target_label}")
    if is_ca:
        print(f"IMPORTANT: In the browser channel selector, choose '{target_label}'!")

    try:
        flow = InstalledAppFlow.from_client_secrets_file(client_secrets_file, SCOPES)
        creds = flow.run_local_server(port=0)

        yt = build('youtube', 'v3', credentials=creds)
        ch_items = yt.channels().list(mine=True, part='id,snippet').execute().get('items', [])
        if ch_items:
            actual_id = ch_items[0].get('id', '')
            actual_title = ch_items[0].get('snippet', {}).get('title', 'Unknown')
            actual_handle = ch_items[0].get('snippet', {}).get('customUrl', '')
            print(f"Authenticated channel: {actual_title} ({actual_handle} | {actual_id})")
            if is_ca and CA_YOUTUBE_CHANNEL_ID and actual_id != CA_YOUTUBE_CHANNEL_ID:
                print(
                    f"[ERROR] Selected '{actual_title}' ({actual_id}), NOT {CA_YOUTUBE_CHANNEL_ID}! "
                    f"Aborted saving {token_file}. Re-run and pick {CA_YOUTUBE_HANDLE}."
                )
                sys.exit(1)

        pathlib.Path(token_file).parent.mkdir(parents=True, exist_ok=True)
        with open(token_file, 'w', encoding='utf-8') as token:
            token.write(creds.to_json())

        print(f"[SUCCESS] Saved OAuth token to {token_file}!")
        print(f"\n=================== NEW {secret_name} ===================")
        print(creds.to_json())
        print("==============================================================")
        print(f"\nNext step: Run `python scripts/sync_secrets.py` or add `{secret_name}` to GitHub Repository Secrets.")
    except Exception as e:
        print(f"[ERROR] Authentication flow failed: {e}")


if __name__ == '__main__':
    main()
