"""
Servicio de noticias - Agente de Noticias y Pensamiento

Gestiona la obtención, caché, filtrado y búsqueda de noticias
internacionales desde fuentes RSS verificadas.

Fuentes configuradas:
  - BBC World        → https://feeds.bbci.co.uk/news/world/rss.xml
  - Al Jazeera       → https://www.aljazeera.com/xml/rss/all.xml
  - DW (Deutsche Welle) → https://rss.dw.com/rdf/rss-en-top
  - El País Internacional → https://feeds.elpais.com/mrss-s/.../internacional

Limitaciones documentadas:
  - Reuters: No se incluye porque sus feeds RSS públicos no están accesibles.
    Los intentos con reuters.com devuelven XML mal formado o páginas HTML.
    La alternativa sería usar la API de Reuters (con suscripción) o GNews.
  - DW (Deutsche Welle): No incluye campo "published" en sus entradas RSS 1.0.
    Esto significa que sus noticias no tienen fecha de publicación conocida
    y aparecen al final de los resultados. No se inventan fechas.

Las fuentes externas se consideran NO CONFIABLES. Se limpia el HTML
de los resúmenes y NO se inventan fechas, titulares ni contenido.
"""

import hashlib
import re
import time
from datetime import datetime
from typing import Optional

import feedparser
import httpx


# =============================================================================
# Configuración de fuentes RSS verificadas
# =============================================================================

FUENTES_RSS: dict[str, str] = {
    "BBC World": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "Al Jazeera": "https://www.aljazeera.com/xml/rss/all.xml",
    "DW (Deutsche Welle)": "https://rss.dw.com/rdf/rss-en-top",
    "El País Internacional": (
        "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/"
        "section/internacional/portada"
    ),
}

# =============================================================================
# Equivalencias bilingües español ↔ inglés para búsqueda
# =============================================================================
# Mapa de términos equivalentes. Cuando el usuario busca en español,
# también se busca en inglés, y viceversa.
EQUIVALENCIAS_IDIOMAS: dict[str, list[str]] = {
    # Español → Inglés
    "ucrania": ["ukraine"],
    "rusia": ["russia"],
    "oriente medio": ["middle east"],
    "estados unidos": ["united states", "us"],
    "eeuu": ["united states", "us"],
    "taiwán": ["taiwan"],
    "taiwan": ["taiwan"],
    "alemania": ["germany"],
    "guerra": ["war"],
    "economía": ["economy", "economic"],
    "naciones unidas": ["united nations", "un"],
    "onu": ["united nations", "un"],
    "reino unido": ["united kingdom", "uk"],
    "francia": ["france"],
    "china": ["china"],
    "israel": ["israel"],
    "palestina": ["palestine", "gaza"],
    "venezuela": ["venezuela"],
    "cambio climático": ["climate change", "climate"],
    "migración": ["migration", "immigration"],
    "elecciones": ["election", "electoral"],
    "presidente": ["president"],
    "ataque": ["attack", "strike"],
    "sanción": ["sanctions", "sanction"],
    "defensa": ["defense", "defence"],
    # Inglés → Español (para búsquedas en inglés que buscan español)
    "ukraine": ["ucrania", "ukraine"],
    "russia": ["rusia", "russia"],
    "middle east": ["oriente medio", "middle east"],
    "united states": ["estados unidos", "eeuu", "united states"],
    "taiwan": ["taiwán", "taiwan"],
    "germany": ["alemania", "germany"],
    "war": ["guerra", "war"],
    "economy": ["economía", "economy"],
    "united nations": ["naciones unidas", "onu", "united nations"],
    "china": ["china"],
    "israel": ["israel"],
    "venezuela": ["venezuela"],
}


def _expandir_busqueda(termino: str) -> list[str]:
    """
    Expande un término de búsqueda con sus equivalentes en otros idiomas.

    Ejemplo: "Ucrania" → ["ucrania", "ukraine"]
    Ejemplo: "war" → ["war", "guerra"]

    Args:
        termino: Término de búsqueda original.

    Returns:
        list[str]: Lista de términos equivalentes para buscar.
    """
    termino_lower = termino.strip().lower()
    terminos = [termino_lower]

    # Buscar equivalentes
    if termino_lower in EQUIVALENCIAS_IDIOMAS:
        terminos.extend(EQUIVALENCIAS_IDIOMAS[termino_lower])

    # También buscar si es un valor en alguna lista de equivalencias
    for clave, valores in EQUIVALENCIAS_IDIOMAS.items():
        if termino_lower in valores and clave not in terminos:
            terminos.append(clave)

    # Eliminar duplicados preservando orden
    vistos = set()
    resultado = []
    for t in terminos:
        if t not in vistos:
            vistos.add(t)
            resultado.append(t)
    return resultado


