"""Subida resumible, programación y primer comentario en YouTube Data API v3."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from gemini_analyzer import ShortAnalysis

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]

YOUTUBE_CATEGORY_HOWTO_STYLE = "26"
YOUTUBE_LANGUAGE_ES_LATAM = "es-419"


class QuotaExceededError(RuntimeError):
    """Se lanza cuando YouTube Data API v3 reporta cuota diaria agotada."""


@dataclass(frozen=True)
class UploadResult:
    video_id: str
    studio_url: str
    watch_url: str
    privacy_status: str
    publish_at_utc: str | None
    suggested_publish_at_utc: str | None
    schedule_fallback_used: bool
    comment_posted: bool
    comment_error: str | None


def _extract_error_reason(err: HttpError) -> tuple[int, str, str]:
    status = getattr(err.resp, "status", 0)
    reason = ""
    message = str(err)
    try:
        payload = json.loads(err.content.decode("utf-8"))
        error_obj = payload.get("error", {})
        message = error_obj.get("message", message)
        errors = error_obj.get("errors", [])
        if errors:
            reason = errors[0].get("reason", "")
    except Exception:
        pass
    return status, reason, message


def _is_quota_error(err: HttpError) -> bool:
    _, reason, message = _extract_error_reason(err)
    return reason in {"quotaExceeded", "dailyLimitExceeded"} or "quotaExceeded" in message


def _is_publish_at_rejection(err: HttpError) -> bool:
    status, reason, message = _extract_error_reason(err)
    lowered = f"{reason} {message}".lower()
    if status in {400, 403} and any(
        token in lowered
        for token in (
            "publishat",
            "publish_at",
            "invalidpublishat",
            "forbidden",
            "verified",
            "audit",
            "schedule",
        )
    ):
        return True
    return False


def get_youtube_service(
    client_secret_path: Path = Path("client_secret.json"),
    token_path: Path = Path("token.json"),
):
    """Autentica con OAuth 2.0 y guarda/refresca `token.json`."""
    creds: Credentials | None = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not client_secret_path.exists():
                raise FileNotFoundError(
                    f"No se encontró '{client_secret_path}'. Descárgalo desde Google Cloud Console "
                    "(ver README.md)."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(client_secret_path), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def _execute_resumable_upload(
    youtube,
    video_path: Path,
    body: dict,
    on_progress: Callable[[int], None] | None = None,
) -> dict:
    media = MediaFileUpload(
        str(video_path),
        chunksize=4 * 1024 * 1024,  # 4 MB por chunk
        resumable=True,
    )
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status and on_progress is not None:
            on_progress(int(status.progress() * 100))
    if on_progress is not None:
        on_progress(100)
    return response


def _post_first_comment(youtube, video_id: str, comment_text: str) -> tuple[bool, str | None]:
    """Intenta publicar el primer comentario con un reintento breve (no fatal si falla)."""
    if not comment_text.strip():
        return False, "Comentario vacío."

    body = {
        "snippet": {
            "videoId": video_id,
            "topLevelComment": {
                "snippet": {
                    "textOriginal": comment_text.strip(),
                }
            },
        }
    }

    last_error: str | None = None
    for attempt in range(2):
        if attempt == 0:
            time.sleep(5)
        else:
            time.sleep(8)
        try:
            youtube.commentThreads().insert(part="snippet", body=body).execute()
            return True, None
        except HttpError as err:
            if _is_quota_error(err):
                return False, "Cuota agotada al intentar publicar el comentario."
            _, reason, message = _extract_error_reason(err)
            last_error = f"{reason}: {message}".strip(": ")
        except Exception as err:
            last_error = str(err)

    return False, last_error


def upload_short(
    youtube,
    video_path: Path,
    analysis: ShortAnalysis,
    *,
    schedule: bool,
    publish_at_utc: str | None = None,
    default_privacy: str | None = None,
    on_progress: Callable[[int], None] | None = None,
) -> UploadResult:
    """Sube un Short a YouTube con metadatos SEO, programación opcional y primer comentario."""
    resolved_default_privacy = (
        default_privacy or os.getenv("DEFAULT_PRIVACY", "private")
    ).strip().lower()

    snippet = {
        "title": analysis.title,
        "description": analysis.description,
        "tags": analysis.tags,
        "categoryId": YOUTUBE_CATEGORY_HOWTO_STYLE,
        "defaultLanguage": YOUTUBE_LANGUAGE_ES_LATAM,
        "defaultAudioLanguage": YOUTUBE_LANGUAGE_ES_LATAM,
    }

    status_block: dict = {
        "selfDeclaredMadeForKids": False,
    }

    if schedule and publish_at_utc:
        status_block["privacyStatus"] = "private"
        status_block["publishAt"] = publish_at_utc
    else:
        status_block["privacyStatus"] = resolved_default_privacy

    body = {"snippet": snippet, "status": status_block}
    schedule_fallback_used = False
    applied_publish_at: str | None = publish_at_utc if schedule else None

    try:
        response = _execute_resumable_upload(youtube, video_path, body, on_progress=on_progress)
    except HttpError as err:
        if _is_quota_error(err):
            raise QuotaExceededError(
                "Cuota diaria de YouTube Data API v3 agotada (quotaExceeded)."
            ) from err

        if schedule and publish_at_utc and _is_publish_at_rejection(err):
            # Reintento automático como privado sin publishAt si el proyecto/cuenta restringe programación.
            schedule_fallback_used = True
            applied_publish_at = None
            fallback_body = {
                "snippet": snippet,
                "status": {
                    "privacyStatus": "private",
                    "selfDeclaredMadeForKids": False,
                },
            }
            try:
                response = _execute_resumable_upload(
                    youtube, video_path, fallback_body, on_progress=on_progress
                )
            except HttpError as fallback_err:
                if _is_quota_error(fallback_err):
                    raise QuotaExceededError(
                        "Cuota diaria de YouTube Data API v3 agotada (quotaExceeded)."
                    ) from fallback_err
                raise
        else:
            raise

    video_id = response["id"]
    comment_posted, comment_error = _post_first_comment(youtube, video_id, analysis.first_comment)

    return UploadResult(
        video_id=video_id,
        studio_url=f"https://studio.youtube.com/video/{video_id}/edit",
        watch_url=f"https://www.youtube.com/shorts/{video_id}",
        privacy_status=body["status"]["privacyStatus"]
        if not schedule_fallback_used
        else "private",
        publish_at_utc=applied_publish_at,
        suggested_publish_at_utc=publish_at_utc,
        schedule_fallback_used=schedule_fallback_used,
        comment_posted=comment_posted,
        comment_error=comment_error,
    )
