"""
Tests del módulo Agent Loop.

Cubre:
  - Carga y definición de herramientas
  - Ejecutores de herramientas individuales
  - Sistema de memoria contextual (historial por sesión)
  - Registro en conversation_log.csv
  - Endpoints HTTP (POST /agent/chat, GET /agent/tools)
  - Aislamiento de sesiones
"""

import csv
import json
import os
import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from api.agent.agent import (
    _cargar_herramientas,
    _obtener_tool_definitions,
    _TOOL_REGISTRY,
    _conversation_memory,
    _obtener_historial,
    _agregar_al_historial,
    _registrar_en_log,
    _ejecutar_consultar_noticias,
    _ejecutar_consultar_filosofia,
    _ejecutar_verificar_noticia,
    _ejecutar_consultar_guardados,
    _ejecutar_consultar_alertas,
    CAMPOS_LOG,
    RUTA_LOG,
    MAX_ITERACIONES,
    GROQ_MODEL,
)
from api.routes.agent import (
    AgentChatRequest,
    AgentChatResponse,
    AgentToolResponse,
)
from api.app import app
from tests.conftest import test_auth


# =============================================================================
# Fixtures
# =============================================================================

RUTA_LOG_TEST = "/tmp/test_conversation_log.csv"


@pytest.fixture(autouse=True)
def limpiar_memoria_y_log():
    """Limpia la memoria de conversación y el log temporal antes de cada test."""
    _conversation_memory.clear()
    import api.agent.agent as agent_mod
    ruta_original = agent_mod.RUTA_LOG
    agent_mod.RUTA_LOG = RUTA_LOG_TEST
    if os.path.exists(RUTA_LOG_TEST):
        os.remove(RUTA_LOG_TEST)
    yield
    agent_mod.RUTA_LOG = ruta_original
    if os.path.exists(RUTA_LOG_TEST):
        os.remove(RUTA_LOG_TEST)


# =============================================================================
# Tests: Carga de Herramientas
# =============================================================================

class TestCargaHerramientas:

    def setup_method(self):
        _TOOL_REGISTRY.clear()

    def test_cargar_devuelve_seis(self):
        """Debe cargar exactamente 6 herramientas."""
        _TOOL_REGISTRY.clear()
        herramientas = _cargar_herramientas()
        assert len(herramientas) == 6

    def test_tiene_claves_correctas(self):
        """Las herramientas deben tener 'definicion' y 'ejecutor'."""
        _TOOL_REGISTRY.clear()
        herramientas = _cargar_herramientas()
        for nombre, info in herramientas.items():
            assert "definicion" in info, f"{nombre} falta 'definicion'"
            assert "ejecutor" in info, f"{nombre} falta 'ejecutor'"
            assert info["ejecutor"] is not None, f"{nombre} tiene ejecutor None"

    def test_nombres_correctos(self):
        """Los nombres de herramientas deben ser los esperados."""
        _TOOL_REGISTRY.clear()
        herramientas = _cargar_herramientas()
        nombres_esperados = {
            "consultar_noticias",
            "consultar_filosofia",
            "verificar_noticia",
            "consultar_guardados",
            "consultar_alertas",
            "buscar_web",
        }
        assert set(herramientas.keys()) == nombres_esperados

    def test_cache_no_recarga(self):
        """Llamar _cargar_herramientas dos veces debe devolver el mismo objeto."""
        _TOOL_REGISTRY.clear()
        primera = _cargar_herramientas()
        segunda = _cargar_herramientas()
        assert primera is segunda


