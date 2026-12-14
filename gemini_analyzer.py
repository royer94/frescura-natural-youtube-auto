"""Análisis multimodal de videos con el SDK oficial `google-genai`."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from brand_context import build_analysis_prompt

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
POLL_INTERVAL_SECONDS = 3
POLL_TIMEOUT_SECONDS = 300


class PolicyCheck(BaseModel):
    has_commercial_audio_risk: bool = Field(
        description="True si se detecta música comercial o de terceros con riesgo de copyright."
    )
    has_medical_claim_risk: bool = Field(
        description="True si hay afirmaciones que suenen médicas o curativas."
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Advertencias específicas detectadas en audio, texto o guion.",
    )


class ShortAnalysis(BaseModel):
    content_type: Literal["estacional", "educativo", "producto"]
    detected_products: list[str] = Field(default_factory=list)
    title: str
    description: str
    tags: list[str] = Field(default_factory=list)
    first_comment: str
    policy_check: PolicyCheck


def _normalize_analysis(analysis: ShortAnalysis) -> ShortAnalysis:
    """Asegura límites de YouTube Shorts (título <= 60, tags sin '#', #Shorts en descripción)."""
    title = analysis.title.strip()
    if len(title) > 60:
        title = title[:57].rstrip() + "..."

    description = analysis.description.strip()
    if "#shorts" not in description.lower():
        description = f"{description}\n\n#Shorts"

    clean_tags: list[str] = []
    seen: set[str] = set()
    for raw_tag in analysis.tags:
        tag = raw_tag.strip().lstrip("#").strip()
        key = tag.lower()
        if tag and key not in seen:
            seen.add(key)
            clean_tags.append(tag)
    clean_tags = clean_tags[:12]

    return analysis.model_copy(
        update={
            "title": title,
            "description": description,
            "tags": clean_tags,
            "first_comment": analysis.first_comment.strip(),
        }
    )


def _cache_file_for(video_path: Path, cache_dir: Path, model: str) -> Path:
    stat = video_path.stat()
    fingerprint = f"{video_path.name}|{stat.st_size}|{int(stat.st_mtime)}|{model}"
    digest = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()[:12]
    return cache_dir / f"{video_path.stem}.{digest}.json"


def load_cached_analysis(
    video_path: Path,
    *,
    cache_dir: Path,
    model: str | None = None,
) -> ShortAnalysis | None:
    """Devuelve la ficha SEO en caché para un video si existe."""
    resolved_model = model or os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    cache_path = _cache_file_for(video_path, cache_dir, resolved_model)
    if not cache_path.exists():
        return None
    cached_data = json.loads(cache_path.read_text(encoding="utf-8"))
    return _normalize_analysis(ShortAnalysis.model_validate(cached_data))


def save_cached_analysis(
    video_path: Path,
    analysis: ShortAnalysis,
    *,
    cache_dir: Path,
    model: str | None = None,
) -> ShortAnalysis:
    """Guarda (normalizada) una ficha SEO editada manualmente en el caché local."""
    resolved_model = model or os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    cache_dir.mkdir(parents=True, exist_ok=True)
    normalized = _normalize_analysis(analysis)
    cache_path = _cache_file_for(video_path, cache_dir, resolved_model)
    cache_path.write_text(normalized.model_dump_json(indent=2), encoding="utf-8")
    return normalized


def _wait_until_active(client: genai.Client, file_name: str, timeout: int = POLL_TIMEOUT_SECONDS):
    """Espera hasta que el archivo remoto en Gemini File API pase a estado ACTIVE."""
    deadline = time.monotonic() + timeout
    while True:
        file_info = client.files.get(name=file_name)
        state_str = str(getattr(file_info, "state", "")).upper()
        if state_str.endswith("ACTIVE"):
            return file_info
        if state_str.endswith("FAILED"):
            raise RuntimeError(f"Gemini File API falló al procesar el video: {file_name}")
        if time.monotonic() > deadline:
            raise TimeoutError(
                f"Tiempo de espera agotado ({timeout}s) esperando estado ACTIVE para {file_name}."
            )
        time.sleep(POLL_INTERVAL_SECONDS)


def analyze_video(
    video_path: Path,
    *,
    cache_dir: Path,
    api_key: str | None = None,
    model: str | None = None,
    use_cache: bool = True,
) -> tuple[ShortAnalysis, bool]:
    """Analiza un video con Gemini y devuelve `(ShortAnalysis, from_cache)`.

    Reutiliza el caché local cuando existe para evitar repetir llamadas y costo
    en ejecuciones por tandas.
    """
    resolved_model = model or os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = _cache_file_for(video_path, cache_dir, resolved_model)

    if use_cache and cache_path.exists():
        cached_data = json.loads(cache_path.read_text(encoding="utf-8"))
        return _normalize_analysis(ShortAnalysis.model_validate(cached_data)), True

    resolved_key = api_key or os.getenv("GEMINI_API_KEY")
    if not resolved_key:
        raise ValueError("Falta GEMINI_API_KEY en el entorno o archivo .env.")

    client = genai.Client(api_key=resolved_key)
    uploaded_file = None

    try:
        uploaded_file = client.files.upload(file=str(video_path))
        ready_file = _wait_until_active(client, uploaded_file.name)

        response = client.models.generate_content(
            model=resolved_model,
            contents=[ready_file, build_analysis_prompt()],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_json_schema=ShortAnalysis.model_json_schema(),
            ),
        )

        if not response.text:
            raise RuntimeError("Gemini devolvió una respuesta vacía para el análisis.")

        analysis = _normalize_analysis(ShortAnalysis.model_validate_json(response.text))
        cache_path.write_text(
            analysis.model_dump_json(indent=2),
            encoding="utf-8",
        )
        return analysis, False
    finally:
        if uploaded_file is not None and getattr(uploaded_file, "name", None):
            try:
                client.files.delete(name=uploaded_file.name)
            except Exception:
                # No interrumpir el flujo si el borrado remoto falla (se autoelimina a las 48h).
                pass
