"""Offline regression: historical routing, document semantics and permissions."""
import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
import httpx
from api.agent import agent
from api.services import research, factcheck
from api.security import validar_herramienta
from api.models import EstadoVerificacion

@pytest.mark.asyncio
async def test_history_routes_without_recent_filter_and_serializes_dates(monkeypatch):
    stamp = datetime(1990, 1, 1, tzinfo=timezone.utc)
    doc = research.ResearchDocument(title="Archivo histórico", url="https://example.org/archive",
        source_name="Archivo", source_kind=research.SourceKind.ACADEMIC, published_at=stamp)
    async def investigate(query):
        assert query.scope == research.ResearchScope.HISTORY
        assert query.time_window == research.TimeWindow.ANY
        return research.ResearchResponse(query=query, documents=[doc])
    def factory(**kwargs):
        assert kwargs["enable_rss_fallback"] is False
        return MagicMock(investigate=investigate)
    monkeypatch.setattr(research, "create_research_engine", factory)
    monkeypatch.setattr(factcheck, "_recuperar_documento", AsyncMock(return_value=("Texto histórico documental recuperado.", "HTML")))
    result = json.loads(await agent._ejecutar_buscar_web({"consulta":"Historia del islam medieval", "alcance":"history"}))
    assert result["ok"] and result["resultados"][0]["fecha_publicacion"].startswith("1990")
    assert result["resultados"][0]["documento"]["recuperado"]

@pytest.mark.parametrize("kind", ["secondary", "context"])
def test_many_official_contextual_sources_never_confirm(kind):
    ev = [{"tipo":"a favor","fuente":f"Fuente {i}", "es_documento_oficial":True,
           "fuente_validada":True,"nivel":kind} for i in range(5)]
    assert factcheck._clasificar_afirmacion("Un país celebró elecciones en una fecha concreta.", ev)[0] == EstadoVerificacion.NO_VERIFICADA

@pytest.mark.asyncio
async def test_semantic_review_disagreement_is_context(monkeypatch):
    quote = "El tribunal solicitó que se emitiera una orden."
    evidence = {"document_id":"d0","quote":quote, "relation":"support","strength":"direct"}
    def response(item):
        return MagicMock(choices=[MagicMock(message=MagicMock(content=json.dumps({"evidence":[item]})))])
    mock = AsyncMock(side_effect=[response(evidence), response({**evidence,"relation":"context","strength":"context"})])
    monkeypatch.setenv("GROQ_API_KEY", "fixture-not-a-credential")
    monkeypatch.setattr("openai.AsyncOpenAI", lambda **kw: MagicMock(chat=MagicMock(completions=MagicMock(create=mock))))
    docs = [{"id":"d0","text":quote,"source":"Tribunal","url":"https://example.org/doc","date":None,"primary":True,"official":True,"kind":"HTML"}]
    result = await factcheck._analizar_documentos_groq("El tribunal emitió una orden.", docs)
    assert result[0]["tipo"] == "contexto"
    assert factcheck._clasificar_afirmacion("El tribunal emitió una orden.", result)[0] == EstadoVerificacion.NO_VERIFICADA

@pytest.mark.asyncio
async def test_document_stream_limits_and_external_redirect(monkeypatch):
    monkeypatch.setattr(factcheck, "validar_url", lambda url: (True, "ok"))
    document = MagicMock(url="https://example.org/document")
    for response in [httpx.Response(200, headers={"content-length":"3000000"}, content=b"large"),
                     httpx.Response(302, headers={"location":"https://example.com/other"})]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: response)) as client:
            assert await factcheck._recuperar_documento(document, client) == ("", None)

@pytest.mark.asyncio
async def test_verifier_tool_passes_authenticated_identity(monkeypatch):
    verify = AsyncMock(return_value=MagicMock(model_dump_json=lambda: "{}"))
    monkeypatch.setattr(factcheck, "verificar_noticia", verify)
    await agent._ejecutar_verificar_noticia({"texto":"Un hecho"}, "owner-A")
    verify.assert_awaited_once_with(texto="Un hecho", url=None, usuario_id="owner-A")

@pytest.mark.parametrize("args", [None, [], "anything"])
def test_invalid_tool_arguments_rejected(args):
    assert not validar_herramienta("buscar_web", args)["permitido"]

@pytest.mark.asyncio
async def test_two_semantic_assessments_can_support_direct_document(monkeypatch):
    quote = "El tribunal emitió una orden el 12 de marzo de 2025."
    item = {"document_id":"d0","quote":quote, "relation":"support","strength":"direct"}
    response = MagicMock(choices=[MagicMock(message=MagicMock(content=json.dumps({"evidence":[item]})))])
    mock = AsyncMock(return_value=response)
    monkeypatch.setenv("GROQ_API_KEY", "fixture-not-a-credential")
    monkeypatch.setattr("openai.AsyncOpenAI", lambda **kw: MagicMock(chat=MagicMock(completions=MagicMock(create=mock))))
    docs = [{"id":"d0","text":"[PÁGINA 1] Introducción\n[PÁGINA 2] "+quote,
             "source":"Tribunal","url":"https://example.org/doc","date":None,
             "primary":True,"official":True,"kind":"PDF"}]
    evidence = await factcheck._analizar_documentos_groq(quote, docs)
    assert mock.await_count == 2
    assert evidence[0]["pagina"] == 2
    assert factcheck._clasificar_afirmacion(quote, evidence)[0] == EstadoVerificacion.CONFIRMADA

@pytest.mark.asyncio
async def test_url_only_without_extracted_claim_abstains(monkeypatch):
    monkeypatch.setattr(factcheck, "validar_url", lambda url: (True, "ok"))
    monkeypatch.setattr(factcheck, "_validar_redirecciones", AsyncMock())
    monkeypatch.setattr(factcheck, "_recuperar_documento", AsyncMock(return_value=("", None)))
    monkeypatch.setattr(factcheck, "_guardar_en_csv", MagicMock())
    result = await factcheck.verificar_noticia("https://example.org/news", url="https://example.org/news", usuario_id="test")
    assert result.clasificacion_global == EstadoVerificacion.NO_VERIFICADA
    assert "extraer afirmaciones" in result.afirmaciones[0].justificacion