# =============================================================================
# Caché simple en memoria (300 segundos = 5 minutos)
# =============================================================================

_cache_noticias: list[dict] = []
_cache_timestamp: float = 0.0
TIEMPO_CACHE = 300  # segundos


# =============================================================================
# Utilidades de limpieza
# =============================================================================

_LIMPIEZA_HTML = re.compile(r"<[^>]+>")


def _limpiar_html(texto: Optional[str]) -> str:
    """
    Elimina etiquetas HTML y normaliza espacios en blanco.

    Las fuentes RSS frecuentemente incluyen HTML en los resúmenes.
    Como las fuentes externas NO son confiables, eliminamos todo
    markup antes de procesar.

    Args:
        texto: Texto con posible HTML incrustado.

    Returns:
        str: Texto limpio, o cadena vacía si era None.
    """
    if not texto:
        return ""
    texto_limpio = _LIMPIEZA_HTML.sub("", texto)
    texto_limpio = re.sub(r"\s+", " ", texto_limpio).strip()
    texto_limpio = (
        texto_limpio
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
    )
    return texto_limpio


def _generar_id(titulo: str, fuente: str) -> str:
    """
    Genera un identificador único para cada noticia basado en
    el título y la fuente, usando SHA-256.

    Esto permite detectar duplicados incluso si la misma noticia
    aparece en múltiples fuentes con distinta URL.

    Args:
        titulo: Título de la noticia.
        fuente: Nombre de la fuente.

    Returns:
        str: Hash hexadecimal de 16 caracteres (primeros 16 de SHA-256).
    """
    raw = f"{titulo.strip().lower()}|{fuente}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _normalizar_fecha(publicado: Optional[str]) -> Optional[str]:
    """
    Convierte una fecha RSS a formato ISO 8601 (YYYY-MM-DDTHH:MM:SS).

    feedparser parsea automáticamente las fechas a struct_time,
    pero no todas las fuentes incluyen fecha. Si no se puede
    determinar la fecha, retornamos None (no inventamos).

    Importante: NO se debe confundir la fecha de consulta con la
    fecha de publicación. Si la fuente no proporciona fecha, se
    deja como None.

    Args:
        publicado: Fecha en formato RSS (rfc822, ISO 8601, etc.).

    Returns:
        str o None: Fecha en ISO 8601, o None si no es parseable.
    """
    if not publicado:
        return None
    try:
        from email.utils import parsedate_to_datetime

        dt = parsedate_to_datetime(publicado)
        return dt.strftime("%Y-%m-%dT%H:%M:%S")
    except Exception:
        return None


def _asignar_categoria(titulo: str, resumen: str) -> str:
    """
    Asigna una categoría temática a una noticia basándose en
    palabras clave en el título y resumen.

    Las categorías disponibles son:
      - geopolítica
      - conflictos internacionales
      - economía
      - política
      - tecnología
      - filosofía
      - actualidad internacional (por defecto)

    Args:
        titulo: Título de la noticia.
        resumen: Resumen de la noticia.

    Returns:
        str: Categoría asignada.
    """
    texto = (titulo + " " + resumen).lower()

    reglas = [
        (["guerra", "conflicto", "ejército", "militar", "ataque",
          "bomba", "invasión", "tropas", "armas", "defensa",
          "conflict", "war", "military", "attack", "strike"],
         "conflictos internacionales"),
        (["geopolítica", "geopolítica", "frontera", "territorio",
          "soberanía", "sanción", "sanciones", "embajada",
          "diplomacia", "diplomatic", "geopolitical", "territorial",
          "sanctions"],
         "geopolítica"),
        (["economía", "economía", "mercado", "bolsa", "petróleo",
          "inflación", "pib", "comercio", "finanzas", "banco",
          "economy", "market", "inflation", "trade", "financial"],
         "economía"),
        (["política", "gobierno", "presidente", "elecciones", "parlamento",
          "congreso", "partido", "democracia", "voto",
          "politics", "government", "election", "parliament", "vote",
          "senado", "senate", "congress"],
         "política"),
        (["tecnología", "tecnología", "inteligencia artificial", "ia",
          "software", "hardware", "internet", "digital", "datos",
          "technology", "ai", "artificial intelligence", "cyber",
          "computación", "computer"],
         "tecnología"),
        (["filosofía", "filosofía", "ética", "moral", "existencial",
          "estoicismo", "aristóteles", "platón", "nietzsche",
          "philosophy", "ethical", "stoic", "wisdom"],
         "filosofía"),
    ]

    for palabras, categoria in reglas:
        if any(p in texto for p in palabras):
            return categoria

    return "actualidad internacional"


