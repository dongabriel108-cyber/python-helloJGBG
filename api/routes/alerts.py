"""
Rutas de la API - Alertas Temáticas

Endpoints:
  - POST   /alerts           → Crear una alerta temática
  - GET    /alerts           → Listar alertas
  - GET    /alerts/check     → Comprobar alertas contra noticias RSS
  - DELETE /alerts/{id}      → Eliminar una alerta
  - GET    /alerts/tool      → Herramienta Groq para alertas

Seguridad:
  - Todos los endpoints requieren autenticación mediante X-API-Key.
  - El usuario autenticado solo puede acceder a sus propias alertas.
  - Principio de mínimo privilegio: el usuario_id se obtiene del token,
    no del cuerpo de la solicitud.
"""

from fastapi import APIRouter, Query, HTTPException, Path, Depends
from typing import Optional

from api.services.alerts import (
    crear_alerta,
    listar_alertas,
    eliminar_alerta,
    comprobar_alertas,
    obtener_herramienta_groq,
)
from api.models import (
    AlertaTematicaCreate,
    AlertaTematicaResponse,
    AlertasTematicasListResponse,
    AlertaTematicaDeleteResponse,
    AlertasCheckResponse,
    AlertaTematicaCheckResult,
)
from api.auth import verificar_token, UsuarioAutenticado

router = APIRouter(prefix="/alerts", tags=["alerts"])


def _dict_a_alerta_response(d: dict) -> AlertaTematicaResponse:
    """Convierte un diccionario del CSV al modelo Pydantic."""
    return AlertaTematicaResponse(
        id=d.get("ID", ""),
        usuario_id=d.get("UsuarioID", ""),
        tema=d.get("Tema", ""),
        region=d.get("Region") or None,
        activo=d.get("Activo", "activo"),
        fecha_creacion=d.get("FechaCreacion", ""),
        ultima_comprobacion=d.get("UltimaComprobacion", ""),
    )


@router.post("", response_model=AlertaTematicaResponse, status_code=201)
async def crear_alerta_endpoint(
    body: AlertaTematicaCreate,
    usuario: UsuarioAutenticado = Depends(verificar_token),
):
    """
    Crea una nueva alerta temática para vigilar un tema en las noticias.

    Si ya existe una alerta con el mismo usuario, tema y región,
    retorna error 409 (conflicto).
    """
    resultado = crear_alerta(
        usuario_id=usuario.user_id,
        tema=body.tema,
        region=body.region,
    )
    return _dict_a_alerta_response(resultado)


@router.get("", response_model=AlertasTematicasListResponse)
async def listar_alertas_endpoint(
    usuario: UsuarioAutenticado = Depends(verificar_token),
):
    """
    Lista las alertas temáticas del usuario autenticado.

    Solo se devuelven las alertas del usuario autenticado.
    """
    resultados = listar_alertas(usuario_id=usuario.user_id)
    items = [_dict_a_alerta_response(r) for r in resultados]
    return AlertasTematicasListResponse(total=len(items), items=items)


@router.get("/check", response_model=AlertasCheckResponse)
async def check_alertas_endpoint(
    usuario: UsuarioAutenticado = Depends(verificar_token),
):
    """
    Comprueba todas las alertas activas del usuario autenticado
    contra las noticias RSS disponibles.

    Detecta nuevas noticias que coincidan con los temas vigilados.
    Las noticias ya notificadas anteriormente no se repiten.
    """
    resultados = await comprobar_alertas(usuario_id=usuario.user_id)
    items = [
        AlertaTematicaCheckResult(
            alerta_id=r["alerta_id"],
            tema=r["tema"],
            nuevas_noticias=r["nuevas_noticias"],
            noticias=r["noticias"],
        )
        for r in resultados
    ]
    return AlertasCheckResponse(total_alertas=len(items), resultados=items)


@router.delete("/{id}", response_model=AlertaTematicaDeleteResponse)
async def eliminar_alerta_endpoint(
    id: str = Path(..., description="ID de la alerta a eliminar"),
    usuario: UsuarioAutenticado = Depends(verificar_token),
):
    """
    Elimina una alerta temática por su ID.

    Verifica que la alerta pertenezca al usuario autenticado.
    """
    eliminado = eliminar_alerta(alerta_id=id, usuario_id=usuario.user_id)
    return AlertaTematicaDeleteResponse(
        mensaje=f"Alerta '{id}' eliminada correctamente",
        id_eliminado=eliminado.get("ID", id),
    )


@router.get("/tool")
async def herramienta_groq_alertas():
    """
    Devuelve la definición de la herramienta Groq para consultar
    alertas temáticas dentro del Agent Loop.
    """
    return {"herramienta": obtener_herramienta_groq()}