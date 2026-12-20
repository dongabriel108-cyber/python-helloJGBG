"""
Módulo de Autenticación y Autorización - Agente de Noticias y Pensamiento

Implementa autenticación mediante API key para el prototipo.
Cada token de API se asigna a un identificador de usuario.

Principios aplicados:
  - La identidad del usuario se obtiene de una credencial validada por el servidor
    (cabecera X-API-Key), no de parámetros arbitrarios en la URL o el cuerpo.
  - Mínimo privilegio: los tokens solo permiten acceder a los recursos del
    usuario propietario.
  - Denegación por defecto: cualquier endpoint sin token válido recibe 401.
  - Separación de usuarios: un usuario no puede consultar/modificar/eliminar
    registros de otros usuarios.

Uso en endpoints:
    @router.get("/saved")
    async def listar_guardados(
        usuario: UsuarioAutenticado = Depends(verificar_token),
        ...
    ):
        # usuario.user_id contiene el ID del usuario autenticado
        resultados = listar_guardados(usuario_id=usuario.user_id)

Variables de entorno:
  - API_AUTH_TOKENS: JSON con mapeo token -> {user_id, nombre}
    Ejemplo: {"tk-demo-1234": {"user_id": "user-demo", "nombre": "Demo"}}
  - API_AUTH_ENABLED: "true" para activar autenticación (por defecto "true")
"""

from __future__ import annotations

import json
import os
import hmac
from typing import Optional

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

load_dotenv(override=False)

# =============================================================================
# Configuración
# =============================================================================

# Cargar tokens desde variable de entorno
_AUTH_TOKENS_RAW = os.getenv("API_AUTH_TOKENS", "{}")

try:
    _AUTH_TOKENS: dict[str, dict[str, str]] = json.loads(_AUTH_TOKENS_RAW)
except (json.JSONDecodeError, TypeError):
    _AUTH_TOKENS = {}

# No se crea una credencial conocida por defecto. Con autenticación activa,
# el servidor debe recibir tokens explícitos mediante API_AUTH_TOKENS.

_AUTH_ENABLED = os.getenv("API_AUTH_ENABLED", "true").lower() == "true"

# =============================================================================
# Esquema de seguridad FastAPI
# =============================================================================

# Cabecera donde se espera el token
API_KEY_HEADER = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,  # Nosotros manejamos el error para dar mensajes claros
    description="Token de autenticación. Obtén tu token del administrador.",
)


class UsuarioAutenticado(BaseModel):
    """Modelo que representa un usuario autenticado."""
    user_id: str = Field(..., description="Identificador único del usuario")
    nombre: str = Field(..., description="Nombre o alias del usuario")
    token: str = Field(..., description="Token utilizado para autenticarse")


# =============================================================================
# Dependencia de autenticación
# =============================================================================


async def verificar_token(
    x_api_key: Optional[str] = Depends(API_KEY_HEADER),
) -> UsuarioAutenticado:
    """
    Dependencia FastAPI que verifica el token de API.

    Extrae el token de la cabecera X-API-Key, lo valida contra
    los tokens configurados y devuelve la identidad del usuario.

    Si la autenticación está deshabilitada (API_AUTH_ENABLED=false),
    asigna un usuario anónimo por defecto.

    Returns:
        UsuarioAutenticado: Datos del usuario autenticado.

    Raises:
        HTTPException 401: Si el token no es válido.
        HTTPException 500: Si hay error de configuración.
    """
    if not _AUTH_ENABLED:
        return UsuarioAutenticado(
            user_id="user-anon",
            nombre="Anónimo",
            token="",
        )

    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "Se requiere autenticación",
                "mensaje": (
                    "Debes proporcionar un token de API en la cabecera "
                    "X-API-Key. Si eres un usuario nuevo, solicita tu "
                    "token al administrador."
                ),
            },
            headers={"WWW-Authenticate": "API-Key"},
        )

    # Buscar el token (comparación segura)
    datos_usuario = _validar_token(x_api_key)

    if datos_usuario is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "Token inválido",
                "mensaje": (
                    "El token proporcionado no es válido o ha expirado. "
                    "Verifica tu token o solicita uno nuevo al administrador."
                ),
            },
            headers={"WWW-Authenticate": "API-Key"},
        )

    return UsuarioAutenticado(
        user_id=datos_usuario["user_id"],
        nombre=datos_usuario.get("nombre", "Usuario"),
        token=x_api_key,
    )


def verificar_token_opcional(
    x_api_key: Optional[str] = Depends(API_KEY_HEADER),
) -> Optional[UsuarioAutenticado]:
    """
    Dependencia FastAPI que verifica el token si está presente,
    pero no rechaza la solicitud si falta.

    Útil para endpoints públicos que opcionalmente personalizan
    la respuesta según el usuario.

    Returns:
        UsuarioAutenticado o None si no hay token.
    """
    if not x_api_key:
        return None

    datos_usuario = _validar_token(x_api_key)
    if datos_usuario is None:
        return None

    return UsuarioAutenticado(
        user_id=datos_usuario["user_id"],
        nombre=datos_usuario.get("nombre", "Usuario"),
        token=x_api_key,
    )


# =============================================================================
# Funciones internas
# =============================================================================


def _validar_token(token: str) -> Optional[dict[str, str]]:
    """
    Valida un token contra el almacén de tokens configurados.

    Usa comparación de longitud constante para evitar timing attacks.

    Args:
        token: Token a validar.

    Returns:
        dict con datos del usuario o None si no es válido.
    """
    for tk, datos in _AUTH_TOKENS.items():
        if hmac.compare_digest(tk, token):
            return datos
    return None


def obtener_usuario_por_token(token: str) -> Optional[str]:
    """
    Obtiene el user_id asociado a un token.

    Args:
        token: Token de API.

    Returns:
        user_id o None si el token no es válido.
    """
    datos = _validar_token(token)
    if datos:
        return datos["user_id"]
    return None


def es_propietario(token: str, user_id_recurso: str) -> bool:
    """
    Verifica si el token pertenece al propietario de un recurso.

    Args:
        token: Token de API del solicitante.
        user_id_recurso: ID del usuario propietario del recurso.

    Returns:
        True si el token pertenece al propietario.
    """
    datos = _validar_token(token)
    if datos:
        return datos["user_id"] == user_id_recurso
    return False