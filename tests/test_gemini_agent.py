"""Offline integration tests for the Gemini-only agent loop."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from api.agent import agent


def completion(content=None, calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content=content, tool_calls=calls, reasoning="internal-model-data"
    ))])


def test_assistant_tool_message_preserves_gemini_metadata_and_call_ids():
    first = SimpleNamespace(id="call-a", function=SimpleNamespace(name="buscar_web", arguments='{"consulta":"uno"}'),
                            thought_signature="sig-a", extra_content={"vendor": "opaque-a"})
    second = SimpleNamespace(id="call-b", function=SimpleNamespace(name="buscar_web", arguments='{"consulta":"dos"}'))
    msg = SimpleNamespace(content=None, tool_calls=[first, second], thought_signature="sig-message",
                          extra_content={"trace": "opaque"})
    rebuilt = agent._mensaje_asistente_herramientas(msg)
    assert rebuilt["thought_signature"] == "sig-message"
    assert rebuilt["extra_content"] == {"trace": "opaque"}
    assert [item["id"] for item in rebuilt["tool_calls"]] == ["call-a", "call-b"]
    assert rebuilt["tool_calls"][0]["thought_signature"] == "sig-a"
    assert rebuilt["tool_calls"][0]["extra_content"] == {"vendor": "opaque-a"}


def test_provider_error_logs_status_iteration_and_safe_category(caplog):
    class RateError(Exception):
        status_code = 429
        code = "RESOURCE_EXHAUSTED"
    result = agent._registrar_fallo_proveedor(RateError("PRIVATE RESPONSE BODY"),
                                              proveedor="gemini", fase="agent_loop", iteracion=3)
    assert "PRIVATE RESPONSE BODY" not in caplog.text
    assert "HTTP=429" in caplog.text
    assert "iteracion=3" in caplog.text
    assert "categoria=quota_or_rate_limit" in caplog.text
    assert "PRIVATE RESPONSE BODY" not in result


class ProviderError(Exception):
    status_code = 503


@pytest.mark.asyncio
async def test_gemini_primary_search_roundtrip_preserves_evidence_and_reports_model(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "offline-mock")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
    call = SimpleNamespace(id="g-search-1", function=SimpleNamespace(
        name="buscar_web", arguments='{"consulta":"tema","alcance":"news"}'),
        thought_signature="sig-tool")
    create = MagicMock(side_effect=[completion(calls=[call]), completion(calls=[SimpleNamespace(
        id="g-search-2", function=SimpleNamespace(name="consultar_noticias", arguments='{"accion":"search","palabras_clave":"tema"}'))]),
        completion("Respuesta basada en búsqueda.")])
    constructed = {}

    def make_client(**kwargs):
        constructed.update(kwargs)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    monkeypatch.setattr("openai.OpenAI", make_client)
    monkeypatch.setattr(agent, "_TOOL_REGISTRY", {})
    search = AsyncMock(return_value='{"ok":true,"resultados":[{"titulo":"Dato","url":"https://example.org","resumen":"Evidencia Tavily"}],"resultados_count":1}')
    monkeypatch.setitem(agent._cargar_herramientas()["buscar_web"], "ejecutor", search)
    news = AsyncMock(return_value='{"ok":true,"noticias":[{"titulo":"Segunda evidencia"}]}')
    monkeypatch.setitem(agent._cargar_herramientas()["consultar_noticias"], "ejecutor", news)
    result = await agent.gemini_agent("Investiga el tema", session_id="gemini-primary")
    assert result["provider"] == "gemini"
    assert result["model"] == "gemini-3.1-flash-lite"
    assert result["response"] == "Respuesta basada en búsqueda."
    assert constructed["api_key"] == "offline-mock"
    assert "generativelanguage.googleapis.com" in constructed["base_url"]
    search.assert_awaited_once()
    second_messages = create.call_args_list[1].kwargs["messages"]
    assert "Evidencia Tavily" in str(second_messages)
    assert create.call_count == 3
    assistant_tool_turn = next(message for message in second_messages if message["role"] == "assistant" and message.get("tool_calls"))
    assert assistant_tool_turn["tool_calls"][0]["thought_signature"] == "sig-tool"
    tool_messages = [message for message in second_messages if message["role"] == "tool"]
    assert tool_messages[0]["tool_call_id"] == "g-search-1"
    third_messages = create.call_args_list[2].kwargs["messages"]
    assert third_messages[-1]["tool_call_id"] == "g-search-2"


@pytest.mark.asyncio
async def test_buscar_web_logs_tavily_document_count_without_query_or_credentials(monkeypatch, caplog):
    caplog.set_level("INFO", logger="api.agent.agent")
    from api.services.research import ProviderReport, ProviderState, ResearchDocument, ResearchResponse, ResearchQuery, ResearchScope
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    doc = ResearchDocument(title="Dato", url="https://example.org/a", source_name="example.org",
                           source_kind="news_media", snippet="Fragmento", language="es", retrieved_at=now)
    query = ResearchQuery(text="tema de prueba", original_text="tema de prueba", scope=ResearchScope.WEB)
    result = ResearchResponse(query=query, documents=[doc], providers=[ProviderReport(
        provider="Tavily", state=ProviderState.OK, retrieved_count=1, consulted_at=now)])
    class Engine:
        async def investigate(self, query):
            return result
    monkeypatch.setattr("api.services.research.create_research_engine", lambda **kwargs: Engine())
    payload = await agent._ejecutar_buscar_web({"consulta": "consulta privada fixture", "alcance": "web"})
    assert '"resultados_count": 1' in payload
    assert "Tavily state=ok documents=1" in caplog.text
    assert "consulta privada fixture" not in caplog.text


@pytest.mark.asyncio
async def test_gemini_failure_never_constructs_groq_or_leaks_provider_body(monkeypatch, caplog):
    monkeypatch.setenv("GEMINI_API_KEY", "offline-mock")
    def make_client(**kwargs):
        assert "api.groq.com" not in kwargs.get("base_url", "")
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
            create=MagicMock(side_effect=ProviderError("secret response body")))))
    monkeypatch.setattr("openai.OpenAI", make_client)
    result = await agent.gemini_agent("Pregunta general", session_id="gemini-failure")
    assert "proveedores de IA" in result["response"]
    assert "secret response body" not in result["response"]
    assert "secret response body" not in caplog.text


@pytest.mark.asyncio
async def test_agent_makes_exactly_one_provider_client(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "offline-mock")
    factory = MagicMock(return_value=SimpleNamespace(chat=SimpleNamespace(
        completions=SimpleNamespace(create=MagicMock(return_value=completion("ok"))))))
    monkeypatch.setattr("openai.OpenAI", factory)
    await agent.gemini_agent("Pregunta", session_id="one-provider")
    factory.assert_called_once()
    kwargs = factory.call_args.kwargs
    assert "generativelanguage.googleapis.com" in kwargs["base_url"]


@pytest.mark.asyncio
async def test_tool_permissions_remain_enforced_for_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "offline-mock")
    call = SimpleNamespace(id="unauthorized", function=SimpleNamespace(
        name="consultar_guardados", arguments='{"usuario_id":"other-user"}'))
    create = MagicMock(return_value=completion(calls=[call]))
    monkeypatch.setattr("openai.OpenAI", lambda **kwargs: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    monkeypatch.setattr(agent, "_TOOL_REGISTRY", {})
    result = await agent.gemini_agent("Busca noticias internacionales", session_id="gemini-tool-policy")
    assert result["tools_used"] == []
    # The tool is excluded before Gemini is called; it cannot be invoked by a model response.
    assert all("consultar_guardados" not in [t["function"]["name"] for t in call.kwargs.get("tools", [])]
               for call in create.call_args_list)
