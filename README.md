# Frescura Natural Cosméticos — Automatizador SEO + YouTube Shorts

Aplicación CLI en Python (Windows y macOS) para analizar videos verticales con **Gemini** (SDK oficial `google-genai`) y subirlos/programarlos de forma escalonada en **YouTube Shorts** para **Frescura Natural Cosméticos** (`https://www.frescuranaturalcosmeticos.com/`).

## Características

- **Análisis multimodal con Gemini (`gemini_analyzer.py`):** sube el video temporalmente vía File API, espera estado `ACTIVE`, obtiene JSON estricto con esquema Pydantic (`content_type`, productos reales detectados, título ≤ 60 caracteres, descripción SEO para Colombia, 8–12 tags, primer comentario y `policy_check` de copyright/afirmaciones médicas) y borra siempre el archivo remoto en `finally`.
- **Caché local (`.cache_analisis/`):** si subes en tandas de 5 videos diarios, no vuelve a analizar los videos pendientes ni a consumir tokens extra.
- **Calendario inteligente (`scheduler.py`):** prioriza videos `"estacional"` (Navidad/temporada) y alterna luego `"educativo"` y `"producto"` en zona horaria `America/Bogota` (UTC-5), convertida a ISO 8601 UTC (`YYYY-MM-DDTHH:MM:SSZ`). Incluye `--continuar` para retomar automáticamente desde la última fecha usada.
- **Subida segura a YouTube (`youtube_uploader.py`):** OAuth 2.0 (`token.json`), subida resumible con barra de progreso, límite diario `--max-subidas 5`, detención limpia ante `quotaExceeded`, publicación del primer comentario (no fatal si falla) y fallback automático a `private` si Google Cloud restringe `publishAt`.

---

## 0. Modo App de Escritorio y PWA (sin usar PowerShell)

No necesitas usar la terminal en tu día a día:
1. Haz doble clic en **`Iniciar_Frescura_Natural.vbs`** (o **`Iniciar_Frescura_Natural.bat`**).
2. Se abrirá automáticamente la interfaz **Frescura Natural — Shorts Studio** en una ventana de escritorio limpia (`http://localhost:8765`), donde podrás:
   - Arrastrar y soltar tus videos (o subirlos directo desde tu celular usando la URL de Wi-Fi local que muestra el panel).
   - Analizar con Gemini, **editar manualmente** títulos, descripciones, tags y comentarios antes de subir.
   - Subir y programar tu tanda a YouTube con barra de progreso en vivo.
   - Ver el historial de subidos con botón **Abrir Studio** y **Copiar comentario**.
3. **Instalar como PWA:** en Chrome o Edge haz clic en el botón **Instalar App** (en el encabezado o en la barra de direcciones) para anclarla en tu escritorio/menú Inicio como una app nativa.

---

## 1. Instalación local (Windows / macOS)

```bash
python -m venv .venv
```

- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  ```
- **macOS / Linux:**
  ```bash
  source .venv/bin/activate
  pip install -r requirements.txt
  ```

Copia `.env.example` a `.env` y completa tus datos:
```bash
cp .env.example .env
```

---

## 2. Obtener `GEMINI_API_KEY` (costo \$0 en capa gratuita)

1. Ingresa a [Google AI Studio](https://aistudio.google.com/apikey) con tu cuenta de Google.
2. Haz clic en **Create API key** y copia la clave generada.
3. Pégala en tu archivo `.env`:
   ```env
   GEMINI_API_KEY=AIza...
   GEMINI_MODEL=gemini-3.5-flash-lite
   DEFAULT_PRIVACY=private
   ```

---

## 3. Activar YouTube Data API v3 y descargar `client_secret.json`

1. Entra a [Google Cloud Console](https://console.cloud.google.com/) y crea un proyecto nuevo (ej. `frescura-natural-shorts`).
2. Ve a **APIs y servicios → Biblioteca**, busca **YouTube Data API v3** y haz clic en **Habilitar**.
3. Ve a **APIs y servicios → Pantalla de consentimiento de OAuth**:
   - Tipo de usuario: **Externo**.
   - Completa nombre de la app y correo de soporte.
   - En **Usuarios de prueba (Test users)**, agrega el correo Gmail dueño del canal de YouTube de Frescura Natural.
4. Ve a **APIs y servicios → Credenciales → Crear credenciales → ID de cliente de OAuth**:
   - Tipo de aplicación: **App de escritorio (Desktop app)**.
   - Descarga el archivo JSON, renómbralo a **`client_secret.json`** y colócalo en la raíz del proyecto (junto a `main.py`).

> **Nota importante sobre `publishAt` y proyectos sin auditoría:**
> Google restringe a `private` las subidas vía API de proyectos de Google Cloud que aún no han pasado la *YouTube API Compliance Audit*. Si usas `--programar` sin auditoría aprobada, el script detecta el rechazo (o sube el borrador privado) y guarda siempre la **fecha sugerida** y el enlace directo a YouTube Studio en `videos_subidos/<video>.json` para que puedas confirmar la programación en 1 clic.

---

## 4. Primera autorización y modo de uso

1. Coloca tus videos verticales (`.mp4`, `.mov`, idealmente `1080x1920` sin marca de agua de TikTok) dentro de `videos_por_subir/`.
2. Prueba primero solo el análisis SEO sin subir nada:
   ```bash
   python main.py --solo-analizar --inicio 2026-12-15 --intervalo-dias 2 --hora 19:00
   ```
3. Ejecuta la primera tanda (se abrirá el navegador una sola vez para autorizar OAuth y guardar `token.json`):
   ```bash
   python main.py --programar --inicio 2026-12-15 --intervalo-dias 2 --hora 19:00
   ```
   El script analizará los pendientes, mostrará la tabla resumen y pedirá confirmación `[S/n]`. Usa `--auto` para omitir la confirmación.

### Cómo correr tandas de 5 videos diarios hasta vaciar 20+ videos

Cada subida consume ~1.600 unidades de las 10.000 gratuitas diarias, por eso el límite por defecto es `--max-subidas 5`:

- **Día 1:**
  ```bash
  python main.py --programar --inicio 2026-12-15 --intervalo-dias 2 --hora 19:00 --max-subidas 5
  ```
- **Día 2 en adelante (continúa automáticamente desde la última fecha programada y reutiliza el caché de Gemini):**
  ```bash
  python main.py --programar --continuar --intervalo-dias 2 --hora 19:00 --max-subidas 5
  ```

Cada video subido se mueve a `videos_subidos/` junto a su archivo `.json` con `video_id`, URL de YouTube Studio, fecha programada y ficha SEO completa. Si algún video falla, se mueve a `errores/` con su `.error.txt`.

---

## 5. Actualizaciones con GitHub

El archivo `.gitignore` protege automáticamente tus credenciales (`.env`, `client_secret.json`, `token.json`) y las carpetas de videos para que nunca se suban al repositorio. Cada `push` ejecuta las pruebas automáticas definidas en `.github/workflows/ci.yml`.
