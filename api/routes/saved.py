"""
Rutas de la API - Noticias Guardadas

Endpoints:
  - POST   /saved              → Guardar una noticia o reflexión
  - GET    /saved              → Listar registros guardados
  - DELETE /saved/{id}         → Eliminar un registro guardado
  - GET    /saved/tool         → Herramienta Groq para guardados

Seguridad:
  - Todos los endpoints requieren autenticación mediante X-API-Key.
  - El usuario autenticado solo puede acceder a sus propios registros.
  - Principio de mínimo privilegio: el usuario_id se obtiene del token,
    no del cuerpo de la solicitud (excepto para creación).
"""

from fastapi import APIRouter, Query, HTTPException, Path, Depends
from typing import Optional

from api.services.saved import (
    guardar_noticia,
    listar_guardados,
    eliminar_guardado,
    obtener_herramienta_groq,
)
from api.models import (
    NoticiaGuardadaCreate,
    NoticiaGuardadaResponse,
    NoticiasGuardadasListResponse,
    NoticiaGuardadaDeleteResponse,
)
from api.auth import verificar_token, UsuarioAutenticado

router = APIRouter(prefix="/saved", tags=["saved"])


def _dict_a_response(d: dict) -> NoticiaGuardadaResponse:
    """Convierte un diccionario del CSV al modelo Pydantic."""
    return NoticiaGuardadaResponse(
        id=d.get("ID", ""),
        usuario_id=d.get("UsuarioID", ""),
        titulo=d.get("Titulo", ""),
        url=d.get("URL") or None,
        categoria=d.get("Categoria", ""),
        fuente=d.get("Fuente", ""),
        nota_personal=d.get("NotaPersonal") or None,
        tipo=d.get("Tipo", ""),
        fecha_creacion=d.get("FechaCreacion", ""),
    )


@router.post("", response_model=NoticiaGuardadaResponse, status_code=201)
async def crear_guardado(
    body: NoticiaGuardadaCreate,
    usuario: UsuarioAutenticado = Depends(verificar_token),
):
    """
    Guarda una noticia o reflexión para el usuario autenticado.

    Si ya existe un registro con el mismo usuario y título,
    retorna error 409 (conflicto).
    """
    # Normalizar tipo (aceptar "reflexion" sin tilde)
    tipo = body.tipo
    if tipo == "reflexion":
        tipo = "reflexión"

    resultado = guardar_noticia(
        usuario_id=usuario.user_id,
        titulo=body.titulo,
        categoria=body.categoria,
        fuente=body.fuente,
        tipo=tipo,
        url=body.url,
        nota_personal=body.nota_personal,
    )
    return _dict_a_response(resultado)


@router.get("", response_model=NoticiasGuardadasListResponse)
async def listar_guardados_endpoint(
    usuario: UsuarioAutenticado = Depends(verificar_token),
    tipo: Optional[str] = Query(
        None, description="Filtrar por tipo: noticia o reflexión"
    ),
    categoria: Optional[str] = Query(
        None, description="Filtrar por categoría"
    ),
    limite: int = Query(
        50, ge=1, le=100, description="Número máximo de resultados"
    ),
):
    """
    Lista las noticias y reflexiones guardadas del usuario autenticado.

    Parámetros opcionales para filtrar por tipo y categoría.
    Solo se devuelven los registros del usuario autenticado.
    """
    if tipo and tipo not in ("noticia", "reflexión", "reflexion"):
        raise HTTPException(
            status_code=400,
            detail="El tipo debe ser 'noticia' o 'reflexión'",
        )

    resultados = listar_guardados(
        usuario_id=usuario.user_id,
        tipo=tipo,
        categoria=categoria,
        limite=limite,
    )
    items = [_dict_a_response(r) for r in resultados]
    return NoticiasGuardadasListResponse(total=len(items), items=items)


@router.delete("/{id}", response_model=NoticiaGuardadaDeleteResponse)
async def eliminar_guardado_endpoint(
    id: str = Path(..., description="ID del registro a eliminar"),
    usuario: UsuarioAutenticado = Depends(verificar_token),
):
    """
    Elimina un registro guardado por su ID.

    Verifica que el registro pertenezca al usuario autenticado.
    """
    eliminado = eliminar_guardado(registro_id=id, usuario_id=usuario.user_id)
    return NoticiaGuardadaDeleteResponse(
        mensaje=f"Registro '{id}' eliminado correctamente",
        id_eliminado=eliminado.get("ID", id),
    )


@router.get("/tool")
async def herramienta_groq_guardados():
    """
    Devuelve la definición de la herramienta Groq para consultar
    noticias guardadas dentro del Agent Loop.
    """
    return {"herramienta": obtener_herramienta_groq()}