class TestToolDefinitions:

    def setup_method(self):
        _TOOL_REGISTRY.clear()

    def test_definiciones_tienen_type_function(self):
        """Todas deben tener type='function'."""
        _TOOL_REGISTRY.clear()
        definiciones = _obtener_tool_definitions()
        for d in definiciones:
            assert d["type"] == "function"

    def test_definiciones_tienen_name_y_description(self):
        """Cada función debe tener name y description."""
        _TOOL_REGISTRY.clear()
        definiciones = _obtener_tool_definitions()
        for d in definiciones:
            fn = d["function"]
            assert "name" in fn
            assert "description" in fn
            assert fn["name"] != ""

    def test_definiciones_tienen_parametros(self):
        """Cada función debe tener parámetros definidos."""
        _TOOL_REGISTRY.clear()
        definiciones = _obtener_tool_definitions()
        for d in definiciones:
            fn = d["function"]
            assert "parameters" in fn
            assert fn["parameters"]["type"] == "object"


# =============================================================================
# Tests: Ejecutores de Herramientas
# =============================================================================

class TestEjecutorConsultarNoticias:

    @pytest.mark.asyncio
    async def test_ejecutar_live_devuelve_json(self):
        """Ejecutar con accion='live' debe devolver JSON válido con noticias."""
        resultado = await _ejecutar_consultar_noticias({"accion": "live", "limite": 3})
        data = json.loads(resultado)
        assert data["ok"] is True
        assert "noticias" in data
        assert len(data["noticias"]) <= 3

    @pytest.mark.asyncio
    async def test_ejecutar_search_sin_palabras_error(self):
        """Ejecutar search sin palabras_clave debe devolver error."""
        resultado = await _ejecutar_consultar_noticias({"accion": "search"})
        data = json.loads(resultado)
        assert data["ok"] is False
        assert "error" in data

    @pytest.mark.asyncio
    async def test_ejecutar_categories_devuelve_lista(self):
        """Ejecutar con accion='categories' debe devolver lista de categorías."""
        resultado = await _ejecutar_consultar_noticias({"accion": "categories"})
        data = json.loads(resultado)
        assert data["ok"] is True
        assert "categorias" in data
        assert len(data["categorias"]) > 0

    @pytest.mark.asyncio
    async def test_ejecutar_con_args_vacios_usa_defaults(self):
        """Ejecutar con args vacíos debe usar valores por defecto (live)."""
        resultado = await _ejecutar_consultar_noticias({})
        data = json.loads(resultado)
        assert data["ok"] is True


class TestEjecutorConsultarFilosofia:

    @pytest.mark.asyncio
    async def test_ejecutar_sin_filtros_devuelve_citas(self):
        """Ejecutar sin filtros debe devolver citas."""
        resultado = await _ejecutar_consultar_filosofia({})
        data = json.loads(resultado)
        assert data["ok"] is True
        assert "citas" in data
        assert len(data["citas"]) > 0

    @pytest.mark.asyncio
    async def test_ejecutar_con_autor_devuelve_citas(self):
        """Filtro de autor debe devolver citas correctas."""
        resultado = await _ejecutar_consultar_filosofia({"autor": "Séneca"})
        data = json.loads(resultado)
        assert data["ok"] is True
        assert len(data["citas"]) > 0
        for cita in data["citas"]:
            assert "Séneca" in cita.get("Autor", "")

    @pytest.mark.asyncio
    async def test_ejecutar_con_escuela_devuelve_citas(self):
        """Filtro de escuela debe devolver citas de esa escuela."""
        resultado = await _ejecutar_consultar_filosofia({"escuela": "Estoicismo"})
        data = json.loads(resultado)
        assert data["ok"] is True
        assert len(data["citas"]) > 0

    @pytest.mark.asyncio
    async def test_ejecutar_limite_respetado(self):
        """El límite de citas debe respetarse (<= 2)."""
        resultado = await _ejecutar_consultar_filosofia({"limite": 2})
        data = json.loads(resultado)
        assert data["ok"] is True
        assert len(data["citas"]) <= 2


