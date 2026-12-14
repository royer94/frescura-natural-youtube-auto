"""Pruebas unitarias para el calendario y ordenamiento de Shorts."""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path

from gemini_analyzer import PolicyCheck, ShortAnalysis
from scheduler import (
    AnalyzedVideo,
    build_schedule,
    find_next_start_date,
    order_videos_for_schedule,
    parse_hour_minute,
)


def _make_item(name: str, content_type: str) -> AnalyzedVideo:
    analysis = ShortAnalysis(
        content_type=content_type,  # type: ignore[arg-type]
        detected_products=[],
        title=f"Título {name}",
        description="Descripción de prueba #Shorts",
        tags=["cosmetica natural", "colombia"],
        first_comment="¿Cuál es tu favorito?",
        policy_check=PolicyCheck(
            has_commercial_audio_risk=False,
            has_medical_claim_risk=False,
            warnings=[],
        ),
    )
    return AnalyzedVideo(path=Path(f"{name}.mp4"), analysis=analysis)


def test_order_prioritizes_seasonal_then_alternates() -> None:
    items = [
        _make_item("prod1", "producto"),
        _make_item("edu1", "educativo"),
        _make_item("nav1", "estacional"),
        _make_item("prod2", "producto"),
        _make_item("edu2", "educativo"),
        _make_item("nav2", "estacional"),
        _make_item("edu3", "educativo"),
    ]
    ordered = order_videos_for_schedule(items)
    names = [v.path.stem for v in ordered]
    assert names == ["nav1", "nav2", "edu1", "prod1", "edu2", "prod2", "edu3"]


def test_build_schedule_bogota_to_utc() -> None:
    items = [
        _make_item("nav1", "estacional"),
        _make_item("edu1", "educativo"),
    ]
    scheduled = build_schedule(
        items,
        start_date=date(2026, 12, 15),
        interval_days=2,
        publish_time=parse_hour_minute("19:00"),
    )
    # 19:00 America/Bogota (UTC-5) == 00:00Z del día siguiente
    assert scheduled[0].publish_at_utc == "2026-12-16T00:00:00Z"
    assert scheduled[1].publish_at_utc == "2026-12-18T00:00:00Z"


def test_find_next_start_date(tmp_path: Path) -> None:
    (tmp_path / "v1.json").write_text(
        json.dumps({"publish_at_utc": "2026-12-16T00:00:00Z"}),  # 2026-12-15 19:00 Bogotá
        encoding="utf-8",
    )
    (tmp_path / "v2.json").write_text(
        json.dumps({"suggested_publish_at_utc": "2026-12-18T00:00:00Z"}),  # 2026-12-17 19:00 Bogotá
        encoding="utf-8",
    )
    next_date = find_next_start_date(tmp_path, interval_days=2)
    assert next_date == date(2026, 12, 19)
    assert parse_hour_minute("09:30") == time(9, 30)