# =============================================================================
# Función principal: obtener noticias desde todas las fuentes
# =============================================================================

async def _consultar_fuentes() -> tuple[list[dict], list[str]]:
    """
    Consulta todas las fuentes RSS y retorna las noticias obtenidas.

    Separa la consulta de fuentes del manejo de caché para que la
    caché siempre contenga TODAS las noticias disponibles antes de
    aplicar filtros o límites.

    Returns:
        tuple: (lista de noticias, lista de errores por fuente)
    """
    todas_las_noticias: list[dict] = []
    fuentes_con_error: list[str] = []

    async with httpx.AsyncClient(
        timeout=15.0,
        follow_redirects=True,
        headers={"User-Agent": "AgenteNoticiasPensamiento/0.1"}
    ) as cliente:
        for nombre_fuente, url in FUENTES_RSS.items():
            try:
                respuesta = await cliente.get(url)
                respuesta.raise_for_status()
                resultado = feedparser.parse(respuesta.text)

                if resultado.bozo and not resultado.entries:
                    fuentes_con_error.append(
                        f"{nombre_fuente}: feed mal formado"
                    )
                    continue

                for entrada in resultado.entries:
                    titulo = entrada.get("title", "")
                    if not titulo:
                        continue

                    resumen_raw = (
                        entrada.get("summary")
                        or entrada.get("description")
                        or ""
                    )

                    noticia = {
                        "id": _generar_id(titulo, nombre_fuente),
                        "titulo": _limpiar_html(titulo),
                        "fuente": nombre_fuente,
                        "fecha_publicacion": _normalizar_fecha(
                            entrada.get("published")
                        ),
                        "resumen": _limpiar_html(resumen_raw)[:500],
                        "url_original": entrada.get("link", ""),
                        "categoria": _asignar_categoria(
                            titulo, resumen_raw
                        ),
                    }
                    todas_las_noticias.append(noticia)

            except httpx.TimeoutException:
                fuentes_con_error.append(
                    f"{nombre_fuente}: tiempo de espera agotado"
                )
            except httpx.HTTPStatusError as e:
                fuentes_con_error.append(
                    f"{nombre_fuente}: HTTP {e.response.status_code}"
                )
            except Exception as e:
                fuentes_con_error.append(
                    f"{nombre_fuente}: {type(e).__name__}: {str(e)[:80]}"
                )

    return todas_las_noticias, fuentes_con_error


