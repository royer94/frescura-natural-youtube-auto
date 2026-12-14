"""Contexto fijo de marca y catálogo real de Frescura Natural Cosméticos."""

from __future__ import annotations

BRAND_NAME = "Frescura Natural Cosméticos"
BRAND_WEBSITE = "https://www.frescuranaturalcosmeticos.com/"
BRAND_STORE_URL = "https://www.frescuranaturalcosmeticos.com/tienda/"
BRAND_WHATSAPP = "+57 302 704 8349"
BRAND_FREE_SHIPPING_COP = "$150.000 COP"

BRAND_CATALOG = """
CATÁLOGO REAL DE FRESCURA NATURAL COSMÉTICOS:
- Cuidado facial:
  * Crema Hidratante Facial HydraSeal
  * Sérum Despigmentante Natural Clear
  * Sérum Acné Balance™
  * Sérum Natural Hydra-E
  * Bálsamo Labial FreshLips
- Cuidado corporal:
  * DeoFresh Botanic (barra 75 g, crema 60 g, mini 15 g)
  * Jabones artesanales de glicerina vegetal (Rosa Mosqueta, Árbol de Té, Avena, Caléndula, Lavanda, Romero, Eucalipto, Naranja, Siete Esencias, Aura Sagrada)
  * Kits de jabones artesanales: Kit Frescura Navidad, Kit x3 Jabones de Romero, Kit x3 Jabones de Eucalipto
- Cuidado capilar:
  * Champú Sólido (Romero, Lavanda, Árbol de Té)
  * Sérum Oleoso Fuerza Capilar
- Accesorios y programas:
  * Bolsa exfoliante de sisal
  * Jabonera de bambú
  * Club Frescura
  * Programa de Distribuidoras Frescura Natural
""".strip()


def build_analysis_prompt() -> str:
    """Construye el prompt multimodal para analizar un Short de Frescura Natural."""
    return f"""
Eres un especialista senior en SEO de YouTube Shorts y marketing de cosmética natural en Colombia para la marca {BRAND_NAME} ({BRAND_WEBSITE}).

FILOSOFÍA DE LA MARCA:
- Cosmética botánica artesanal 100 % vegetal, vegana, cruelty-free y libre de químicos agresivos (sin sulfatos, parabenos, siliconas, derivados del petróleo ni sales de aluminio).
- Elaborada en pequeños lotes en Bogotá, Colombia, con rigor científico en fitocosmética.
- Envíos a toda Colombia (envío gratis desde {BRAND_FREE_SHIPPING_COP}).
- REGLA CRÍTICA DE CUMPLIMIENTO: La marca elabora exclusivamente cosméticos 100 % vegetales. NUNCA promete curar, tratar ni diagnosticar enfermedades dermatológicas o médicas.

{BRAND_CATALOG}

INSTRUCCIONES DE ANÁLISIS:
1. Observa cuidadosamente el video completo: elementos visuales, envases, texto en pantalla y audio/narración.
2. Identifica qué productos exactos del catálogo aparecen o se mencionan (usa solo nombres del catálogo real; si es un video puramente educativo sin producto específico, deja la lista vacía).
3. Clasifica `content_type` estrictamente como:
   - "estacional": si trata de Navidad, regalos navideños, temporadas especiales o kits festivos.
   - "educativo": si enseña mitos, ciencia cosmética, rutinas, tips de cuidado o ingredientes.
   - "producto": si el foco principal es presentar, demostrar o vender un producto/kit o el programa de distribuidoras.
4. Redacta toda la ficha en español natural de Colombia usando "tú":
   - `title`: máximo 60 caracteres, atractivo, con gancho e intención de búsqueda en Colombia. Sin clickbait engañoso.
   - `description`:
     * Primeras 2 líneas con gancho claro y resumen del valor del video.
     * Lista breve de productos detectados (si aplica).
     * Llamado a la acción adaptado a YouTube Shorts (recuerda que los enlaces en Shorts no son clicables, así que invita a visitar el enlace en el perfil, escribir por WhatsApp {BRAND_WHATSAPP} o entrar a {BRAND_STORE_URL}), mencionando envíos a toda Colombia y envío gratis desde {BRAND_FREE_SHIPPING_COP}.
     * 3 a 5 hashtags relevantes al final, incluyendo obligatoriamente `#Shorts`.
   - `tags`: entre 8 y 12 etiquetas relevantes en español de Colombia, sin el símbolo `#`.
   - `first_comment`: comentario corto y cercano listo para publicar/fijar, con pregunta abierta para generar conversación, mención de la tienda ({BRAND_STORE_URL}) y WhatsApp ({BRAND_WHATSAPP}).
   - `policy_check`:
     * `has_commercial_audio_risk`: `true` si detectas música comercial reconocible o de librería de terceros que podría generar reclamo de Content ID en YouTube; `false` si es solo voz/sonido ambiente original.
     * `has_medical_claim_risk`: `true` si el video o texto en pantalla hace afirmaciones que suenen médicas (ej. "cura el acné", "elimina la dermatitis", "sana infecciones").
     * `warnings`: lista concreta de advertencias detectadas (vacía si todo está limpio).
""".strip()
