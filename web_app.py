"""Servidor web local (Interfaz de Escritorio + PWA) para Frescura Natural Shorts."""

from __future__ import annotations

import json
import os
import shutil
import socket
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from gemini_analyzer import (
    DEFAULT_GEMINI_MODEL,
    ShortAnalysis,
    analyze_video,
    load_cached_analysis,
    save_cached_analysis,
)
from scheduler import (
    BOGOTA_TZ,
    AnalyzedVideo,
    build_schedule,
    find_next_start_date,
    parse_hour_minute,
    parse_start_date,
)
from youtube_uploader import QuotaExceededError, _post_first_comment, get_youtube_service, upload_short

# Configurar SSL nativo del SO (Windows/Mac) antes de llamar APIs de Google.
try:
    import truststore

    truststore.inject_into_ssl()
except Exception:
    pass

load_dotenv()

SUPPORTED_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}

BASE_DIR = Path(__file__).resolve().parent
DIR_PENDING = BASE_DIR / "videos_por_subir"
DIR_UPLOADED = BASE_DIR / "videos_subidos"
DIR_ERRORS = BASE_DIR / "errores"
DIR_CACHE = BASE_DIR / ".cache_analisis"
DIR_STATIC = BASE_DIR / "static"

for _d in (DIR_PENDING, DIR_UPLOADED, DIR_ERRORS, DIR_CACHE, DIR_STATIC):
    _d.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Frescura Natural Shorts Studio")
app.mount("/static", StaticFiles(directory=str(DIR_STATIC)), name="static")

_jobs_lock = threading.Lock()
_jobs: dict[str, dict[str, Any]] = {}


class AnalyzeRequest(BaseModel):
    force: bool = False
    start_date: str | None = None
    continue_schedule: bool = True
    interval_days: int = Field(default=2, ge=1, le=30)
    time_str: str = "19:00"


class PublishRequest(BaseModel):
    schedule: bool = True
    start_date: str | None = None
    continue_schedule: bool = True
    interval_days: int = Field(default=2, ge=1, le=30)
    time_str: str = "19:00"
    max_uploads: int = Field(default=5, ge=1, le=20)


def _get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def _list_pending() -> list[Path]:
    return sorted(
        [
            p
            for p in DIR_PENDING.iterdir()
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
        ],
        key=lambda p: p.name.lower(),
    )


def _resolve_start_date(start_date_str: str | None, continue_schedule: bool, interval_days: int):
    if start_date_str:
        return parse_start_date(start_date_str)
    if continue_schedule:
        nxt = find_next_start_date(DIR_UPLOADED, interval_days)
        if nxt is not None:
            return nxt
    return datetime.now(BOGOTA_TZ).date() + timedelta(days=1)


def _sanitize_filename(filename: str) -> str:
    name = Path(filename).name.strip()
    if not name or name in {".", ".."}:
        raise HTTPException(status_code=400, detail="Nombre de archivo inválido.")
    if Path(name).suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Extensión no soportada. Usa: {', '.join(sorted(SUPPORTED_EXTENSIONS))}",
        )
    return name


def _create_job(kind: str, total: int) -> str:
    job_id = uuid.uuid4().hex[:10]
    with _jobs_lock:
        _jobs[job_id] = {
            "id": job_id,
            "kind": kind,
            "status": "running",
            "total": total,
            "completed": 0,
            "current_file": None,
            "current_progress": 0,
            "logs": [],
            "results": [],
            "error": None,
        }
    return job_id


def _update_job(job_id: str, **fields: Any) -> None:
    with _jobs_lock:
        if job_id in _jobs:
            _jobs[job_id].update(fields)


def _append_job_log(job_id: str, message: str, level: str = "info") -> None:
    with _jobs_lock:
        if job_id in _jobs:
            _jobs[job_id]["logs"].append(
                {
                    "time": datetime.now(BOGOTA_TZ).strftime("%H:%M:%S"),
                    "level": level,
                    "message": message,
                }
            )


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(DIR_STATIC / "index.html")


