"""Backend serverless en Vercel para la PWA 100% en la nube de Frescura Natural."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Cookie, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

# Asegura que los módulos raíz (brand_context, gemini_analyzer) sean importables en Vercel.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from brand_context import build_analysis_prompt
from gemini_analyzer import DEFAULT_GEMINI_MODEL, ShortAnalysis, _normalize_analysis

GEMINI_BASE = "https://generativelanguage.googleapis.com"
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
YOUTUBE_SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload "
    "https://www.googleapis.com/auth/youtube.force-ssl"
)
SESSION_COOKIE_NAME = "fn_yt_session"
STATE_COOKIE_NAME = "fn_oauth_state"
SESSION_MAX_AGE_SECONDS = 7 * 24 * 3600  # 7 días

app = FastAPI(title="Frescura Natural Shorts Cloud API")


class GeminiInitRequest(BaseModel):
    filename: str
    mime_type: str = "video/mp4"
    size_bytes: int


class GeminiAnalyzeRequest(BaseModel):
    file_name: str
    file_uri: str
    mime_type: str = "video/mp4"
    extra_catalog: str = ""


class GeminiOptimizeExistingRequest(BaseModel):
    video_id: str
    current_title: str = ""
    current_description: str = ""
    current_tags: list[str] = []
    privacy_status: str = "private"
    thumbnail_url: str = ""
    extra_catalog: str = ""


def _check_pin(x_app_pin: str | None) -> None:
    expected = os.getenv("APP_PIN", "").strip()
    if expected and (x_app_pin or "").strip() != expected:
        raise HTTPException(status_code=401, detail="PIN de acceso incorrecto.")


def _get_gemini_key() -> str:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise HTTPException(
            status_code=500,
            detail="Falta configurar GEMINI_API_KEY en las variables de entorno de Vercel.",
        )
    return key


def _get_gemini_model() -> str:
    return os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL


def _get_yt_oauth_config() -> tuple[str, str]:
    client_id = os.getenv("YOUTUBE_WEB_CLIENT_ID", "").strip()
    client_secret = os.getenv("YOUTUBE_WEB_CLIENT_SECRET", "").strip()
    return client_id, client_secret


def _get_fernet() -> Fernet:
    _, client_secret = _get_yt_oauth_config()
    seed = f"{client_secret}:{os.getenv('APP_PIN', '')}:fn-yt-v1".encode("utf-8")
    key = base64.urlsafe_b64encode(hashlib.sha256(seed).digest())
    return Fernet(key)


def _build_callback_url(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme or "https"
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}/api/cloud/auth/callback"


def _is_https_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme or ""
    return proto.lower() == "https"


@app.get("/api/cloud/config")
def get_cloud_config() -> dict[str, Any]:
    client_id, client_secret = _get_yt_oauth_config()
    return {
        "brand": "Frescura Natural Cosméticos",
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "gemini_model": _get_gemini_model(),
        "youtube_client_id": client_id,
        "persistent_auth_enabled": bool(client_id and client_secret),
        "pin_required": bool(os.getenv("APP_PIN", "").strip()),
    }


@app.get("/api/cloud/auth/login")
def yt_oauth_login(request: Request) -> RedirectResponse:
    """Inicia flujo OAuth con refresh_token para mantener sesión activa hasta 7 días."""
    client_id, client_secret = _get_yt_oauth_config()
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=500,
            detail="Falta configurar YOUTUBE_WEB_CLIENT_ID y YOUTUBE_WEB_CLIENT_SECRET en Vercel.",
        )

    state = secrets.token_urlsafe(24)
    redirect_uri = _build_callback_url(request)
    params = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": YOUTUBE_SCOPES,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    )
    resp = RedirectResponse(url=f"{GOOGLE_AUTH_URL}?{params}", status_code=302)
    resp.set_cookie(
        key=STATE_COOKIE_NAME,
        value=state,
        max_age=600,
        httponly=True,
        secure=_is_https_request(request),
        samesite="lax",
    )
    return resp


@app.get("/api/cloud/auth/callback")
async def yt_oauth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    fn_oauth_state: str | None = Cookie(default=None),
) -> RedirectResponse:
    """Recibe el código de Google, obtiene refresh_token y guarda cookie cifrada de 7 días."""
    if error:
        return RedirectResponse(url=f"/?yt_error={error}", status_code=302)
    if not code or not state or not fn_oauth_state or not secrets.compare_digest(state, fn_oauth_state):
        return RedirectResponse(url="/?yt_error=invalid_state", status_code=302)

    client_id, client_secret = _get_yt_oauth_config()
    redirect_uri = _build_callback_url(request)

    async with httpx.AsyncClient(timeout=20.0) as client:
        token_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if token_resp.status_code >= 400:
            return RedirectResponse(url="/?yt_error=token_exchange_failed", status_code=302)
        token_data = token_resp.json()

    session_payload = {
        "access_token": token_data.get("access_token", ""),
        "refresh_token": token_data.get("refresh_token", ""),
        "expires_at": int(time.time()) + int(token_data.get("expires_in", 3500)),
    }
    encrypted = _get_fernet().encrypt(json.dumps(session_payload).encode("utf-8")).decode("ascii")

    resp = RedirectResponse(url="/?yt_connected=1", status_code=302)
    resp.delete_cookie(STATE_COOKIE_NAME)
    resp.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=encrypted,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=_is_https_request(request),
        samesite="lax",
    )
    return resp


@app.get("/api/cloud/auth/token")
async def yt_oauth_get_token(
    request: Request,
    x_app_pin: str | None = Header(default=None),
    fn_yt_session: str | None = Cookie(default=None),
) -> JSONResponse:
    """Devuelve un access_token vigente (renovándolo automáticamente con refresh_token si expiró)."""
    _check_pin(x_app_pin)
    client_id, client_secret = _get_yt_oauth_config()
    if not fn_yt_session or not client_id or not client_secret:
        return JSONResponse({"connected": False})

    try:
        raw = _get_fernet().decrypt(fn_yt_session.encode("ascii"))
        session = json.loads(raw.decode("utf-8"))
    except (InvalidToken, Exception):
        resp = JSONResponse({"connected": False})
        resp.delete_cookie(SESSION_COOKIE_NAME)
        return resp

    now = int(time.time())
    access_token = session.get("access_token", "")
    refresh_token = session.get("refresh_token", "")
    expires_at = int(session.get("expires_at", 0))

    if access_token and expires_at - now > 90:
        return JSONResponse(
            {
                "connected": True,
                "access_token": access_token,
                "expires_in": expires_at - now,
            }
        )

    if not refresh_token:
        resp = JSONResponse({"connected": False})
        resp.delete_cookie(SESSION_COOKIE_NAME)
        return resp

    async with httpx.AsyncClient(timeout=20.0) as client:
        refresh_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if refresh_resp.status_code >= 400:
            resp = JSONResponse({"connected": False})
            resp.delete_cookie(SESSION_COOKIE_NAME)
            return resp
        refreshed = refresh_resp.json()

    new_access = refreshed.get("access_token", "")
    new_expires_in = int(refreshed.get("expires_in", 3500))
    session["access_token"] = new_access
    session["expires_at"] = now + new_expires_in

    encrypted = _get_fernet().encrypt(json.dumps(session).encode("utf-8")).decode("ascii")
    resp = JSONResponse(
        {
            "connected": True,
            "access_token": new_access,
            "expires_in": new_expires_in,
        }
    )
    resp.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=encrypted,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=_is_https_request(request),
        samesite="lax",
    )
    return resp


@app.post("/api/cloud/auth/logout")
def yt_oauth_logout() -> JSONResponse:
    resp = JSONResponse({"connected": False})
    resp.delete_cookie(SESSION_COOKIE_NAME)
    return resp


@app.post("/api/cloud/gemini/init")
async def gemini_init_upload(
    request: Request,
    payload: GeminiInitRequest,
    x_app_pin: str | None = Header(default=None),
) -> dict[str, Any]:
    """Inicia una sesión de subida resumible en Gemini File API sin exponer la API key."""
    _check_pin(x_app_pin)
    api_key = _get_gemini_key()

    proto = request.headers.get("x-forwarded-proto") or request.url.scheme or "https"
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    origin = request.headers.get("origin") or f"{proto}://{host}"

    url = f"{GEMINI_BASE}/upload/v1beta/files?key={api_key}"
    headers = {
        "Origin": origin,
        "X-Goog-Upload-Protocol": "resumable",
        "X-Goog-Upload-Command": "start",
        "X-Goog-Upload-Header-Content-Length": str(payload.size_bytes),
        "X-Goog-Upload-Header-Content-Type": payload.mime_type or "video/mp4",
        "Content-Type": "application/json",
    }
    body = {"file": {"display_name": payload.filename}}

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, headers=headers, json=body)
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=resp.status_code,
                detail=f"Gemini init error: {resp.text[:300]}",
            )
        upload_url = resp.headers.get("x-goog-upload-url")
        if not upload_url:
            raise HTTPException(
                status_code=502,
                detail="Gemini no devolvió X-Goog-Upload-URL.",
            )

    return {"upload_url": upload_url}


@app.post("/api/cloud/gemini/chunk")
async def gemini_upload_chunk(
    request: Request,
    x_upload_url: str = Header(...),
    x_upload_offset: int = Header(...),
    x_upload_final: str = Header(default="false"),
    x_app_pin: str | None = Header(default=None),
) -> dict[str, Any]:
    """Reenvía un fragmento (<= 3 MB) del video hacia la sesión resumible de Gemini."""
    _check_pin(x_app_pin)

    if not x_upload_url.startswith(f"{GEMINI_BASE}/upload/"):
        raise HTTPException(status_code=400, detail="URL de subida inválida.")

    chunk_bytes = await request.body()
    if not chunk_bytes:
        raise HTTPException(status_code=400, detail="Fragmento vacío.")

    is_final = x_upload_final.strip().lower() == "true"
    command = "upload, finalize" if is_final else "upload"

    headers = {
        "Content-Length": str(len(chunk_bytes)),
        "X-Goog-Upload-Offset": str(x_upload_offset),
        "X-Goog-Upload-Command": command,
    }

    async with httpx.AsyncClient(timeout=55.0) as client:
        resp = await client.post(x_upload_url, headers=headers, content=chunk_bytes)
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=resp.status_code,
                detail=f"Gemini chunk error: {resp.text[:300]}",
            )
        if is_final:
            data = resp.json()
            file_obj = data.get("file", data)
            return {
                "status": "finalized",
                "file": {
                    "name": file_obj.get("name"),
                    "uri": file_obj.get("uri"),
                    "state": file_obj.get("state"),
                    "mimeType": file_obj.get("mimeType"),
                },
            }

    return {"status": "uploaded", "bytes": len(chunk_bytes)}


@app.get("/api/cloud/gemini/file-status")
async def gemini_file_status(
    name: str,
    x_app_pin: str | None = Header(default=None),
) -> dict[str, Any]:
    """Consulta el estado del archivo en Gemini File API (PROCESSING / ACTIVE / FAILED)."""
    _check_pin(x_app_pin)
    api_key = _get_gemini_key()

    clean_name = name.lstrip("/")
    if not clean_name.startswith("files/"):
        raise HTTPException(status_code=400, detail="Nombre de archivo Gemini inválido.")

    url = f"{GEMINI_BASE}/v1beta/{clean_name}?key={api_key}"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(url)
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=resp.status_code,
                detail=f"Gemini file status error: {resp.text[:300]}",
            )
        data = resp.json()

    return {
        "name": data.get("name"),
        "uri": data.get("uri"),
        "state": data.get("state"),
        "mimeType": data.get("mimeType"),
    }


@app.post("/api/cloud/gemini/analyze")
async def gemini_analyze_file(
    payload: GeminiAnalyzeRequest,
    x_app_pin: str | None = Header(default=None),
) -> dict[str, Any]:
    """Ejecuta el análisis SEO multimodal y elimina el archivo remoto en Gemini al terminar."""
    _check_pin(x_app_pin)
    api_key = _get_gemini_key()
    model = _get_gemini_model()

    clean_name = payload.file_name.lstrip("/")
    gen_url = f"{GEMINI_BASE}/v1beta/models/{model}:generateContent?key={api_key}"
    prompt_text = build_analysis_prompt()
    if payload.extra_catalog.strip():
        prompt_text += (
            "\n\nPRODUCTOS NUEVOS O PROMOCIONES VIGENTES AGREGADAS POR LA MARCA:\n"
            + payload.extra_catalog.strip()
        )
    request_body = {
        "contents": [
            {
                "parts": [
                    {
                        "file_data": {
                            "mime_type": payload.mime_type or "video/mp4",
                            "file_uri": payload.file_uri,
                        }
                    },
                    {"text": prompt_text},
                ]
            }
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": ShortAnalysis.model_json_schema(),
        },
    }

    async with httpx.AsyncClient(timeout=55.0) as client:
        try:
            resp = await client.post(gen_url, json=request_body)
            if resp.status_code >= 400:
                raise HTTPException(
                    status_code=resp.status_code,
                    detail=f"Gemini generateContent error: {resp.text[:400]}",
                )
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise HTTPException(status_code=502, detail="Gemini no devolvió candidatos.")
            parts = candidates[0].get("content", {}).get("parts") or []
            raw_text = "".join(p.get("text", "") for p in parts).strip()
            if not raw_text:
                raise HTTPException(status_code=502, detail="Gemini devolvió texto vacío.")

            analysis = _normalize_analysis(ShortAnalysis.model_validate_json(raw_text))
            return {"analysis": analysis.model_dump()}
        finally:
            if clean_name.startswith("files/"):
                try:
                    await client.delete(f"{GEMINI_BASE}/v1beta/{clean_name}?key={api_key}")
                except Exception:
                    pass


@app.post("/api/cloud/gemini/optimize-existing")
async def gemini_optimize_existing_video(
    payload: GeminiOptimizeExistingRequest,
    x_app_pin: str | None = Header(default=None),
) -> dict[str, Any]:
    """Genera ficha SEO con Gemini para un video que ya existe en el canal de YouTube.

    - Si el video es público, intenta analizar el video completo directamente por URL de YouTube.
    - Si es privado/oculto o Gemini no puede leer la URL, usa la miniatura + metadatos actuales.
    """
    _check_pin(x_app_pin)
    api_key = _get_gemini_key()
    model = _get_gemini_model()

    extra_context = (
        "\n\nCONTEXTO DEL VIDEO EXISTENTE EN EL CANAL:\n"
        f"- Título actual: {payload.current_title or '(vacío)'}\n"
        f"- Descripción actual: {payload.current_description or '(vacía)'}\n"
        f"- Tags actuales: {', '.join(payload.current_tags) if payload.current_tags else '(vacíos)'}\n"
        "Genera una ficha SEO mejorada y completa para YouTube Shorts en Colombia."
    )
    if payload.extra_catalog.strip():
        extra_context += (
            "\n\nPRODUCTOS NUEVOS O PROMOCIONES VIGENTES AGREGADAS POR LA MARCA:\n"
            + payload.extra_catalog.strip()
        )
    prompt_text = build_analysis_prompt() + extra_context
    gen_url = f"{GEMINI_BASE}/v1beta/models/{model}:generateContent?key={api_key}"
    gen_config = {
        "responseMimeType": "application/json",
        "responseJsonSchema": ShortAnalysis.model_json_schema(),
    }

    async with httpx.AsyncClient(timeout=55.0) as client:
        # 1) Si es público, intentar análisis directo del video de YouTube
        if payload.privacy_status.lower() == "public" and payload.video_id:
            yt_url = f"https://www.youtube.com/watch?v={payload.video_id}"
            body_video = {
                "contents": [
                    {
                        "parts": [
                            {"file_data": {"file_uri": yt_url}},
                            {"text": prompt_text},
                        ]
                    }
                ],
                "generationConfig": gen_config,
            }
            resp = await client.post(gen_url, json=body_video)
            if resp.status_code < 400:
                data = resp.json()
                candidates = data.get("candidates") or []
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts") or []
                    raw_text = "".join(p.get("text", "") for p in parts).strip()
                    if raw_text:
                        analysis = _normalize_analysis(ShortAnalysis.model_validate_json(raw_text))
                        return {"analysis": analysis.model_dump(), "source": "youtube_video"}

        # 2) Fallback: miniatura + metadatos actuales (videos privados/programados/ocultos)
        parts_fallback: list[dict[str, Any]] = []
        thumb_url = payload.thumbnail_url or (
            f"https://i.ytimg.com/vi/{payload.video_id}/hqdefault.jpg" if payload.video_id else ""
        )
        if thumb_url:
            try:
                t_resp = await client.get(thumb_url, timeout=12.0)
                if t_resp.status_code == 200 and t_resp.content:
                    mime = t_resp.headers.get("content-type", "image/jpeg").split(";")[0]
                    parts_fallback.append(
                        {
                            "inline_data": {
                                "mime_type": mime,
                                "data": base64.b64encode(t_resp.content).decode("ascii"),
                            }
                        }
                    )
            except Exception:
                pass

        parts_fallback.append({"text": prompt_text})
        resp = await client.post(
            gen_url,
            json={
                "contents": [{"parts": parts_fallback}],
                "generationConfig": gen_config,
            },
        )
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=resp.status_code,
                detail=f"Gemini optimize error: {resp.text[:400]}",
            )
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise HTTPException(status_code=502, detail="Gemini no devolvió candidatos.")
        parts = candidates[0].get("content", {}).get("parts") or []
        raw_text = "".join(p.get("text", "") for p in parts).strip()
        if not raw_text:
            raise HTTPException(status_code=502, detail="Gemini devolvió texto vacío.")

        analysis = _normalize_analysis(ShortAnalysis.model_validate_json(raw_text))
        return {"analysis": analysis.model_dump(), "source": "thumbnail_and_metadata"}