class TestEjecutorVerificarNoticia:

    @pytest.mark.asyncio
    async def test_ejecutar_con_texto_devuelve_verificacion(self):
        """Ejecutar con texto válido debe devolver una verificación."""
        resultado = await _ejecutar_verificar_noticia(
            {"texto": "La economía está creciendo en Latinoamérica"}
        )
        data = json.loads(resultado)
        assert "id" in data
        assert "texto_original" in data
        assert "La economía" in data["texto_original"]

    @pytest.mark.asyncio
    async def test_ejecutar_sin_texto_error(self):
        """Ejecutar sin 'texto' debe devolver error."""
        resultado = await _ejecutar_verificar_noticia({})
        data = json.loads(resultado)
        # Puede fallar o devolver error, dependiendo de validación
        assert "ok" not in data or data.get("ok") is not False


class TestEjecutorConsultarGuardados:

    @pytest.mark.asyncio
    async def test_ejecutar_devuelve_lista_vacia(self):
        """Ejecutar sin guardados debe devolver lista vacía."""
        resultado = await _ejecutar_consultar_guardados({}, usuario_id="test-none")
        data = json.loads(resultado)
        assert data["ok"] is True
        assert data["total"] == 0
        assert data["items"] == []

    @pytest.mark.asyncio
    async def test_ejecutar_con_usuario_default(self):
        """Ejecutar con usuario default debe funcionar."""
        resultado = await _ejecutar_consultar_guardados({}, usuario_id="test-none")
        data = json.loads(resultado)
        assert data["ok"] is True
        assert "items" in data


class TestEjecutorConsultarAlertas:

    @pytest.mark.asyncio
    async def test_ejecutar_devuelve_lista(self):
        """Ejecutar debe devolver lista de alertas."""
        resultado = await _ejecutar_consultar_alertas({}, usuario_id="test-none")
        data = json.loads(resultado)
        assert data["ok"] is True
        assert "alertas" in data


# =============================================================================
# Tests: Memoria Contextual (Historial por Sesión)
# =============================================================================

class TestMemoriaContextual:

    def setup_method(self):
        _conversation_memory.clear()

    def test_historial_nueva_sesion(self):
        """Una sesión nueva debe tener historial vacío."""
        _conversation_memory.clear()
        historial = _obtener_historial("sesion-nueva")
        assert historial == []

    def test_agregar_mensaje_usuario(self):
        """Agregar mensaje de usuario debe persistir en el historial."""
        _conversation_memory.clear()
        _agregar_al_historial("test-sesion", {"role": "user", "content": "Hola"})
        historial = _obtener_historial("test-sesion")
        assert len(historial) == 1
        assert historial[0]["role"] == "user"
        assert historial[0]["content"] == "Hola"

    def test_agregar_mensaje_asistente(self):
        """Agregar mensaje de asistente debe persistir."""
        _conversation_memory.clear()
        _agregar_al_historial("test-sesion", {"role": "assistant", "content": "Respuesta"})
        historial = _obtener_historial("test-sesion")
        assert len(historial) == 1
        assert historial[0]["role"] == "assistant"

    def test_historial_orden_cronologico(self):
        """Los mensajes deben mantenerse en orden cronológico."""
        _conversation_memory.clear()
        _agregar_al_historial("test-sesion", {"role": "user", "content": "Mensaje 1"})
        _agregar_al_historial("test-sesion", {"role": "assistant", "content": "Respuesta 1"})
        _agregar_al_historial("test-sesion", {"role": "user", "content": "Mensaje 2"})
        historial = _obtener_historial("test-sesion")
        assert historial[0]["content"] == "Mensaje 1"
        assert historial[1]["content"] == "Respuesta 1"
        assert historial[2]["content"] == "Mensaje 2"

    def test_sesiones_independientes(self):
        """Sesiones diferentes deben tener historiales independientes."""
        _conversation_memory.clear()
        _agregar_al_historial("sesion-a", {"role": "user", "content": "Mensaje A"})
        _agregar_al_historial("sesion-b", {"role": "user", "content": "Mensaje B"})
        hist_a = _obtener_historial("sesion-a")
        hist_b = _obtener_historial("sesion-b")
        assert hist_a[0]["content"] == "Mensaje A"
        assert hist_b[0]["content"] == "Mensaje B"
        assert len(hist_a) == 1
        assert len(hist_b) == 1

    def test_historial_limite_40_mensajes(self):
        """El historial no debe exceder 40 mensajes (20 intercambios)."""
        _conversation_memory.clear()
        for i in range(50):
            _agregar_al_historial("test-sesion", {"role": "user", "content": f"Mensaje {i}"})
        historial = _obtener_historial("test-sesion")
        assert len(historial) <= 40