async def obtener_noticias(
    limite: int = 10,
    topic: Optional[str] = None,
    region: Optional[str] = None,
    forzar_actualizacion: bool = False,
) -> list[dict]:
    """
    Obtiene las últimas noticias desde las fuentes RSS configuradas.

    Implementa:
      - Caché de 300 segundos (configurable vía TIEMPO_CACHE).
      - Conserva TODAS las noticias en caché antes de aplicar filtros.
      - Eliminación de noticias duplicadas por ID.
      - Orden cronológico descendente (con fecha primero, sin fecha al final).
      - Manejo independiente de errores por fuente (una fuente caída
        no afecta a las demás).
      - Filtrado opcional por tema (topic) y región (region).

    Args:
        limite: Número máximo de noticias a retornar (default: 10).
        topic:   Categoría para filtrar (ej: "geopolítica", "economía").
        region:  Término geográfico para filtrar (ej: "europa", "asia").
        forzar_actualizacion: Si True, ignora la caché.

    Returns:
        list[dict]: Lista de noticias normalizadas, ordenadas por fecha.
    """
    global _cache_noticias, _cache_timestamp

    ahora = time.time()

    # Actualizar caché si es necesario
    if (
        forzar_actualizacion
        or not _cache_noticias
        or (ahora - _cache_timestamp) >= TIEMPO_CACHE
    ):
        todas_las_noticias, fuentes_con_error = await _consultar_fuentes()

        # === Deduplicación por ID ===
        ids_vistos: set[str] = set()
        noticias_dedicadas: list[dict] = []
        for n in todas_las_noticias:
            if n["id"] not in ids_vistos:
                ids_vistos.add(n["id"])
                noticias_dedicadas.append(n)

        # === Orden cronológico descendente ===
        # Las noticias CON fecha: orden descendente (más recientes primero).
        # Las noticias SIN fecha: al final (ordenadas por título).
        # NO se inventan fechas de publicación bajo ninguna circunstancia.
        con_fecha = [n for n in noticias_dedicadas if n["fecha_publicacion"]]
        sin_fecha = [n for n in noticias_dedicadas if not n["fecha_publicacion"]]

        con_fecha.sort(key=lambda n: n["fecha_publicacion"], reverse=True)
        sin_fecha.sort(key=lambda n: n["titulo"])

        noticias_dedicadas = con_fecha + sin_fecha

        # Guardar en caché (TODAS las noticias, sin límite)
        _cache_noticias = noticias_dedicadas
        _cache_timestamp = ahora

        if fuentes_con_error:
            print(
                f"[news.py] Errores al obtener fuentes: "
                f"{'; '.join(fuentes_con_error)}"
            )

    # Trabajar sobre la caché completa (no limitada)
    resultado_final = list(_cache_noticias)

    # === Aplicar filtros sobre TODAS las noticias cacheadas ===
    if topic:
        topic_lower = topic.strip().lower()
        resultado_final = [
            n for n in resultado_final
            if topic_lower in n["categoria"]
        ]

    if region:
        region_lower = region.strip().lower()
        resultado_final = [
            n for n in resultado_final
            if region_lower in (n["titulo"] + " " + (n["resumen"] or "")).lower()
        ]

    return resultado_final[:limite]


# =============================================================================
# Búsqueda bilingüe por palabras clave
# =============================================================================

async def buscar_noticias(
    query: str,
    limite: int = 10,
) -> list[dict]:
    """
    Busca noticias por palabras clave en título y resumen.

    Soporta búsqueda bilingüe español ↔ inglés mediante el mapa
    de equivalencias. Por ejemplo, buscar "Ucrania" también encontrará
    noticias que contengan "Ukraine" y viceversa.

    Args:
        query:  Palabra o frase a buscar (case-insensitive).
        limite: Número máximo de resultados (default: 10).

    Returns:
        list[dict]: Noticias que coinciden con la búsqueda.
    """
    query_lower = query.strip().lower()
    if not query_lower:
        return []

    # Expandir la búsqueda a términos equivalentes en otros idiomas
    terminos_busqueda = _expandir_busqueda(query_lower)

    # Asegurar que la caché esté actualizada
    noticias = await obtener_noticias(limite=1000, forzar_actualizacion=False)

    coincidencias = [
        n for n in noticias
        if any(
            termino in n["titulo"].lower()
            or termino in (n["resumen"] or "").lower()
            for termino in terminos_busqueda
        )
    ]

    # Si no hay suficientes resultados, forzar actualización y buscar de nuevo
    if len(coincidencias) < limite:
        noticias_frescas = await obtener_noticias(
            limite=1000, forzar_actualizacion=True
        )
        ids_coincidencias = {n["id"] for n in coincidencias}
        for n in noticias_frescas:
            if n["id"] not in ids_coincidencias and any(
                termino in n["titulo"].lower()
                or termino in (n["resumen"] or "").lower()
                for termino in terminos_busqueda
            ):
                coincidencias.append(n)
                ids_coincidencias.add(n["id"])

    return coincidencias[:limite]


# =============================================================================
# Listado de categorías
# =============================================================================

def obtener_categorias() -> list[str]:
    """
    Retorna la lista de categorías disponibles para filtrar noticias.

    Returns:
        list[str]: Categorías temáticas predefinidas.
    """
    from api.models import CATEGORIAS_DISPONIBLES
    return CATEGORIAS_DISPONIBLES