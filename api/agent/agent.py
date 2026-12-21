"""
Agent Loop - Agente de Noticias y Pensamiento

Implementa el bucle principal de razonamiento del agente de IA
que orquesta las herramientas disponibles mediante Gemini.

Arquitectura:
  1. Recibir mensaje del usuario
  2. Validar mensaje con seguridad por capas (api.security)
  3. Construir contexto con historial de conversación
    4. Enviar a Gemini con definiciones de herramientas
  5. Procesar respuesta: si hay tool_calls, validar herramienta, ejecutar y continuar
  6. Máximo 5 iteraciones por turno
  7. Sanitizar resultados de herramientas externas (no confiables)
  8. Validar respuesta antes de devolverla
  9. Registrar toda la interacción en conversation_log.csv (append-only)

Herramientas disponibles:
  - consultar_noticias     → api.services.news
  - consultar_filosofia    → api.services.philosophy
  - verificar_noticia      → api.services.factcheck
  - consultar_guardados    → api.services.saved
  - consultar_alertas      → api.services.alerts
"""

from __future__ import annotations

import csv
import json
import asyncio
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv

load_dotenv(override=False)

# =============================================================================
# Seguridad
# =============================================================================

from api.security import (
    validar_mensaje,
    validar_herramienta,
    sanitizar_resultado_herramienta,
    obtener_system_prompt_seguro,
    validar_respuesta,
    _registrar_evento_seguridad,
    _sanitizar_csv,
)

# =============================================================================
# Configuración
# =============================================================================

DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"
# Legacy constant retained for consumers of the former Groq agent API.
# Provider selection is intentionally Gemini-only; this is not used to route calls.
GROQ_MODEL = DEFAULT_GEMINI_MODEL

MAX_ITERACIONES = 5
logger = logging.getLogger(__name__)


def _registrar_fallo_proveedor(exc: Exception, *, proveedor: str, fase: str, iteracion: int) -> str:
    """Provider-neutral safe error message; never logs provider response bodies."""
    status = getattr(exc, "status_code", None)
    category = _categoria_error_proveedor(exc, status)
    logger.warning("LLM fallo proveedor=%s fase=%s iteracion=%d HTTP=%s categoria=%s tipo=%s",
                   proveedor, fase, iteracion, status if isinstance(status, int) else None,
                   category, type(exc).__name__)
    if status == 429 or (isinstance(status, int) and status >= 500):
        return "Los proveedores de IA alcanzaron un límite o no están disponibles temporalmente. Inténtalo más tarde."
    return "No se pudo completar la solicitud con los proveedores de IA configurados."


def _categoria_error_proveedor(exc: Exception, status: Any = None) -> str:
    """Return a bounded safe category; do not log exception bodies or headers."""
    code = getattr(exc, "code", None)
    known_codes = {
        "RESOURCE_EXHAUSTED": "quota_or_rate_limit",
        "INVALID_ARGUMENT": "bad_request_or_protocol",
        "FAILED_PRECONDITION": "bad_request_or_protocol",
        "UNAUTHENTICATED": "authentication_or_permission",
        "PERMISSION_DENIED": "authentication_or_permission",
        "MAX_TOKENS": "response_length_limit",
        "CONTEXT_LENGTH_EXCEEDED": "context_length_limit",
    }
    if isinstance(code, str) and code in known_codes:
        return known_codes[code]
    if status == 429:
        return "quota_or_rate_limit"
    if status == 400:
        return "bad_request_or_protocol"
    if status in (401, 403):
        return "authentication_or_permission"
    if status == 413:
        return "request_too_large"
    if isinstance(status, int) and status >= 500:
        return "provider_unavailable"
    return "transport_or_client_error"