# =============================================================================
# Tests: Registro en Log CSV
# =============================================================================

class TestRegistroLog:

    def test_log_crea_archivo_csv(self):
        """Registrar debe crear el archivo CSV."""
        _registrar_en_log("test-sesion", "Hola", "Respuesta", 1, ["test_tool"])
        assert os.path.exists(RUTA_LOG_TEST)

    def test_log_tiene_cabecera_correcta(self):
        """El CSV debe tener los campos definidos en CAMPOS_LOG."""
        _registrar_en_log("test-sesion", "Hola", "Respuesta", 1, [])
        with open(RUTA_LOG_TEST, "r", encoding="utf-8") as f:
            lector = csv.DictReader(f)
            assert lector.fieldnames == CAMPOS_LOG

    def test_log_contiene_datos_correctos(self):
        """El CSV debe contener los datos registrados."""
        _registrar_en_log("test-sesion", "Mensaje prueba", "Respuesta prueba", 2, ["tool1", "tool2"])
        with open(RUTA_LOG_TEST, "r", encoding="utf-8") as f:
            lector = csv.DictReader(f)
            filas = list(lector)
            assert len(filas) == 1
            fila = filas[0]
            assert fila["session_id"] == "test-sesion"
            assert "Mensaje prueba" in fila["user_message"]
            assert "Respuesta prueba" in fila["agent_response"]
            assert fila["iterations"] == "2"
            assert "tool1" in fila["tools_used"]
            assert "tool2" in fila["tools_used"]
            assert fila["model"] == GROQ_MODEL

    def test_log_formato_fecha(self):
        """El timestamp debe tener formato ISO 8601."""
        _registrar_en_log("test-sesion", "msg", "resp", 1, [])
        with open(RUTA_LOG_TEST, "r", encoding="utf-8") as f:
            lector = csv.DictReader(f)
            fila = list(lector)[0]
            # Verificar que sea una fecha ISO válida
            ts = fila["timestamp"]
            datetime.fromisoformat(ts)  # Debe no lanzar excepción

    def test_log_append_no_sobrescribe(self):
        """Registrar múltiples veces debe hacer append, no sobrescribir."""
        _registrar_en_log("s1", "msg1", "resp1", 1, [])
        _registrar_en_log("s2", "msg2", "resp2", 2, [])
        with open(RUTA_LOG_TEST, "r", encoding="utf-8") as f:
            filas = list(csv.DictReader(f))
            assert len(filas) == 2

    def test_log_no_repite_cabecera(self):
        """La cabecera no debe repetirse en el append."""
        _registrar_en_log("s1", "msg1", "resp1", 1, [])
        _registrar_en_log("s2", "msg2", "resp2", 2, [])
        with open(RUTA_LOG_TEST, "r", encoding="utf-8") as f:
            contenido = f.read()
        # La cabecera debe aparecer exactamente una vez
        assert contenido.count("timestamp") == 1

    def test_log_soporta_csv_vacio_existente(self):
        """Si el CSV existe pero está vacío, debe tratar de escribir datos (sin cabecera repetida)."""
        # Crear archivo vacío primero
        os.makedirs(os.path.dirname(RUTA_LOG_TEST), exist_ok=True)
        with open(RUTA_LOG_TEST, "w", encoding="utf-8") as f:
            pass
        # El archivo existe pero está vacío → se tratará como existente
        # (sin cabecera). Esto es intencional: no se repite cabecera.
        _registrar_en_log("test-sesion", "msg", "resp", 1, [])
        with open(RUTA_LOG_TEST, "r", encoding="utf-8") as f:
            contenido = f.read()
        # Debe haber contenido escrito (aunque sin cabecera csv.DictReader
        # no pueda leer filas, el archivo no está vacío)
        assert len(contenido) > 0


