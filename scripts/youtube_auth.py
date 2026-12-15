#!/usr/bin/env python3
"""One-time, LOCAL helper: creates the YOUTUBE_CREDENTIALS JSON for the ENGLISH channel.

1. Google Cloud console → (new project recommended) → enable "YouTube Data API v3"
2. OAuth consent screen → publish to "In production" (in "Testing" the refresh token expires after 7 days)
3. Credentials → Create OAuth client ID → Desktop app → download as client_secret.json (next to this script's cwd)
4. python scripts/youtube_auth.py   → sign in choosing the BRAND ACCOUNT / channel of the English channel
5. Paste the content of youtube_credentials.json into the GitHub secret YOUTUBE_CREDENTIALS, then delete both files.
"""
import json
import sys
from pathlib import Path

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube"]
secret = Path(sys.argv[1] if len(sys.argv) > 1 else "client_secret.json")
if not secret.exists():
    sys.exit(f"{secret} not found — see the docstring at the top of this file")
flow = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
if not creds.refresh_token:
    sys.exit("No refresh_token returned. Revoke the app at myaccount.google.com/permissions and retry.")
out = Path("youtube_credentials.json")
out.write_text(json.dumps({"client_id": creds.client_id, "client_secret": creds.client_secret,
                           "refresh_token": creds.refresh_token, "token_uri": creds.token_uri, "scopes": SCOPES}))
yt = build("youtube", "v3", credentials=Credentials.from_authorized_user_info(json.loads(out.read_text()), SCOPES), cache_discovery=False)
title = (yt.channels().list(part="snippet", mine=True).execute().get("items") or [{}])[0].get("snippet", {}).get("title")
print(f"\nAuthorised channel: {title!r}  ← must be the ENGLISH channel, not Canal 55")
print(f"Credentials written to {out.resolve()} — paste into the YOUTUBE_CREDENTIALS secret, then delete the file.")
