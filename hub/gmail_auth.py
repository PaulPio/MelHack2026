"""One-time Gmail sign-in for Muse. Read-only access.

1. In Google Cloud Console, enable the Gmail API and create an OAuth client of type "Desktop app".
2. Download its JSON and save it as hub/data/gmail_credentials.json.
3. Run:  python gmail_auth.py   (a browser opens; sign in and allow read-only access)

This writes hub/data/gmail_token.json, which the hub uses from then on. Both files stay
out of git (hub/data/ is ignored).
"""
import sys

import config
from tools.gmail import SCOPES, TOKEN_FILE

CREDENTIALS_FILE = config.DATA_DIR / "gmail_credentials.json"


def main() -> None:
    if not CREDENTIALS_FILE.exists():
        sys.exit(f"Missing {CREDENTIALS_FILE}. See the steps at the top of this file.")
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES).run_local_server(port=0)
    TOKEN_FILE.write_text(creds.to_json())
    print(f"Saved {TOKEN_FILE}. Alfred can now read your recent emails.")


if __name__ == "__main__":
    main()