@app.get("/manifest.webmanifest")
def serve_manifest() -> FileResponse:
    return FileResponse(
        DIR_STATIC / "manifest.webmanifest",
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
def serve_sw() -> FileResponse:
    return FileResponse(DIR_STATIC / "sw.js", media_type="application/javascript")


@app.get("/api/status")
def get_status() -> dict[str, Any]:
    pending = _list_pending()
    uploaded = list(DIR_UPLOADED.glob("*.json"))
    errors = [p for p in DIR_ERRORS.iterdir() if p.is_file() and p.name != ".gitkeep"]
    next_date = find_next_start_date(DIR_UPLOADED, interval_days=2)
    suggested_start = (
        next_date.isoformat()
        if next_date is not None
        else (datetime.now(BOGOTA_TZ).date() + timedelta(days=1)).isoformat()
    )

    return {
        "brand": "Frescura Natural Cosméticos",
        "pending_count": len(pending),
        "uploaded_count": len(uploaded),
        "errors_count": len(errors),
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY")),
        "gemini_model": os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
        "youtube_secret_exists": (BASE_DIR / "client_secret.json").exists(),
        "youtube_authorized": (BASE_DIR / "token.json").exists(),
        "suggested_start_date": suggested_start,
        "lan_url": f"http://{_get_lan_ip()}:8765",
    }


@app.get("/api/videos/pending")
def get_pending_videos(
    start_date: str | None = None,
    continue_schedule: bool = True,
    interval_days: int = 2,
    time_str: str = "19:00",
) -> dict[str, Any]:
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    pending_paths = _list_pending()
    analyzed_items: list[AnalyzedVideo] = []
    unanalyzed: list[dict[str, Any]] = []

    for p in pending_paths:
        cached = load_cached_analysis(p, cache_dir=DIR_CACHE, model=model)
        if cached is not None:
            analyzed_items.append(AnalyzedVideo(path=p, analysis=cached, from_cache=True))
        else:
            unanalyzed.append(
                {
                    "filename": p.name,
                    "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
                    "analyzed": False,
                    "analysis": None,
                    "scheduled_bogota": None,
                    "publish_at_utc": None,
                }
            )

    scheduled_list: list[dict[str, Any]] = []
    if analyzed_items:
        resolved_date = _resolve_start_date(start_date, continue_schedule, interval_days)
        pub_time = parse_hour_minute(time_str)
        scheduled = build_schedule(
            analyzed_items,
            start_date=resolved_date,
            interval_days=interval_days,
            publish_time=pub_time,
        )
        for item in scheduled:
            scheduled_list.append(
                {
                    "filename": item.path.name,
                    "size_mb": round(item.path.stat().st_size / (1024 * 1024), 2),
                    "analyzed": True,
                    "analysis": item.analysis.model_dump(),
                    "scheduled_bogota": item.local_datetime.strftime("%Y-%m-%d %H:%M"),
                    "publish_at_utc": item.publish_at_utc,
                }
            )

    return {"items": scheduled_list + unanalyzed}


@app.post("/api/videos/upload-files")
async def upload_local_files(files: list[UploadFile] = File(...)) -> dict[str, Any]:
    saved: list[str] = []
    for f in files:
        safe_name = _sanitize_filename(f.filename or "")
        dest = DIR_PENDING / safe_name
        with dest.open("wb") as out:
            while True:
                chunk = await f.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        saved.append(safe_name)
    return {"saved": saved, "count": len(saved)}


@app.delete("/api/videos/pending/{filename}")
def delete_pending_video(filename: str) -> dict[str, Any]:
    safe_name = _sanitize_filename(filename)
    target = DIR_PENDING / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail="Video no encontrado.")
    target.unlink()
    return {"deleted": safe_name}


