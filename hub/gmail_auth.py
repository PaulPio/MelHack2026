"""One-off Gmail consent: writes hub/data/token.json for email.py.

Run:  python hub/gmail_auth.py
It opens a browser, asks for consent once, and saves the refresh token where
_gmail() expects it. Delete hub/client_secret.json and this script after the
demo if you do not want them in the repo.
"""
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

HUB_DIR = Path(__file__).resolve().parent
SECRET = HUB_DIR / "client_secret.json"
TOKEN = HUB_DIR / "data" / "token.json"

# Same scopes as email.py's SCOPES: read mail and manage drafts, nothing else.
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
]


def _whoami() -> None:
    """Print the mailbox address the token belongs to (used by smoke tests)."""
    from googleapiclient.discovery import build

    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    svc = build("gmail", "v1", credentials=creds, cache_discovery=False)
    print("PROFILE:" + svc.users().getProfile(userId="me").execute()["emailAddress"])


def main() -> None:
    TOKEN.parent.mkdir(exist_ok=True)
    if TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            TOKEN.write_text(creds.to_json(), encoding="utf-8")
            print("Refreshed the existing token.")
            return
        print("A token already exists; delete hub/data/token.json to re-consent.")
        return
    if not SECRET.exists():
        raise SystemExit(f"Missing {SECRET}. Download the OAuth client JSON from Google Cloud.")
    flow = InstalledAppFlow.from_client_secrets_file(str(SECRET), SCOPES)
    creds = flow.run_local_server(port=0)
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    print(f"Saved token to {TOKEN}. The hub now uses Gmail instead of the demo mailbox.")


if __name__ == "__main__":
    main()
