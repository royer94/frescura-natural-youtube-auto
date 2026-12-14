"""CLI de análisis SEO con Gemini y subida escalonada de YouTube Shorts para Frescura Natural."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from rich.console import Console
from rich.progress import BarColumn, Progress, TaskProgressColumn, TextColumn
from rich.table import Table

from gemini_analyzer import analyze_video
from scheduler import (
    BOGOTA_TZ,
    AnalyzedVideo,
    ScheduledVideo,
    build_schedule,
    find_next_start_date,
    parse_hour_minute,
    parse_start_date,
)
from youtube_uploader import QuotaExceededError, get_youtube_service, upload_short

SUPPORTED_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}

BASE_DIR = Path(__file__).resolve().parent
DIR_PENDING = BASE_DIR / "videos_por_subir"
DIR_UPLOADED = BASE_DIR / "videos_subidos"
DIR_ERRORS = BASE_DIR / "errores"
DIR_CACHE = BASE_DIR / ".cache_analisis"

console = Console()


def _configure_console_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _configure_system_ssl() -> None:
    """Usa el almacén de certificados nativo del SO (evita SSLCertVerificationError en Windows)."""
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:
        pass


def ensure_directories() -> None:
    for folder in (DIR_PENDING, DIR_UPLOADED, DIR_ERRORS, DIR_CACHE):
        folder.mkdir(parents=True, exist_ok=True)


def list_pending_videos() -> list[Path]:
    return sorted(
        [
            p
            for p in DIR_PENDING.iterdir()
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
        ],
        key=lambda p: p.name.lower(),
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Analiza Shorts con Gemini y los sube/programa en YouTube "
            "para Frescura Natural Cosméticos."
        )
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Ejecuta sin pedir confirmación [S/n] antes de subir.",
    )
    parser.add_argument(
        "--programar",
        action="store_true",
        help="Programa la publicación usando publishAt según el calendario calculado.",
    )
    parser.add_argument(
        "--inicio",
        type=str,
        default=None,
        help="Fecha de inicio en formato YYYY-MM-DD (zona horaria America/Bogota).",
    )
    parser.add_argument(
        "--continuar",
        action="store_true",
        help="Calcula automáticamente la fecha de inicio desde el último video en videos_subidos/.",
    )
    parser.add_argument(
        "--intervalo-dias",
        type=int,
        default=2,
        help="Días entre cada publicación programada (por defecto: 2).",
    )
    parser.add_argument(
        "--hora",
        type=str,
        default="19:00",
        help="Hora de publicación en America/Bogota formato 24h HH:MM (por defecto: 19:00).",
    )
    parser.add_argument(
        "--max-subidas",
        type=int,
        default=5,
        help="Máximo de videos a subir por ejecución para respetar la cuota diaria (por defecto: 5).",
    )
    parser.add_argument(
        "--sin-cache",
        action="store_true",
        help="Ignora el caché local de Gemini y vuelve a analizar los videos.",
    )
    parser.add_argument(
        "--solo-analizar",
        action="store_true",
        help="Solo analiza con Gemini y muestra el calendario sin subir nada a YouTube.",
    )
    return parser.parse_args()


def resolve_start_date(args: argparse.Namespace) -> date:
    if args.inicio:
        return parse_start_date(args.inicio)
    if args.continuar:
        next_date = find_next_start_date(DIR_UPLOADED, args.intervalo_dias)
        if next_date is not None:
            return next_date
    return datetime.now(BOGOTA_TZ).date() + timedelta(days=1)


def print_schedule_table(
    scheduled: list[ScheduledVideo],
    *,
    max_uploads: int,
    schedule_enabled: bool,
) -> None:
    table = Table(title="Calendario SEO - Frescura Natural Cosméticos", show_lines=True)
    table.add_column("#", justify="right", style="cyan", no_wrap=True)
    table.add_column("Tanda", justify="center", no_wrap=True)
    table.add_column("Archivo", style="white")
    table.add_column("Tipo", style="magenta", no_wrap=True)
    table.add_column("Título SEO (<=60)", style="green")
    table.add_column("Fecha Bogotá" if schedule_enabled else "Fecha sugerida", no_wrap=True)
    table.add_column("Alertas", style="yellow")

    for idx, item in enumerate(scheduled, start=1):
        in_batch = idx <= max_uploads
        batch_label = "[bold green]HOY[/bold green]" if in_batch else "[dim]Después[/dim]"
        alerts: list[str] = []
        if item.analysis.policy_check.has_commercial_audio_risk:
            alerts.append("Audio/Copyright")
        if item.analysis.policy_check.has_medical_claim_risk:
            alerts.append("Afirm. médica")
        alerts_text = ", ".join(alerts) if alerts else "OK"

        local_str = item.local_datetime.strftime("%Y-%m-%d %H:%M")
        cache_tag = " [dim](caché)[/dim]" if item.from_cache else ""
        table.add_row(
            str(idx),
            batch_label,
            f"{item.path.name}{cache_tag}",
            item.analysis.content_type,
            item.analysis.title,
            local_str,
            alerts_text,
        )

    console.print(table)


def move_to_errors(video_path: Path, error_message: str) -> None:
    dest = DIR_ERRORS / video_path.name
    shutil.move(str(video_path), str(dest))
    err_log = DIR_ERRORS / f"{video_path.stem}.error.txt"
    err_log.write_text(
        f"Fecha: {datetime.now(BOGOTA_TZ).isoformat()}\n"
        f"Archivo: {video_path.name}\n"
        f"Error: {error_message}\n",
        encoding="utf-8",
    )


def main() -> int:
    _configure_console_utf8()
    _configure_system_ssl()
    load_dotenv()
    ensure_directories()
    args = parse_args()

    pending_files = list_pending_videos()
    if not pending_files:
        console.print(
            f"[yellow]No hay videos pendientes en[/yellow] [bold]{DIR_PENDING}[/bold].\n"
            "Coloca archivos .mp4/.mov verticales en esa carpeta y vuelve a ejecutar."
        )
        return 0

    publish_time = parse_hour_minute(args.hora)
    start_date = resolve_start_date(args)
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    console.print(
        f"[bold cyan]Encontrados {len(pending_files)} video(s) pendientes.[/bold cyan] "
        f"Modelo Gemini: [bold]{model_name}[/bold]"
    )

    analyzed: list[AnalyzedVideo] = []
    for idx, video_path in enumerate(pending_files, start=1):
        console.print(f"[{idx}/{len(pending_files)}] Analizando [bold]{video_path.name}[/bold]...")
        try:
            analysis, from_cache = analyze_video(
                video_path,
                cache_dir=DIR_CACHE,
                model=model_name,
                use_cache=not args.sin_cache,
            )
            analyzed.append(
                AnalyzedVideo(path=video_path, analysis=analysis, from_cache=from_cache)
            )
            source_label = "caché" if from_cache else "Gemini"
            console.print(
                f"   [green][OK][/green] ({source_label}) [{analysis.content_type}] {analysis.title}"
            )
            if analysis.policy_check.warnings:
                for warning in analysis.policy_check.warnings:
                    console.print(f"   [yellow][!] {warning}[/yellow]")
        except Exception as err:
            console.print(f"   [red][ERROR] Error analizando {video_path.name}: {err}[/red]")
            move_to_errors(video_path, f"Error en análisis Gemini: {err}")

    if not analyzed:
        console.print("[red]No quedó ningún video válido para subir.[/red]")
        return 1

    scheduled = build_schedule(
        analyzed,
        start_date=start_date,
        interval_days=args.intervalo_dias,
        publish_time=publish_time,
    )

    print_schedule_table(
        scheduled,
        max_uploads=args.max_subidas,
        schedule_enabled=args.programar,
    )

    if args.solo_analizar:
        console.print("[cyan]Modo --solo-analizar activo. No se subió ningún video.[/cyan]")
        return 0

    batch = scheduled[: args.max_subidas]
    remaining = len(scheduled) - len(batch)
    console.print(
        f"\nSe subirán [bold green]{len(batch)}[/bold green] video(s) en esta tanda "
        f"(límite --max-subidas={args.max_subidas}; quedarán {remaining} en espera)."
    )

    if not args.auto:
        answer = console.input("¿Deseas continuar con la subida a YouTube? [S/n]: ").strip().lower()
        if answer not in ("", "s", "si", "sí", "y", "yes"):
            console.print("[yellow]Operación cancelada por el usuario.[/yellow]")
            return 0

    youtube = get_youtube_service(
        client_secret_path=BASE_DIR / "client_secret.json",
        token_path=BASE_DIR / "token.json",
    )

    uploaded_count = 0
    for idx, item in enumerate(batch, start=1):
        console.print(
            f"\n[bold][{idx}/{len(batch)}] Subiendo {item.path.name}[/bold] "
            f"-> {item.analysis.title}"
        )
        try:
            with Progress(
                TextColumn("{task.description}"),
                BarColumn(),
                TaskProgressColumn(),
                console=console,
            ) as progress:
                task_id = progress.add_task("Subiendo a YouTube...", total=100)

                def _on_progress(pct: int) -> None:
                    progress.update(task_id, completed=pct)

                result = upload_short(
                    youtube,
                    item.path,
                    item.analysis,
                    schedule=args.programar,
                    publish_at_utc=item.publish_at_utc,
                    on_progress=_on_progress,
                )

            dest_video = DIR_UPLOADED / item.path.name
            shutil.move(str(item.path), str(dest_video))

            record = {
                "filename": item.path.name,
                "uploaded_at_bogota": datetime.now(BOGOTA_TZ).isoformat(),
                "video_id": result.video_id,
                "studio_url": result.studio_url,
                "watch_url": result.watch_url,
                "privacy_status": result.privacy_status,
                "publish_at_utc": result.publish_at_utc,
                "suggested_publish_at_utc": result.suggested_publish_at_utc,
                "suggested_publish_at_bogota": item.local_datetime.isoformat(),
                "schedule_fallback_used": result.schedule_fallback_used,
                "comment_posted": result.comment_posted,
                "comment_error": result.comment_error,
                "analysis": item.analysis.model_dump(),
            }
            record_path = DIR_UPLOADED / f"{item.path.stem}.json"
            record_path.write_text(
                json.dumps(record, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            uploaded_count += 1
            console.print(f"   [green][OK] Subido[/green] | Studio: {result.studio_url}")
            if result.schedule_fallback_used:
                console.print(
                    "   [yellow][!] YouTube rechazó publishAt (cuenta/proyecto sin auditoría). "
                    f"Se subió como privado. Fecha sugerida: {item.local_datetime.strftime('%Y-%m-%d %H:%M')} Bogotá[/yellow]"
                )
            elif result.publish_at_utc:
                console.print(
                    f"   [OK] Programado para: {item.local_datetime.strftime('%Y-%m-%d %H:%M')} Bogotá "
                    f"({result.publish_at_utc})"
                )

            if result.comment_posted:
                console.print("   [OK] Primer comentario publicado.")
            elif result.comment_error:
                console.print(
                    f"   [yellow][!] No se pudo publicar el primer comentario: {result.comment_error}[/yellow]"
                )

        except QuotaExceededError as err:
            console.print(f"\n[bold red][ERROR] {err}[/bold red]")
            console.print(
                "[yellow]Deteniendo limpiamente. Los videos restantes siguen intactos en "
                "videos_por_subir/ para correr el script mañana.[/yellow]"
            )
            break
        except Exception as err:
            console.print(f"   [red][ERROR] Error subiendo {item.path.name}: {err}[/red]")
            move_to_errors(item.path, f"Error subiendo a YouTube: {err}")

    console.print(
        f"\n[bold green]Resumen final:[/bold green] {uploaded_count} video(s) subido(s) "
        f"a YouTube. Pendientes en carpeta: {len(list_pending_videos())}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