@app.put("/api/analysis/{filename}")
def update_cached_analysis(filename: str, payload: ShortAnalysis) -> dict[str, Any]:
    safe_name = _sanitize_filename(filename)
    target = DIR_PENDING / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail="Video no encontrado en videos_por_subir/.")
    saved = save_cached_analysis(target, payload, cache_dir=DIR_CACHE)
    return {"filename": safe_name, "analysis": saved.model_dump()}


@app.post("/api/analyze")
def start_analyze_job(req: AnalyzeRequest) -> dict[str, Any]:
    pending = _list_pending()
    if not pending:
        raise HTTPException(status_code=400, detail="No hay videos en videos_por_subir/.")

    job_id = _create_job("analyze", len(pending))
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)

    def _worker() -> None:
        try:
            for idx, video_path in enumerate(pending, start=1):
                _update_job(
                    job_id,
                    current_file=video_path.name,
                    current_progress=int(((idx - 1) / len(pending)) * 100),
                )
                _append_job_log(job_id, f"Analizando {video_path.name} con {model}...")
                try:
                    analysis, from_cache = analyze_video(
                        video_path,
                        cache_dir=DIR_CACHE,
                        model=model,
                        use_cache=not req.force,
                    )
                    tag = "caché" if from_cache else "Gemini"
                    _append_job_log(
                        job_id,
                        f"[OK] ({tag}) {video_path.name} -> [{analysis.content_type}] {analysis.title}",
                        level="success",
                    )
                    if analysis.policy_check.warnings:
                        for w in analysis.policy_check.warnings:
                            _append_job_log(job_id, f"[!] {video_path.name}: {w}", level="warning")
                except Exception as err:
                    _append_job_log(
                        job_id, f"[ERROR] {video_path.name}: {err}", level="error"
                    )
                _update_job(
                    job_id,
                    completed=idx,
                    current_progress=int((idx / len(pending)) * 100),
                )
            _update_job(job_id, status="done", current_file=None, current_progress=100)
        except Exception as err:
            _update_job(job_id, status="error", error=str(err))

    threading.Thread(target=_worker, daemon=True).start()
    return {"job_id": job_id}