def _mensaje_asistente_herramientas(msg: Any) -> dict:
    """Preserve recognized Gemini/OpenAI-compatible metadata without inventing fields."""
    assistant = {
        'role': 'assistant', 'content': msg.content,
        'tool_calls': [
            {'id': call.id, 'type': 'function',
             'function': {'name': call.function.name, 'arguments': call.function.arguments}}
            for call in msg.tool_calls
        ],
    }
    for name in ("thought_signature", "extra_content"):
        value = getattr(msg, name, None)
        if value is not None:
            assistant[name] = value
    # SDK versions may expose provider extensions as a mapping; preserve only
    # these known fields and only when supplied by the original response.
    extra = getattr(msg, "model_extra", None)
    if isinstance(extra, dict):
        for name in ("thought_signature", "extra_content"):
            if name not in assistant and extra.get(name) is not None:
                assistant[name] = extra[name]
    for source_call, target_call in zip(msg.tool_calls, assistant["tool_calls"]):
        for name in ("thought_signature", "extra_content"):
            value = getattr(source_call, name, None)
            if value is not None:
                target_call[name] = value
        call_extra = getattr(source_call, "model_extra", None)
        if isinstance(call_extra, dict):
            for name in ("thought_signature", "extra_content"):
                if name not in target_call and call_extra.get(name) is not None:
                    target_call[name] = call_extra[name]
    return assistant

from api.storage import DATA_DIR

RUTA_LOG = str(DATA_DIR / "conversation_log.csv")

CAMPOS_LOG = [
    "timestamp",
    "session_id",
    "user_message",
    "agent_response",
    "iterations",
    "tools_used",
    "model",
]

# =============================================================================
# Importación bajo demanda de herramientas para evitar dependencias circulares
# y permitir que las herramientas se ejecuten de forma asíncrona
# =============================================================================

_TOOL_REGISTRY: dict[str, dict[str, Any]] = {}


def _cargar_herramientas() -> dict[str, dict[str, Any]]:
    """
    Carga dinámicamente las definiciones de herramientas y sus ejecutores.

    Returns:
        dict: Mapeo nombre_herramienta -> {"definicion": dict, "ejecutor": callable}
    """
    global _TOOL_REGISTRY
    if _TOOL_REGISTRY:
        return _TOOL_REGISTRY

    from api.models import (
        obtener_herramienta_groq_guardados,
        obtener_herramienta_groq_alertas,
        obtener_herramienta_groq_verificar_noticia,
        obtener_herramienta_groq_noticias,
        obtener_herramienta_groq_buscar_web,
    )
    from api.services.philosophy import obtener_herramienta_groq as herramienta_filosofia

    # --- Definiciones de herramientas ---
    definiciones = [
        obtener_herramienta_groq_noticias(),
        obtener_herramienta_groq_buscar_web(),
        herramienta_filosofia(),
        obtener_herramienta_groq_verificar_noticia(),
        obtener_herramienta_groq_guardados(),
        obtener_herramienta_groq_alertas(),
    ]

    # --- Ejecutores de herramientas (mapean nombre → función real) ---
    ejecutores = {
        "consultar_noticias": _ejecutar_consultar_noticias,
        "buscar_web": _ejecutar_buscar_web,
        "consultar_filosofia": _ejecutar_consultar_filosofia,
        "verificar_noticia": _ejecutar_verificar_noticia,
        "consultar_guardados": _ejecutar_consultar_guardados,
        "consultar_alertas": _ejecutar_consultar_alertas,
    }

    for definicion in definiciones:
        name = definicion["function"]["name"]
        _TOOL_REGISTRY[name] = {
            "definicion": definicion,
            "ejecutor": ejecutores.get(name),
        }

    return _TOOL_REGISTRY


# =============================================================================
# Ejecutores de herramientas
# =============================================================================

