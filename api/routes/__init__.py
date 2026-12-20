"""
Rutas de la API - Agente de Noticias y Pensamiento

Define los endpoints disponibles en la API.

Endpoints implementados:
  - GET /health              → Verificación de salud
  - GET /news/live           → Noticias en vivo (con filtros)
  - GET /news/search         → Búsqueda por palabras clave
  - GET /news/categories     → Listado de categorías disponibles
"""

from fastapi import APIRouter, Query, HTTPException
import hashlib
from api.models import (
    HealthResponse,
    NoticiaResponse,
    CategoriasResponse,
    ErrorResponse,
)
from api.services.news import (
    obtener_noticias,
    buscar_noticias,
    obtener_categorias,
)
from datetime import datetime
from typing import Optional
from api.services.research import (
    ProviderState, ResearchQuery, ResearchScope, TimeWindow, create_research_engine,
)


# =============================================================================
# Router principal
# =============================================================================
router_principal = APIRouter()


# =============================================================================
# Endpoint: Health Check
# =============================================================================

@router_principal.get(
    "/health",
    response_model=HealthResponse,
    tags=["Salud"],
    summary="Verificar estado del servidor",
    description="Endpoint de verificación de salud del servidor.",
)
async def health_check():
    """
    Endpoint de verificación de salud del servidor.

    Returns:
        HealthResponse: Estado actual del servidor con versión y timestamp.
    """
    return HealthResponse(
        estado="ok",
        version="0.1.0",
        timestamp=datetime.now(),
    )


# =============================================================================
# Endpoint: Noticias en vivo
# =============================================================================

@router_principal.get(
    "/news/live",
    response_model=NoticiaResponse,
    tags=["Noticias"],
    summary="Obtener noticias en vivo",
    description=(
        "Obtiene las últimas noticias internacionales desde múltiples "
        "fuentes RSS (BBC, Al Jazeera, DW, El País). Permite filtrar "
        "por categoría temática y región geográfica."
    ),
)
async def news_live(
    topic: Optional[str] = Query(
        default=None,
        description=(
            "Filtrar por categoría temática. Valores disponibles: "
            "geopolítica, conflictos internacionales, economía, política, "
            "tecnología, filosofía, actualidad internacional"
        ),
    ),
    region: Optional[str] = Query(
        default=None,
        description=(
            "Filtrar por región o país (ej: 'europa', 'asia', 'américa', "
            " 'eeuu', 'china'). Busca en título y resumen."
        ),
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=50,
        description="Número máximo de noticias a retornar (1-50).",
    ),
):
    """
    Obtiene las últimas noticias internacionales de fuentes RSS.

    Las noticias se cachean por 300 segundos. Los filtros se aplican
    después de la caché, por lo que no requieren una nueva consulta
    a las fuentes.

    Args:
        topic:  Categoría temática para filtrar.
        region: Término geográfico para filtrar.
        limit:  Máximo de resultados.

    Returns:
        NoticiaResponse: Lista de noticias y metadatos.
    """
    # Validar categoría si se proporciona
    if topic and topic.lower() not in obtener_categorias():
        raise HTTPException(
            status_code=400,
            detail=(
                f"Categoría '{topic}' no válida. "
                f"Categorías disponibles: {', '.join(obtener_categorias())}"
            ),
        )

    try:
        noticias = await obtener_noticias(
            limite=limit,
            topic=topic,
            region=region,
        )
    except Exception as e:
        raise HTTPException(
            status_code=503,
            detail=f"Error al obtener noticias de las fuentes: {str(e)}",
        )

    return NoticiaResponse(
        total=len(noticias),
        noticias=noticias,
        fuente="RSS",
    )


# =============================================================================
# Endpoint: Búsqueda de noticias
# =============================================================================

@router_principal.get(
    "/news/search",
    response_model=NoticiaResponse,
    tags=["Noticias"],
    summary="Buscar noticias por palabras clave",
    description=(
        "Busca noticias en español e inglés por palabras clave "
        "en el título o resumen. Soporta búsquedas en ambos idiomas."
    ),
)
async def news_search(
    q: str = Query(
        default=...,
        min_length=2,
        max_length=100,
        description="Término de búsqueda (mín. 2 caracteres).",
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=50,
        description="Número máximo de resultados (1-50).",
    ),
    time_window: TimeWindow = Query(default=TimeWindow.ANY),
    region: Optional[str] = Query(default=None, max_length=100),
):
    """
    Busca noticias por palabras clave en título y resumen.

    La búsqueda es case-insensitive y funciona en español e inglés.
    Si no hay resultados en caché, fuerza una actualización de fuentes.

    Args:
        q:     Término de búsqueda.
        limit: Máximo de resultados.

    Returns:
        NoticiaResponse: Lista de noticias coincidentes.
    """
    if not q or len(q.strip()) < 2:
        raise HTTPException(
            status_code=400,
            detail="El término de búsqueda debe tener al menos 2 caracteres.",
        )

    try:
        investigation = await create_research_engine().investigate(ResearchQuery(
            text=q,
            original_text=q,
            scope=ResearchScope.NEWS,
            regions=[region] if region else [],
            countries=[region] if region and region.lower() not in {"africa", "asia", "middle east", "europe"} else [],
            time_window=time_window,
            limit=limit,
        ))
        # Preserve legacy RSS article schema and merge verified web results.
        noticias_rss = await buscar_noticias(query=q, limite=limit)
        noticias_web = [{
            "id": hashlib.sha256(item.url.encode()).hexdigest()[:16],
            "titulo": investigation.translated_titles.get(item.url, item.title),
            "fuente": item.source_name,
            "fecha_publicacion": item.published_at.isoformat() if item.published_at else None,
            "resumen": investigation.translated_snippets.get(item.url, item.snippet),
            "url_original": item.url,
            "categoria": "actualidad internacional",
        } for item in investigation.documents]
        merged = {item.get("url_original"): item for item in noticias_rss if item.get("url_original")}
        for item in noticias_web:
            merged.setdefault(item["url_original"], item)
        noticias = list(merged.values())[:limit]
    except Exception as e:
        raise HTTPException(
            status_code=503,
            detail=f"Error al buscar noticias: {str(e)}",
        )

    return NoticiaResponse(
        total=len(noticias),
        noticias=noticias,
        fuente=("Tavily + RSS" if any(r.provider == "Tavily" and r.state == ProviderState.OK
                          for r in investigation.providers)
            else "RSS (cobertura limitada)"),
    )


# =============================================================================
# Endpoint: Categorías disponibles
# =============================================================================

@router_principal.get(
    "/news/categories",
    response_model=CategoriasResponse,
    tags=["Noticias"],
    summary="Listar categorías disponibles",
    description=(
        "Retorna la lista de categorías temáticas disponibles para "
        "filtrar noticias en el endpoint /news/live."
    ),
)
async def news_categories():
    """
    Obtiene la lista de categorías temáticas disponibles.

    Returns:
        CategoriasResponse: Lista de categorías.
    """
    categorias = obtener_categorias()
    return CategoriasResponse(
        categorias=categorias,
        total=len(categorias),
    )