"""Planificador de publicaciones escalonadas en zona horaria America/Bogota."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from typing import Sequence
from zoneinfo import ZoneInfo

from gemini_analyzer import ShortAnalysis

BOGOTA_TZ = ZoneInfo("America/Bogota")


@dataclass(frozen=True)
class AnalyzedVideo:
    path: Path
    analysis: ShortAnalysis
    from_cache: bool = False


@dataclass(frozen=True)
class ScheduledVideo:
    path: Path
    analysis: ShortAnalysis
    from_cache: bool
    local_datetime: datetime
    publish_at_utc: str  # ISO 8601 UTC: YYYY-MM-DDTHH:MM:SSZ


def order_videos_for_schedule(items: Sequence[AnalyzedVideo]) -> list[AnalyzedVideo]:
    """Ordena los videos priorizando estacionales y alternando educativo vs. producto."""
    estacionales = [v for v in items if v.analysis.content_type == "estacional"]
    educativos = [v for v in items if v.analysis.content_type == "educativo"]
    productos = [v for v in items if v.analysis.content_type == "producto"]

    alternados: list[AnalyzedVideo] = []
    idx_edu = 0
    idx_prod = 0
    turn_edu = True

    while idx_edu < len(educativos) or idx_prod < len(productos):
        if turn_edu and idx_edu < len(educativos):
            alternados.append(educativos[idx_edu])
            idx_edu += 1
        elif not turn_edu and idx_prod < len(productos):
            alternados.append(productos[idx_prod])
            idx_prod += 1
        elif idx_edu < len(educativos):
            alternados.append(educativos[idx_edu])
            idx_edu += 1
        elif idx_prod < len(productos):
            alternados.append(productos[idx_prod])
            idx_prod += 1
        turn_edu = not turn_edu

    return estacionales + alternados


def parse_start_date(date_str: str) -> date:
    """Parsea una fecha YYYY-MM-DD."""
    return date.fromisoformat(date_str.strip())


def parse_hour_minute(time_str: str) -> dt_time:
    """Parsea una hora HH:MM en formato 24h."""
    parts = time_str.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Formato de hora inválido '{time_str}'. Usa HH:MM (ej. 19:00).")
    hour, minute = int(parts[0]), int(parts[1])
    return dt_time(hour=hour, minute=minute)


def find_next_start_date(uploaded_dir: Path, interval_days: int) -> date | None:
    """Busca la última fecha programada en `videos_subidos/*.json` y suma `interval_days`."""
    if not uploaded_dir.exists():
        return None

    latest_local_date: date | None = None
    for json_file in uploaded_dir.glob("*.json"):
        try:
            payload = json.loads(json_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        raw_iso = payload.get("publish_at_utc") or payload.get("suggested_publish_at_utc")
        if not raw_iso:
            continue
        try:
            dt_utc = datetime.fromisoformat(raw_iso.replace("Z", "+00:00"))
            local_d = dt_utc.astimezone(BOGOTA_TZ).date()
            if latest_local_date is None or local_d > latest_local_date:
                latest_local_date = local_d
        except Exception:
            continue

    if latest_local_date is None:
        return None
    return latest_local_date + timedelta(days=interval_days)


def build_schedule(
    items: Sequence[AnalyzedVideo],
    *,
    start_date: date,
    interval_days: int,
    publish_time: dt_time,
) -> list[ScheduledVideo]:
    """Construye el calendario ordenado y convierte cada slot a ISO 8601 UTC."""
    if interval_days < 1:
        raise ValueError("El intervalo en días debe ser mayor o igual a 1.")

    ordered = order_videos_for_schedule(items)
    scheduled: list[ScheduledVideo] = []

    for index, item in enumerate(ordered):
        slot_date = start_date + timedelta(days=index * interval_days)
        local_dt = datetime.combine(slot_date, publish_time, tzinfo=BOGOTA_TZ)
        utc_dt = local_dt.astimezone(timezone.utc)
        publish_at_utc = utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        scheduled.append(
            ScheduledVideo(
                path=item.path,
                analysis=item.analysis,
                from_cache=item.from_cache,
                local_datetime=local_dt,
                publish_at_utc=publish_at_utc,
            )
        )

    return scheduled
