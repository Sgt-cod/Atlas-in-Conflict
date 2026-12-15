"""YouTube Data API: upload, privacy change (rollback), delete. Credentials = authorized-user JSON (YOUTUBE_CREDENTIALS)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .config import Settings
from .logging_setup import get_logger

log = get_logger("youtube")
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube"]


class YouTube:
    def __init__(self, settings: Settings):
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        raw = settings.require("YOUTUBE_CREDENTIALS")["YOUTUBE_CREDENTIALS"]
        try:
            info = json.loads(raw)
        except json.JSONDecodeError as e:
            raise RuntimeError("YOUTUBE_CREDENTIALS is not valid JSON") from e
        missing = [k for k in ("client_id", "client_secret", "refresh_token") if not info.get(k)]
        if missing:
            raise RuntimeError(f"YOUTUBE_CREDENTIALS missing keys: {missing}")
        info.setdefault("token_uri", "https://oauth2.googleapis.com/token")
        self.s = settings
        self.api = build("youtube", "v3", credentials=Credentials.from_authorized_user_info(info, SCOPES), cache_discovery=False)

    def channel_title(self) -> str:
        r = self.api.channels().list(part="snippet", mine=True).execute()
        return (r.get("items") or [{}])[0].get("snippet", {}).get("title", "?")

    def upload(self, video: Path, title: str, description: str, tags: list[str], privacy: str | None = None,
               thumbnail: Path | None = None, publish_at: datetime | None = None) -> dict:
        from googleapiclient.http import MediaFileUpload

        privacy = privacy or self.s.get("youtube.privacy", "private")
        status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": bool(self.s.get("youtube.made_for_kids", False))}
        syn = self.s.get("youtube.contains_synthetic_media")
        if syn is not None:
            status["containsSyntheticMedia"] = bool(syn)
        if publish_at:
            status.update(privacyStatus="private", publishAt=publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"))
        body = {"snippet": {"title": title, "description": description, "tags": tags,
                            "categoryId": str(self.s.get("youtube.category_id", "25")),
                            "defaultLanguage": self.s.get("youtube.default_language", "en"),
                            "defaultAudioLanguage": self.s.get("youtube.default_language", "en")},
                "status": status}
        req = self.api.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(video), resumable=True, chunksize=8 * 1024 * 1024))
        resp = None
        while resp is None:
            _, resp = req.next_chunk()
        vid = resp["id"]
        log.info("uploaded video id=%s privacy=%s", vid, privacy)
        if thumbnail and Path(thumbnail).exists():
            try:
                self.api.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumbnail))).execute()
            except Exception as e:  # noqa: BLE001
                log.warning("thumbnail not set: %s", e)
        return {"video_id": vid, "url": f"https://youtu.be/{vid}", "privacy": status["privacyStatus"]}

    def set_privacy(self, video_id: str, privacy: str = "private") -> None:
        cur = self.api.videos().list(part="status", id=video_id).execute()
        items = cur.get("items") or []
        if not items:
            raise RuntimeError(f"video {video_id} not found (already deleted?)")
        st = items[0]["status"]
        st["privacyStatus"] = privacy
        st.pop("publishAt", None)
        self.api.videos().update(part="status", body={"id": video_id, "status": st}).execute()
        log.info("video %s → %s", video_id, privacy)

    def delete(self, video_id: str) -> None:
        self.api.videos().delete(id=video_id).execute()
        log.info("video %s deleted", video_id)