async def _ejecutar_buscar_web(args: dict[str, Any]) -> str:
    """Realiza investigación acotada mediante proveedores configurados."""
    consulta = str(args.get("consulta", "")).strip()[:500]
    if len(consulta) < 2:
        return json.dumps({"ok": False, "error": "Consulta inválida"}, ensure_ascii=False)
    try:
        from api.services.research import ResearchQuery, ResearchScope, TimeWindow, create_research_engine
        scope = {"news": ResearchScope.NEWS, "web": ResearchScope.WEB,
                 "history": ResearchScope.HISTORY}[args.get("alcance", "news")]
        result = await create_research_engine(enable_rss_fallback=scope == ResearchScope.NEWS).investigate(ResearchQuery(
            text=consulta, original_text=consulta, scope=scope,
            limit=max(1, min(int(args.get("limite", 5)), 10)),
            languages=list(dict.fromkeys([args.get("idioma", "es"), "es", "en"])),
            time_window=TimeWindow.ANY,
        ))
        tavily_reports = [report for report in result.providers if report.provider.lower() == "tavily"]
        for report in tavily_reports:
            logger.info("research provider=Tavily state=%s documents=%d",
                        report.state.value, int(report.retrieved_count or 0))
        if not tavily_reports:
            logger.info("research provider=Tavily state=not_reported documents=0")
        retrieved = {}
        if scope == ResearchScope.HISTORY:
            import httpx
            import asyncio
            from api.services.factcheck import _recuperar_documento
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
                selected = result.documents[:3]
                originals = await asyncio.gather(*[_recuperar_documento(item, client) for item in selected])
                retrieved = {item.url: {"texto_original": text[:2200], "tipo": kind, "recuperado": bool(text)}
                             for item, (text, kind) in zip(selected, originals)}
        payload = {
            "ok": True,
            "resultados_count": len(result.documents[:5]),
            "resultados": [{"titulo": item.title, "fuente": item.source_name,
                            "url": item.url, "fecha_publicacion": item.published_at.isoformat() if item.published_at else None,
                            "fecha_acontecimiento": item.event_at.isoformat() if item.event_at else None,
                            "resumen": item.snippet[:1000], "idioma": item.language,
                            "documento": retrieved.get(item.url)}
                           for item in result.documents[:5]],
            "proveedores": [{"nombre": report.provider, "estado": report.state.value,
                             "usage": report.usage} for report in result.providers],
            "creditos_reportados": result.total_credits,
            "limitaciones": result.limitations + ["Los fragmentos del buscador son pistas, no citas documentales comprobadas."],
        }
        logger.info("research tool completed results=%d tavily_state=%s tavily_documents=%d",
                    payload["resultados_count"],
                    tavily_reports[0].state.value if tavily_reports else "not_reported",
                    int(tavily_reports[0].retrieved_count or 0) if tavily_reports else 0)
        return json.dumps(payload, ensure_ascii=False)
    except Exception as exc:
        logger.warning("research tool failed fase=buscar_web tipo=%s categoria=%s",
                       type(exc).__name__, _categoria_error_proveedor(exc))
        return json.dumps({"ok": False, "error": "No fue posible completar la investigación"}, ensure_ascii=False)

async def _ejecutar_consultar_noticias(args: dict[str, Any]) -> str:
    """
    Ejecuta la herramienta de consulta de noticias.

    Incluye metadatos de antigüedad para ayudar al modelo
    a priorizar noticias recientes y mostrar fechas correctamente.
    """
    accion = args.get("accion", "live")
    categoria = args.get("categoria")
    palabras_clave = args.get("palabras_clave")
    limite = args.get("limite", 10)

    from api.services.news import obtener_noticias, buscar_noticias, obtener_categorias

    try:
        if accion == "categories":
            categorias = obtener_categorias()
            return json.dumps(
                {"ok": True, "categorias": categorias}, ensure_ascii=False
            )

        if accion == "search":
            if not palabras_clave:
                return json.dumps(
                    {"ok": False, "error": "Se requieren palabras_clave para buscar"},
                    ensure_ascii=False,
                )
            resultados = await buscar_noticias(
                query=palabras_clave, limite=limite
            )
        else:  # live
            resultados = await obtener_noticias(
                limite=limite, topic=categoria, region=None
            )

        # --- Metadatos de antigüedad para priorizar últimas 24h ---
        ahora = datetime.now(timezone.utc)
        noticias_con_edad = []
        for n in resultados:
            noticia_con_edad = dict(n)
            if n.get("fecha_publicacion"):
                try:
                    fecha_dt = datetime.fromisoformat(n["fecha_publicacion"])
                    # Si no tiene zona horaria, asumir UTC
                    if fecha_dt.tzinfo is None:
                        fecha_dt = fecha_dt.replace(tzinfo=timezone.utc)
                    edad_horas = (ahora - fecha_dt).total_seconds() / 3600
                    noticia_con_edad["antiguedad_horas"] = round(edad_horas, 1)
                    noticia_con_edad["es_ultimas_24h"] = edad_horas <= 24
                except (ValueError, TypeError):
                    noticia_con_edad["antiguedad_horas"] = None
                    noticia_con_edad["es_ultimas_24h"] = False
            else:
                noticia_con_edad["antiguedad_horas"] = None
                noticia_con_edad["es_ultimas_24h"] = False
            noticias_con_edad.append(noticia_con_edad)

        # Separar últimas 24h del resto
        ultimas_24h = [n for n in noticias_con_edad if n.get("es_ultimas_24h")]
        mas_antiguas = [n for n in noticias_con_edad if not n.get("es_ultimas_24h")]

        # Calcular antigüedad de las más antiguas si hay
        edad_max = None
        if mas_antiguas and mas_antiguas[0].get("antiguedad_horas") is not None:
            edades = [
                n["antiguedad_horas"]
                for n in mas_antiguas
                if n["antiguedad_horas"] is not None
            ]
            if edades:
                edad_max = max(edades)

        return json.dumps({
            "ok": True,
            "total": len(resultados),
            "total_ultimas_24h": len(ultimas_24h),
            "noticias": noticias_con_edad,
            "nota_antiguedad": (
                f"Solo {len(ultimas_24h)} de {len(resultados)} noticias son de "
                f"las últimas 24 horas. La más antigua tiene ~{int(edad_max)} horas "
                f"de antigüedad."
                if edad_max is not None and len(ultimas_24h) < min(3, len(resultados))
                else None
            ),
        }, ensure_ascii=False)
    except Exception:
        return json.dumps(
            {"ok": False, "error": "No se pudo completar la operación."}, ensure_ascii=False
        )