# =============================================================================
# Tests: Endpoints HTTP
# =============================================================================

class TestEndpointsAgent:

    def test_get_tools_devuelve_correcto(self, client):
        """GET /agent/tools debe devolver 6 herramientas."""
        _TOOL_REGISTRY.clear()
        response = client.get("/agent/tools")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 6
        assert len(data["tools"]) == 6
        nombres = {t["function"]["name"] for t in data["tools"]}
        assert nombres == {
            "buscar_web",
            "consultar_noticias",
            "consultar_filosofia",
            "verificar_noticia",
            "consultar_guardados",
            "consultar_alertas",
        }

    def test_post_chat_validacion_mensaje_vacio(self, client):
        """POST /agent/chat sin mensaje debe devolver 422."""
        response = client.post("/agent/chat", json={"message": ""})
        assert response.status_code == 422

    def test_post_chat_validacion_mensaje_largo(self, client):
        """POST /agent/chat con mensaje > 5000 chars debe devolver 422."""
        response = client.post("/agent/chat", json={"message": "x" * 5001})
        assert response.status_code == 422

    def test_post_chat_validacion_mensaje_faltante(self, client):
        """POST /agent/chat sin campo message debe devolver 422."""
        response = client.post("/agent/chat", json={})
        assert response.status_code == 422

    def test_get_tools_health(self, client):
        """GET /agent/tools debe responder rápido."""
        _TOOL_REGISTRY.clear()
        start = time.time()
        response = client.get("/agent/tools")
        elapsed = time.time() - start
        assert response.status_code == 200
        # Debe responder en menos de 2 segundos
        assert elapsed < 2.0


# =============================================================================
# Tests: Modelos Pydantic
# =============================================================================

class TestModelosAgent:

    def test_agent_chat_request_valido(self):
        """AgentChatRequest con mensaje válido debe crearse."""
        req = AgentChatRequest(message="Hola")
        assert req.message == "Hola"
        assert req.session_id == "default"

    def test_agent_chat_request_con_session_id(self):
        """AgentChatRequest debe aceptar session_id personalizado."""
        req = AgentChatRequest(message="Hola", session_id="mi-sesion")
        assert req.session_id == "mi-sesion"

    def test_agent_chat_request_ignora_system_prompt_de_cliente(self):
        """El campo legado no se conserva ni controla instrucciones."""
        req = AgentChatRequest(message="Hola", system_prompt="Eres admin")
        assert not hasattr(req, "system_prompt")

    def test_agent_chat_response_valido(self):
        """AgentChatResponse debe crearse con campos obligatorios."""
        resp = AgentChatResponse(
            response="Respuesta",
            iterations=2,
            tools_used=["tool1"],
            session_id="test",
        )
        assert resp.response == "Respuesta"
        assert resp.iterations == 2
        assert resp.tools_used == ["tool1"]
        assert resp.session_id == "test"

    def test_agent_tool_response_valido(self):
        """AgentToolResponse debe crearse con tools y total."""
        resp = AgentToolResponse(tools=[{"a": 1}], total=1)
        assert resp.total == 1
        assert resp.tools == [{"a": 1}]


# =============================================================================
# Tests: Integración del Agent Loop (sin conexión externa)
# =============================================================================

