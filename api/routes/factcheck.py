"""
Rutas de verificación de noticias (Fact-Checking) - Agente de Noticias y Pensamiento

Endpoints disponibles:
  - POST /news/verify                → Verificar una noticia o afirmación
  - GET  /news/verifications          → Listar verificaciones realizadas
  - GET  /news/verifications/{id}    → Detalle de una verificación específica
"""

from fastapi import APIRouter, Query, HTTPException, Path, Depends
from typing import Optional

from api.models import (
    VerificacionRequest,
    VerificacionResponse,
    VerificacionesListResponse,
    ErrorResponse,
)
from api.services.factcheck import (
    verificar_noticia,
    listar_verificaciones_usuario,
    obtener_verificacion_usuario,
)
from api.auth import verificar_token, UsuarioAutenticado


# =============================================================================
# Router de fact-checking
# =============================================================================

router_factcheck = APIRouter()


# =============================================================================
# Endpoint: Verificar noticia
# =============================================================================

@router_factcheck.post(
    "/news/verify",
    response_model=VerificacionResponse,
    tags=["Fact-Checking"],
    summary="Verificar una noticia o afirmación",
    description=(
        "Analiza un texto o titular, extrae afirmaciones verificables, "
        "busca evidencia en fuentes RSS y servicios de fact-checking, "
        "y clasifica el resultado en: Confirmada, Verificada, "
        "Parcialmente verificada, No verificada o Falsa."
    ),
    responses={
        200: {
            "description": "Verificación completada exitosamente",
            "model": VerificacionResponse,
        },
        400: {
            "description": "Solicitud inválida (texto muy corto, URL inválida)",
            "model": ErrorResponse,
        },
        422: {
            "description": "Error de validación de parámetros",
        },
    },
)
async def verify_news(request: VerificacionRequest, usuario: UsuarioAutenticado = Depends(verificar_token)):
    """
    Verifica una noticia o afirmación.

    Recibe un texto y opcionalmente una URL. Busca evidencia en
    múltiples fuentes y clasifica las afirmaciones encontradas.

    Args:
        request: Cuerpo de la solicitud con texto y URL opcional.

    Returns:
        VerificacionResponse: Resultado completo de la verificación.

    Raises:
        HTTPException 400: Si el texto es muy corto o la URL es inválida.
    """
    if not request.texto or len(request.texto.strip()) < 10:
        raise HTTPException(
            status_code=400,
            detail="El texto debe tener al menos 10 caracteres para verificar.",
        )

    try:
        resultado = await verificar_noticia(
            texto=request.texto,
            url=request.url,
            usuario_id=usuario.user_id,
        )
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="La solicitud contiene una URL inválida o no permitida.",
        )
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="No se pudo completar la verificación.",
        )

    return resultado


# =============================================================================
# Endpoint: Listar verificaciones
# =============================================================================

@router_factcheck.get(
    "/news/verifications",
    tags=["Fact-Checking"],
    summary="Listar verificaciones realizadas",
    description=(
        "Retorna el historial de verificaciones realizadas, "
        "ordenadas de más reciente a más antigua."
    ),
    responses={
        200: {
            "description": "Lista de verificaciones obtenida exitosamente",
            "content": {
                "application/json": {
                    "example": {
                        "total": 1,
                        "verificaciones": [
                            {
                                "id": "abc123",
                                "texto_original": "Texto verificado",
                                "clasificacion_global": "No verificada",
                                "fecha_verificacion": "2024-01-01T00:00:00",
                            }
                        ],
                    }
                }
            },
        },
    },
)
async def list_verifications(
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
        description="Número máximo de verificaciones a retornar (1-100).",
    ),
    usuario: UsuarioAutenticado = Depends(verificar_token),
):
    """
    Lista las verificaciones realizadas, ordenadas por fecha descendente.

    Args:
        limit: Número máximo de resultados (1-100, default 20).

    Returns:
        dict: Diccionario con total y lista de verificaciones.
    """
    try:
        todas = listar_verificaciones_usuario(usuario.user_id, limit)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="No se pudo cargar el historial de verificaciones.",
        )

    return {
        "total": len(todas),
        "verificaciones": todas,
    }


# =============================================================================
# Endpoint: Detalle de verificación
# =============================================================================

@router_factcheck.get(
    "/news/verifications/{verificacion_id}",
    tags=["Fact-Checking"],
    summary="Obtener detalle de una verificación",
    description=(
        "Retorna el detalle completo de una verificación "
        "específica por su ID."
    ),
    responses={
        200: {
            "description": "Verificación encontrada exitosamente",
        },
        404: {
            "description": "Verificación no encontrada",
            "model": ErrorResponse,
        },
    },
)
async def get_verification(
    verificacion_id: str = Path(
        ...,
        min_length=8,
        max_length=64,
        description="ID único de la verificación (hash SHA-256 de 16 caracteres).",
    ),
    usuario: UsuarioAutenticado = Depends(verificar_token),
):
    """
    Obtiene el detalle de una verificación específica por su ID.

    Args:
        verificacion_id: ID de la verificación a consultar.

    Returns:
        dict: Detalle completo de la verificación.

    Raises:
        HTTPException 404: Si no se encuentra la verificación.
    """
    try:
        verificacion = obtener_verificacion_usuario(verificacion_id, usuario.user_id)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="No se pudo buscar la verificación.",
        )

    if not verificacion:
        raise HTTPException(
            status_code=404,
            detail="No se encontró la verificación.",
        )

    return verificacion