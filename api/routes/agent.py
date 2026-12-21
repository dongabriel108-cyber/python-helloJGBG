"""
Rutas de la API - Agent Loop

Endpoints:
  - POST /agent/chat → Procesa un mensaje del usuario a través del Agent Loop
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, ConfigDict, Field

from api.agent.agent import gemini_agent
# Historical patch target retained for downstream tests/integrations; Gemini is
# the only function invoked by this route.
groq_agent = gemini_agent
from api.security import validar_mensaje
from api.auth import verificar_token, UsuarioAutenticado

router = APIRouter(prefix="/agent", tags=["agent"])


# =============================================================================
# Modelos de petición y respuesta
# =============================================================================

class AgentChatRequest(BaseModel):
    """Petición para el Agent Loop."""
    message: str = Field(
        ..., min_length=1, max_length=5000,
        description="Mensaje del usuario para el agente"
    )
    session_id: str = Field(
        default="default", max_length=128,
        description="Identificador de sesión para memoria contextual"
    )
    model_config = ConfigDict(extra="ignore")


class AgentChatResponse(BaseModel):
    """Respuesta del Agent Loop."""
    response: str = Field(..., description="Respuesta final del agente")
    iterations: int = Field(..., description="Número de iteraciones realizadas")
    tools_used: list[str] = Field(
        default_factory=list,
        description="Herramientas utilizadas en la conversación"
    )
    session_id: str = Field(
        default="default",
        description="Identificador de sesión"
    )
    model: str = Field(default="", description="Modelo que generó la respuesta")
    provider: str = Field(default="", description="Proveedor que generó la respuesta")


class AgentToolResponse(BaseModel):
    """Respuesta con las herramientas disponibles."""
    tools: list[dict] = Field(
        ..., description="Definiciones de herramientas disponibles"
    )
    total: int = Field(..., description="Número de herramientas")


# =============================================================================
# Endpoints
# =============================================================================

@router.post(
    "/chat",
    response_model=AgentChatResponse,
    summary="Procesar mensaje del usuario",
    description=(
        "Envía un mensaje al Agent Loop. El agente utiliza Gemini para "
        "razonar y orquestar las herramientas disponibles (noticias, "
        "filosofía, fact-checking, guardados y alertas) para responder "
        "de forma inteligente y contextual."
    ),
)
async def agent_chat(
    request: AgentChatRequest,
    usuario: UsuarioAutenticado = Depends(verificar_token),
):
    """
    Procesa un mensaje del usuario a través del Agent Loop.

    Args:
        request: Mensaje del usuario y configuraciones opcionales.
        usuario: Usuario autenticado (se obtiene del token X-API-Key).

    Returns:
        AgentChatResponse: Respuesta generada por el agente.
    """
    # El session_id se deriva del usuario autenticado para
    # garantizar aislamiento entre sesiones de distintos usuarios
    import hashlib
    import json
    session_id = hashlib.sha256(json.dumps([usuario.user_id, request.session_id], ensure_ascii=False).encode()).hexdigest()
    # =====================================================================
    # VALIDACIÓN DE SEGURIDAD: primera capa en el endpoint
    # =====================================================================
    validacion = validar_mensaje(
        mensaje=request.message,
        session_id=session_id,
    )
    if not validacion["permitido"]:
        raise HTTPException(
            status_code=400,
            detail={
                "error": validacion["respuesta_rechazo"],
                "motivo": validacion["motivo"],
            },
        )
    # =====================================================================

    try:
        result = await groq_agent(
            user_message=request.message,
            session_id=session_id,
            usuario_id=usuario.user_id,
        )
        # Restaurar el session_id original del usuario en la respuesta
        result["session_id"] = request.session_id
        return AgentChatResponse(
            response=result["response"],
            iterations=result["iterations"],
            tools_used=result["tools_used"],
            session_id=result["session_id"],
            model=result.get("model", ""),
            provider=result.get("provider", ""),
        )
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="No se pudo completar la solicitud.",
        )


@router.get(
    "/tools",
    response_model=AgentToolResponse,
    summary="Listar herramientas disponibles",
    description="Devuelve las definiciones de todas las herramientas del agente.",
)
async def agent_tools():
    """
    Devuelve las definiciones de todas las herramientas disponibles
    para el Agent Loop.
    """
    from api.agent.agent import _cargar_herramientas as cargar_herramientas

    registro = cargar_herramientas()
    tools = [r["definicion"] for r in registro.values()]
    return AgentToolResponse(tools=tools, total=len(tools))