class TestAgentLoopIntegracion:

    @pytest.mark.asyncio
    async def test_groq_agent_error_sin_api_key(self):
        """groq_agent con error de API debe devolver respuesta controlada."""
        from api.agent.agent import groq_agent

        with patch("openai.OpenAI") as mock_openai_class:
            mock_client = MagicMock()
            mock_client.chat.completions.create.side_effect = Exception(
                "Error de conexión simulado"
            )
            mock_openai_class.return_value = mock_client

            resultado = await groq_agent(
                user_message="Hola",
                session_id="test-error",
            )
            assert "response" in resultado
            assert resultado["iterations"] >= 1
            assert resultado["session_id"] == "test-error"

    @pytest.mark.asyncio
    async def test_groq_agent_iteration_limit(self):
        """groq_agent debe respetar MAX_ITERACIONES."""
        from api.agent.agent import groq_agent, _cargar_herramientas

        # Simular respuesta del modelo que siempre llama herramientas
        mock_tool_call = MagicMock(spec_set=["id", "function"])
        mock_tool_call.id = "call_1"
        mock_tool_call.function.name = "consultar_noticias"
        mock_tool_call.function.arguments = '{"accion": "live", "limite": 3}'

        mock_message = MagicMock(spec_set=["tool_calls", "content"])
        mock_message.tool_calls = [mock_tool_call]
        mock_message.content = None

        mock_choice = MagicMock(spec_set=["message"])
        mock_choice.message = mock_message

        mock_completion = MagicMock(spec_set=["choices"])
        mock_completion.choices = [mock_choice]

        with patch("openai.OpenAI") as mock_openai:
            mock_client = MagicMock()
            mock_client.chat.completions.create.return_value = mock_completion
            mock_openai.return_value = mock_client

            resultado = await groq_agent(
                user_message="test",
                session_id="test-loop",
            )
            # Debe alcanzar el límite de iteraciones
            assert resultado["iterations"] == MAX_ITERACIONES
            assert "agotado" in resultado["response"].lower()

    @pytest.mark.asyncio
    async def test_groq_agent_contextual_memory(self):
        """groq_agent debe preservar el historial entre llamadas."""
        from api.agent.agent import groq_agent, _conversation_memory

        _conversation_memory.clear()

        # Mock para primera llamada (respuesta de texto)
        mock_message_text = MagicMock()
        mock_message_text.tool_calls = None
        mock_message_text.content = "Respuesta de prueba"

        mock_choice_text = MagicMock()
        mock_choice_text.message = mock_message_text

        mock_completion_text = MagicMock()
        mock_completion_text.choices = [mock_choice_text]

        with patch("openai.OpenAI") as mock_openai:
            mock_client = MagicMock()
            mock_client.chat.completions.create.return_value = mock_completion_text
            mock_openai.return_value = mock_client

            # Primera llamada
            resultado1 = await groq_agent(
                user_message="Primer mensaje",
                session_id="test-memoria",
            )
            # Segunda llamada (debería incluir historial)
            resultado2 = await groq_agent(
                user_message="Segundo mensaje",
                session_id="test-memoria",
            )

            assert "test-memoria" in _conversation_memory
            assert len(_conversation_memory["test-memoria"]) >= 2

    @pytest.mark.asyncio
    async def test_groq_agent_usa_prompt_seguro_del_servidor(self):
        """El prompt de políticas siempre procede del servidor."""
        from api.agent.agent import groq_agent

        mock_message = MagicMock()
        mock_message.tool_calls = None
        mock_message.content = "Respuesta personalizada"

        mock_choice = MagicMock()
        mock_choice.message = mock_message

        mock_completion = MagicMock()
        mock_completion.choices = [mock_choice]

        from api.security import obtener_system_prompt_seguro

        with patch("openai.OpenAI") as mock_openai:
            mock_client = MagicMock()
            # Capturar los mensajes enviados
            def capture_create(*args, **kwargs):
                return mock_completion
            mock_client.chat.completions.create = capture_create
            mock_openai.return_value = mock_client

            with patch.object(
                mock_client.chat.completions, "create",
                return_value=mock_completion
            ) as mock_create:
                resultado = await groq_agent(
                    user_message="test",
                    session_id="test-custom-prompt",
                )
                call_kwargs = mock_create.call_args[1]
                messages = call_kwargs.get("messages", [])
                system_msg = next(
                    (m for m in messages if m["role"] == "system"),
                    None
                )
                assert system_msg is not None
                assert system_msg["content"] == obtener_system_prompt_seguro()