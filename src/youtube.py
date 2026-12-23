"""YouTube Shorts upload via the YouTube Data API v3 (OAuth refresh token).

Note: until your Google Cloud project passes YouTube's API audit, every video uploaded
through the API is locked to private, so keep youtube.mode = "manual" until then.
"""
import os
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def _credentials():
    from google.oauth2.credentials import Credentials

    return Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=SCOPES,
    )


def shorts_metadata(post: dict) -> dict:
    title = post.get("yt_title") or post["topic"]
    if "#shorts" not in title.lower() and len(title) <= 90:
        title = f"{title} #Shorts"
    desc = post.get("yt_description", "").strip()
    if post.get("source_url"):
        desc += f"\n\nSource: {post['source_url']}"
    desc += "\n\n" + " ".join(post.get("hashtags", [])[:8]) + " #Shorts"
    return {"title": title[:100], "description": desc[:4900],
            "tags": [t.lstrip("#") for t in post.get("yt_tags", [])][:15]}


def upload_short(video: Path, post: dict, cfg: dict) -> str:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    yt = build("youtube", "v3", credentials=_credentials(), cache_discovery=False)
    meta = shorts_metadata(post)
    body = {
        "snippet": {**meta, "categoryId": cfg["youtube"].get("category_id", "28")},
        "status": {"privacyStatus": cfg["youtube"].get("privacy", "public"),
                   "selfDeclaredMadeForKids": False},
    }
    if cfg["youtube"].get("synthetic_media", True):
        body["status"]["containsSyntheticMedia"] = True

    def _upload(b):
        req = yt.videos().insert(part="snippet,status", body=b,
                                 media_body=MediaFileUpload(str(video), mimetype="video/mp4",
                                                            resumable=True, chunksize=8 * 1024 * 1024))
        resp = None
        while resp is None:
            _, resp = req.next_chunk()
        return resp["id"]

    try:
        return _upload(body)
    except Exception as e:
        if "containsSyntheticMedia" in str(e):
            body["status"].pop("containsSyntheticMedia")
            return _upload(body)
        raise


def auth_flow(client_secret_file: str) -> None:
    """One-time, on your PC: opens a browser, prints the refresh token to store as a secret."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(client_secret_file, SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    print("\nAdd these as GitHub secrets:\n")
    print(f"YT_CLIENT_ID      = {creds.client_id}")
    print(f"YT_CLIENT_SECRET  = {creds.client_secret}")
    print(f"YT_REFRESH_TOKEN  = {creds.refresh_token}")