async def _ejecutar_consultar_filosofia(args: dict[str, Any]) -> str:
    """
    Ejecuta la herramienta de consulta de filosofía.
    """
    autor = args.get("autor")
    escuela = args.get("escuela")
    tema = args.get("tema")
    limite = args.get("limite", 5)

    from api.services.philosophy import buscar_citas

    try:
        resultados = buscar_citas(
            autor=autor, escuela=escuela, tema=tema, limite=limite
        )
        return json.dumps(
            {"ok": True, "total": len(resultados), "citas": resultados},
            ensure_ascii=False,
        )
    except Exception:
        return json.dumps(
            {"ok": False, "error": "No se pudo completar la operación."}, ensure_ascii=False
        )


async def _ejecutar_verificar_noticia(args: dict[str, Any], usuario_id: str | None = None) -> str:
    """
    Ejecuta la herramienta de verificación de noticias (fact-checking).
    """
    texto = args.get("texto", "")
    url = args.get("url")

    from api.services.factcheck import verificar_noticia as verificar

    try:
        resultado = await verificar(texto=texto, url=url, usuario_id=usuario_id)
        return resultado.model_dump_json()
    except Exception:
        return json.dumps(
            {"ok": False, "error": "No se pudo completar la operación."}, ensure_ascii=False
        )


async def _ejecutar_consultar_guardados(args: dict[str, Any], usuario_id: str = "") -> str:
    """
    Ejecuta la herramienta de consulta de guardados.
    """
    if "usuario_id" in args:
        return json.dumps({"ok": False, "error": "Argumentos no autorizados."}, ensure_ascii=False)
    if not usuario_id:
        return json.dumps({"ok": False, "error": "No autorizado."}, ensure_ascii=False)
    tipo = args.get("tipo")
    categoria = args.get("categoria")
    limite = args.get("limite", 20)

    from api.services.saved import listar_guardados

    try:
        resultados = listar_guardados(
            usuario_id=usuario_id,
            tipo=tipo,
            categoria=categoria,
            limite=limite,
        )
        return json.dumps(
            {"ok": True, "total": len(resultados), "items": resultados},
            ensure_ascii=False,
        )
    except Exception:
        return json.dumps(
            {"ok": False, "error": "No se pudo completar la operación."}, ensure_ascii=False
        )


async def _ejecutar_consultar_alertas(args: dict[str, Any], usuario_id: str = "") -> str:
    """
    Ejecuta la herramienta de consulta de alertas.
    """
    if "usuario_id" in args:
        return json.dumps({"ok": False, "error": "Argumentos no autorizados."}, ensure_ascii=False)
    if not usuario_id:
        return json.dumps({"ok": False, "error": "No autorizado."}, ensure_ascii=False)

    from api.services.alerts import listar_alertas

    try:
        resultados = listar_alertas(usuario_id=usuario_id)
        return json.dumps(
            {"ok": True, "total": len(resultados), "alertas": resultados},
            ensure_ascii=False,
        )
    except Exception:
        return json.dumps(
            {"ok": False, "error": "No se pudo completar la operación."}, ensure_ascii=False
        )