@app.post("/api/publish")
def start_publish_job(req: PublishRequest) -> dict[str, Any]:
    pending = _list_pending()
    if not pending:
        raise HTTPException(status_code=400, detail="No hay videos en videos_por_subir/.")

    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    analyzed_items: list[AnalyzedVideo] = []
    missing_analysis: list[str] = []

    for p in pending:
        cached = load_cached_analysis(p, cache_dir=DIR_CACHE, model=model)
        if cached is None:
            missing_analysis.append(p.name)
        else:
            analyzed_items.append(AnalyzedVideo(path=p, analysis=cached, from_cache=True))

    if missing_analysis:
        raise HTTPException(
            status_code=400,
            detail=(
                "Primero analiza con Gemini los videos pendientes: "
                + ", ".join(missing_analysis)
            ),
        )

    resolved_date = _resolve_start_date(req.start_date, req.continue_schedule, req.interval_days)
    pub_time = parse_hour_minute(req.time_str)
    scheduled = build_schedule(
        analyzed_items,
        start_date=resolved_date,
        interval_days=req.interval_days,
        publish_time=pub_time,
    )
    batch = scheduled[: req.max_uploads]
    job_id = _create_job("publish", len(batch))

    def _worker() -> None:
        try:
            _append_job_log(job_id, "Conectando con YouTube Data API v3...")
            youtube = get_youtube_service(
                client_secret_path=BASE_DIR / "client_secret.json",
                token_path=BASE_DIR / "token.json",
            )
            results: list[dict[str, Any]] = []

            for idx, item in enumerate(batch, start=1):
                _update_job(job_id, current_file=item.path.name, current_progress=0)
                _append_job_log(
                    job_id,
                    f"Subiendo [{idx}/{len(batch)}] {item.path.name} -> {item.analysis.title}",
                )

                def _on_progress(pct: int) -> None:
                    _update_job(job_id, current_progress=pct)

                try:
                    res = upload_short(
                        youtube,
                        item.path,
                        item.analysis,
                        schedule=req.schedule,
                        publish_at_utc=item.publish_at_utc,
                        on_progress=_on_progress,
                    )
                    shutil.move(str(item.path), str(DIR_UPLOADED / item.path.name))
                    record = {
                        "filename": item.path.name,
                        "uploaded_at_bogota": datetime.now(BOGOTA_TZ).isoformat(),
                        "video_id": res.video_id,
                        "studio_url": res.studio_url,
                        "watch_url": res.watch_url,
                        "privacy_status": res.privacy_status,
                        "publish_at_utc": res.publish_at_utc,
                        "suggested_publish_at_utc": res.suggested_publish_at_utc,
                        "suggested_publish_at_bogota": item.local_datetime.isoformat(),
                        "schedule_fallback_used": res.schedule_fallback_used,
                        "comment_posted": res.comment_posted,
                        "comment_error": res.comment_error,
                        "analysis": item.analysis.model_dump(),
                    }
                    (DIR_UPLOADED / f"{item.path.stem}.json").write_text(
                        json.dumps(record, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    results.append(record)
                    _append_job_log(
                        job_id,
                        f"[OK] {item.path.name} subido -> {res.studio_url}",
                        level="success",
                    )
                except QuotaExceededError as err:
                    _append_job_log(job_id, f"[ERROR] {err}", level="error")
                    break
                except Exception as err:
                    _append_job_log(
                        job_id, f"[ERROR] {item.path.name}: {err}", level="error"
                    )
                    shutil.move(str(item.path), str(DIR_ERRORS / item.path.name))
                    (DIR_ERRORS / f"{item.path.stem}.error.txt").write_text(
                        f"Error: {err}\n", encoding="utf-8"
                    )

                _update_job(job_id, completed=idx, results=results)

            _update_job(job_id, status="done", current_file=None, current_progress=100)
        except Exception as err:
            _append_job_log(job_id, f"[ERROR] {err}", level="error")
            _update_job(job_id, status="error", error=str(err))

    threading.Thread(target=_worker, daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def get_job_status(job_id: str) -> dict[str, Any]:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Trabajo no encontrado.")
        return dict(job)


@app.get("/api/videos/uploaded")
def get_uploaded_videos() -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    for jf in sorted(DIR_UPLOADED.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            records.append(json.loads(jf.read_text(encoding="utf-8")))
        except Exception:
            continue
    return {"items": records}


@app.post("/api/videos/comment/{video_id}")
def post_saved_first_comment(video_id: str) -> dict[str, Any]:
    """Publica en YouTube el primer comentario guardado en el .json de videos_subidos/."""
    target_json: Path | None = None
    record: dict[str, Any] | None = None
    for jf in DIR_UPLOADED.glob("*.json"):
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
            if data.get("video_id") == video_id:
                target_json = jf
                record = data
                break
        except Exception:
            continue

    if not record or not target_json:
        raise HTTPException(status_code=404, detail="No se encontró el .json de ese video.")

    comment_text = (record.get("analysis") or {}).get("first_comment", "").strip()
    if not comment_text:
        raise HTTPException(status_code=400, detail="El .json no tiene un primer comentario guardado.")

    youtube = get_youtube_service(
        client_secret_path=BASE_DIR / "client_secret.json",
        token_path=BASE_DIR / "token.json",
    )
    ok, err = _post_first_comment(youtube, video_id, comment_text)
    if not ok:
        raise HTTPException(status_code=400, detail=err or "No se pudo publicar el comentario.")

    record["comment_posted"] = True
    record["comment_error"] = None
    target_json.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"video_id": video_id, "comment_posted": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8765)
