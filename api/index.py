"""Backend serverless en Vercel para la PWA 100% en la nube de Frescura Natural."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel

# Asegura que los módulos raíz (brand_context, gemini_analyzer) sean importables en Vercel.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from brand_context import build_analysis_prompt
from gemini_analyzer import DEFAULT_GEMINI_MODEL, ShortAnalysis, _normalize_analysis

GEMINI_BASE = "https://generativelanguage.googleapis.com"

app = FastAPI(title="Frescura Natural Shorts Cloud API")


class GeminiInitRequest(BaseModel):
    filename: str
    mime_type: str = "video/mp4"
    size_bytes: int


class GeminiAnalyzeRequest(BaseModel):
    file_name: str
    file_uri: str
    mime_type: str = "video/mp4"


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


@app.get("/api/cloud/config")
def get_cloud_config() -> dict[str, Any]:
    return {
        "brand": "Frescura Natural Cosméticos",
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "gemini_model": _get_gemini_model(),
        "youtube_client_id": os.getenv("YOUTUBE_WEB_CLIENT_ID", "").strip(),
        "pin_required": bool(os.getenv("APP_PIN", "").strip()),
    }


@app.post("/api/cloud/gemini/init")
async def gemini_init_upload(
    payload: GeminiInitRequest,
    x_app_pin: str | None = Header(default=None),
) -> dict[str, Any]:
    """Inicia una sesión de subida resumible en Gemini File API sin exponer la API key."""
    _check_pin(x_app_pin)
    api_key = _get_gemini_key()

    url = f"{GEMINI_BASE}/upload/v1beta/files?key={api_key}"
    headers = {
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
                    {"text": build_analysis_prompt()},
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