# =============================================================================
# Sistema de memoria contextual y logging
# =============================================================================

# Memoria de conversación en memoria (por sesión)
_conversation_memory: dict[str, list[dict]] = {}


def _obtener_historial(session_id: str) -> list[dict]:
    """
    Obtiene el historial de mensajes para una sesión.

    Args:
        session_id: Identificador único de la sesión.

    Returns:
        list[dict]: Lista de mensajes del historial.
    """
    if session_id not in _conversation_memory:
        _conversation_memory[session_id] = []
    # Mantener solo los últimos 20 intercambios para no exceder el contexto
    return _conversation_memory[session_id][-40:]  # 20 mensajes de ida+vuelta


def _agregar_al_historial(session_id: str, mensaje: dict) -> None:
    """
    Agrega un mensaje al historial de la sesión.

    Args:
        session_id: Identificador único de la sesión.
        mensaje: Mensaje a agregar (con role y content).
    """
    if session_id not in _conversation_memory:
        _conversation_memory[session_id] = []
    _conversation_memory[session_id].append(mensaje)
    _conversation_memory[session_id] = _conversation_memory[session_id][-40:]


def _registrar_en_log(
    session_id: str,
    user_message: str,
    agent_response: str,
    iterations: int,
    tools_used: list[str],
    model: str = DEFAULT_GEMINI_MODEL,
) -> None:
    """
    Registra una interacción completa en el archivo CSV de log.

    El archivo se crea con cabecera si no existe.
    Escritura en modo append-only (se agrega al final).

    Args:
        session_id: Identificador de la sesión.
        user_message: Mensaje original del usuario.
        agent_response: Respuesta final del agente.
        iterations: Número de iteraciones realizadas.
        tools_used: Lista de herramientas utilizadas.
    """
    os.makedirs(os.path.dirname(RUTA_LOG), exist_ok=True)

    escribir_cabecera = not os.path.exists(RUTA_LOG)

    try:
        with open(RUTA_LOG, mode="a", encoding="utf-8", newline="") as f:
            escritor = csv.DictWriter(f, fieldnames=CAMPOS_LOG)
            if escribir_cabecera:
                escritor.writeheader()
            escritor.writerow({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "session_id": session_id,
                "user_message": _sanitizar_csv(sanitizar_resultado_herramienta(user_message)[:500]),
                "agent_response": _sanitizar_csv(sanitizar_resultado_herramienta(agent_response)[:2000]),
                "iterations": str(iterations),
                "tools_used": "; ".join(tools_used),
                "model": model,
            })
    except (OSError, csv.Error) as e:
        # No interrumpir el flujo si falla el logging
        print(f"[WARNING] Error al escribir log: {e}")


# =============================================================================
# Núcleo del Agent Loop
# =============================================================================

def _obtener_tool_definitions() -> list[dict]:
    """
    Obtiene las definiciones de herramientas en formato OpenAI-compatible.

    Returns:
        list[dict]: Lista de definiciones de herramientas.
    """
    registro = _cargar_herramientas()
    return [r["definicion"] for r in registro.values()]


async def gemini_agent(
    user_message: str,
    session_id: str = "default",
    usuario_id: str | None = None,
) -> dict[str, Any]:
    """
    Procesa un mensaje del usuario a través del Agent Loop.

    El agente:
      1. Construye el contexto con historial de la sesión
    2. Envía el mensaje a Gemini con las herramientas disponibles
    3. Si Gemini solicita ejecutar herramientas, las ejecuta y continúa
    4. Repite hasta que Gemini da una respuesta final o se alcanza MAX_ITERACIONES
      5. Registra la interacción en conversation_log.csv

    Args:
        user_message: Mensaje del usuario.
        session_id: Identificador de la sesión (para memoria contextual).

    Returns:
        dict: {
            "response": str,        # Respuesta final del agente
            "iterations": int,       # Número de iteraciones realizadas
            "tools_used": list[str], # Herramientas utilizadas
            "session_id": str,       # ID de sesión
        }
    """
    import openai

    # =========================================================================
    # CAPA DE SEGURIDAD: Validar mensaje del usuario
    # =========================================================================
    validacion = validar_mensaje(mensaje=user_message, session_id=session_id)
    if not validacion["permitido"]:
        _agregar_al_historial(session_id, {"role": "user", "content": user_message})
        _agregar_al_historial(session_id, {
            "role": "assistant",
            "content": validacion["respuesta_rechazo"],
        })
        _registrar_en_log(
            session_id, user_message,
            validacion["respuesta_rechazo"], 0, [],
        )
        return {
            "response": validacion["respuesta_rechazo"],
            "iterations": 0,
            "tools_used": [],
            "session_id": session_id,
            "model": "",
            "provider": "",
        }

    # =========================================================================

    from api.services.llm_providers import make_gemini_client
    active_client = make_gemini_client(openai.OpenAI)
    active_model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    active_provider = "gemini"

    tools = _obtener_tool_definitions()
    # Do not let untrusted search/document results activate private-data tools.
    # A private-data turn cannot use external retrieval tools.
    private_names = {"consultar_guardados", "consultar_alertas"}
    import re
    private_intent = bool(usuario_id and re.search(
        r"\bmis\s+(noticias\s+guardadas|guardados|alertas|reflexiones)\b", user_message, re.I))
    if private_intent:
        tools = [t for t in tools if t["function"]["name"] in private_names]
    else:
        tools = [t for t in tools if t["function"]["name"] not in private_names]
    permitted_turn_tools = {t["function"]["name"] for t in tools}
    historial = [] if private_intent else _obtener_historial(session_id)

    # Construir mensajes
    system = obtener_system_prompt_seguro()

    messages: list[dict] = [{"role": "system", "content": system}]

    # Agregar historial reciente
    # Keep a rolling context budget; tool outputs are not stored in history.
    for msg in historial[-8:]:
        messages.append({"role": msg["role"], "content": msg["content"][:2500]})

    # Agregar mensaje actual del usuario
    messages.append({"role": "user", "content": user_message})

    iterations = 0
    tools_used: list[str] = []
    final_response = ""

    # Control de herramientas llamadas para evitar duplicados
    # Guarda (nombre_herramienta, args_json) → resultado
    _tool_call_cache: dict[str, str] = {}
    executed_calls = 0

    # Agent Loop
    while iterations < MAX_ITERACIONES:
        iterations += 1

        try:
            respuesta = await asyncio.to_thread(active_client.chat.completions.create,
                model=active_model,
                messages=messages,
                tools=tools if tools else None,
                tool_choice="auto" if tools else None,
                max_tokens=1024,
                temperature=0.7,
            )
        except Exception as exc:
            final_response = _registrar_fallo_proveedor(exc, proveedor="gemini", fase="agent_loop", iteracion=iterations)
            break

        msg = respuesta.choices[0].message

        # Si Gemini solicita herramientas
        if msg.tool_calls:
            # Agregar llamada de herramienta en el formato compatible normalizado.
            messages.append(_mensaje_asistente_herramientas(msg))

            for tool_call in msg.tool_calls:
                func_name = tool_call.function.name
                try:
                    func_args = json.loads(tool_call.function.arguments)
                except (json.JSONDecodeError, TypeError):
                    func_args = None

                # =============================================================
                # CONTROL DE LLAMADAS DUPLICADAS: si ya llamamos esta
                # herramienta con los mismos argumentos, devolvemos el
                # mismo resultado en lugar de ejecutarla de nuevo.
                # Esto evita que el modelo itere sin progreso llamando
                # repetidamente a la misma herramienta.
                # =============================================================
                cache_key = f"{func_name}:{json.dumps(func_args, sort_keys=True)}"
                if cache_key in _tool_call_cache:
                    resultado = _tool_call_cache[cache_key]
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": resultado,
                    })
                    continue
                # =============================================================

                # =============================================================
                # VALIDACIÓN DE SEGURIDAD: herramienta autorizada
                # =============================================================
                validacion_tool = validar_herramienta(func_name, func_args)
                if func_name not in permitted_turn_tools:
                    validacion_tool = {"permitido": False, "motivo": "Herramienta no habilitada para este turno"}
                if executed_calls >= 8:
                    validacion_tool = {"permitido": False, "motivo": "Límite de herramientas por turno"}
                if not validacion_tool["permitido"]:
                    _registrar_evento_seguridad(
                        "herramienta_no_autorizada", session_id,
                        f"{func_name}({func_args})",
                        severity="critical",
                        details=validacion_tool["motivo"],
                    )
                    resultado = json.dumps({
                        "ok": False,
                        "error": f"Herramienta o argumentos no autorizados: {validacion_tool['motivo']}",
                    }, ensure_ascii=False)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": resultado,
                    })
                    continue
                # =============================================================

                executed_calls += 1
                if func_name not in tools_used:
                    tools_used.append(func_name)

                # Ejecutar la herramienta
                registro = _cargar_herramientas()
                tool_info = registro.get(func_name)

                if tool_info and tool_info["ejecutor"]:
                    try:
                        if func_name in {"consultar_guardados", "consultar_alertas"}:
                            if not usuario_id or "usuario_id" in func_args:
                                resultado = json.dumps({"ok": False, "error": "No autorizado."}, ensure_ascii=False)
                            else:
                                resultado = await tool_info["ejecutor"](func_args, usuario_id)
                        elif func_name == "verificar_noticia":
                            resultado = await tool_info["ejecutor"](func_args, usuario_id)
                        else:
                            resultado = await tool_info["ejecutor"](func_args)
                    except Exception:
                        resultado = json.dumps(
                            {"ok": False, "error": "No se pudo completar la operación."},
                            ensure_ascii=False,
                        )
                else:
                    resultado = json.dumps(
                        {"ok": False, "error": f"Herramienta '{func_name}' no encontrada"},
                        ensure_ascii=False,
                    )

                # =============================================================
                # SANITIZAR resultado de herramienta externa (no confiable)
                # =============================================================
                resultado = sanitizar_resultado_herramienta(resultado)
                # =============================================================

                # Guardar en caché de dedup
                _tool_call_cache[cache_key] = resultado

                # Agregar el resultado de la herramienta al contexto
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": resultado,
                })

            # Continuar el loop para que Gemini procese los resultados
            continue

        # Si Gemini da una respuesta textual final
        final_response = msg.content or ""
        break

    # Si se alcanzó el máximo sin respuesta final
    if not final_response:
        # Construir un mensaje útil con lo que sí se obtuvo
        herramientas_usadas = set()
        datos_obtenidos = []
        for tool_call_key, _ in _tool_call_cache.items():
            tool_name = tool_call_key.split(":")[0]
            herramientas_usadas.add(tool_name)

        if herramientas_usadas:
            partial_info = ""
            for cached_key, cached_result in _tool_call_cache.items():
                try:
                    data = json.loads(cached_result)
                    if data.get("ok") and data.get("noticias"):
                        total = len(data["noticias"])
                        partial_info += (
                            f"\n  - {total} noticias encontradas."
                        )
                    elif data.get("ok") and data.get("citas"):
                        total = len(data["citas"])
                        partial_info += (
                            f"\n  - {total} citas filosóficas encontradas."
                        )
                except (json.JSONDecodeError, TypeError):
                    pass

            final_response = (
                "He consultado las herramientas disponibles pero he agotado "
                "el número máximo de iteraciones sin poder generar mi análisis "
                f"completo.{partial_info}\n\n"
                "¿Te parece bien si reformulo tu pregunta o pruebas con "
                "términos más específicos?"
            )
        else:
            final_response = (
                "Lo siento, he agotado el número máximo de iteraciones "
                "sin poder procesar tu solicitud. ¿Puedes reformularla?"
            )

    final_response = validar_respuesta(final_response)

    # Guardar en memoria de conversación
    if not private_intent:
        _agregar_al_historial(session_id, {"role": "user", "content": user_message})
        _agregar_al_historial(session_id, {"role": "assistant", "content": final_response})

    # =========================================================================
    # VALIDAR respuesta final
    # =========================================================================
    final_response = validar_respuesta(final_response)
    # =========================================================================

    # Registrar en CSV
    _registrar_en_log(session_id, user_message, final_response, iterations, tools_used,
                      model=f"{active_provider}/{active_model}")

    return {
        "response": final_response,
        "iterations": iterations,
        "tools_used": tools_used,
        "model": active_model,
        "provider": active_provider,
        "session_id": session_id,
    }


# Backward-compatible import name for integrations during the provider switch.
# It delegates exclusively to Gemini; no Groq client is instantiated.
groq_agent = gemini_agent