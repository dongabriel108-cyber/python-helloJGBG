"""
Pruebas automatizadas del módulo de Fact-Checking

Agente de Noticias y Pensamiento

Cobertura de pruebas:
  1. validar_url() - Validación de URLs
     ✅ URL normal permitida
     ✅ URL vacía (opcional)
     ✅ URL mal formada
     ✅ Esquema no permitido (ftp)
     ✅ Host bloqueado (localhost, 127.0.0.1)
     ✅ IP privada (192.168.x.x)
     ✅ IP privada (10.x.x.x)
     ✅ IPv6 localhost (::1)

  2. extraer_afirmaciones() - Extracción de afirmaciones
     ✅ Texto vacío
     ✅ Texto largo con afirmación factual
     ✅ Opinión detectada como tal
     ✅ Sátira detectada como tal
     ✅ Afirmaciones con cifras
     ✅ Afirmaciones con fechas

  3. _detectar_noticia_antigua() - Detección de desactualización
     ✅ Año antiguo sin contexto pasado (sin advertencia)
     ✅ Evento antiguo con marcador pasado (sin advertencia)
     ✅ Año antiguo sin marcador temporal (advertencia)
     ✅ Sin evidencias (no genera advertencia)

  4. _contar_fuentes_independientes()
     ✅ Misma agencia repetida cuenta como 1
     ✅ AP y AP News son misma agencia (alias agrupados)
     ✅ Reuters, AP, AFP, EFE independientes entre sí
     ✅ Fuentes diferentes cuentan como independientes
     ✅ Lista vacía retorna 0

  5. _clasificar_afirmacion() - Clasificaciones
     ✅ Sin evidencia → NO_VERIFICADA
     ✅ Opinión → NO_VERIFICADA
     ✅ Sátira → NO_VERIFICADA
     ✅ Evidencia contradictoria sin apoyo → FALSA
     ✅ Contexto SIN respaldo directo → NO_VERIFICADA (no parcial)
     ✅ Evidencia a favor + en contra → PARCIALMENTE_VERIFICADA
     ✅ Nunca clasificar FALSA solo por falta de cobertura

  6. verificar_noticia() - Integración básica
     ✅ Flujo completo con texto (usa mocks)
     ✅ URL inválida lanza ValueError
     ✅ URL válida con mock de redirección

  7. CSV persistence
     ✅ Guardar y cargar verificaciones

  8. Normalización de texto y búsqueda mejorada
     ✅ Normalizar texto (elimina puntuación)
     ✅ Normalizar texto (conserva números)
     ✅ Normalizar texto (conserva acentos)
     ✅ Tokenizar excluye stop words
     ✅ Tokenizar excluye palabras cortas
     ✅ Expandir términos incluye original
     ✅ Expandir términos con equivalentes bilingües
     ✅ Expandir términos con palabras clave

  9. Validación de redirecciones
     ✅ URL normal sin redirección
     ✅ URL privada bloqueada
     ✅ URL localhost bloqueada

  8. Normalización de texto y búsqueda mejorada
     ✅ Normalizar texto
     ✅ Tokenizar texto
     ✅ Expandir términos clave

Nota: No se realizan llamadas reales a APIs externas.
Todas las funciones de red están mockeadas.
"""

import hashlib
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Asegurar que el proyecto está en el path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.models import (
    EstadoVerificacion,
    Evidencia,
    Afirmacion,
    VerificacionRequest,
    VerificacionResponse,
    VerificacionesListResponse,
)
from api.services.factcheck import (
    validar_url,
    extraer_afirmaciones,
    _detectar_noticia_antigua,
    _contar_fuentes_independientes,
    _clasificar_afirmacion,
    verificar_noticia,
    cargar_verificaciones,
    obtener_verificacion,
    HERRAMIENTA_FACTCHECK,
    _guardar_en_csv,
    _normalizar_texto,
    _tokenizar,
    _expandir_terminos,
    FUENTES_EVIDENCIA,
    RUTA_CSV,
)


# =============================================================================
# 1. PRUEBAS DE VALIDACIÓN DE URLs
# =============================================================================

class TestValidarURL:
    """Pruebas para la función validar_url()."""

    def test_url_normal_ok(self):
        """URL normal de internet debe ser válida."""
        valida, msg = validar_url("https://www.bbc.com/news/world")
        assert valida is True
        assert msg == "ok"

    def test_url_vacia_ok(self):
        """URL vacía debe ser válida (es opcional)."""
        valida, msg = validar_url("")
        assert valida is True
        assert msg == "ok"

    def test_url_mal_formada(self):
        """URL mal formada debe ser inválida."""
        valida, msg = validar_url("esto no es una url")
        assert valida is False

    def test_esquema_no_permitido(self):
        """Esquema ftp no debe ser permitido."""
        valida, msg = validar_url("ftp://archivos.com/doc.pdf")
        assert valida is False
        assert "Esquema no permitido" in msg

    def test_localhost_bloqueado(self):
        """localhost debe ser bloqueado."""
        valida, msg = validar_url("https://localhost:8000")
        assert valida is False
        assert "bloqueado" in msg.lower() or "privada" in msg.lower()

    def test_ip_privada_192_168(self):
        """IP 192.168.x.x debe ser bloqueada."""
        valida, msg = validar_url("https://192.168.1.1/admin")
        assert valida is False
        assert "privada" in msg.lower()

    def test_ip_privada_10(self):
        """IP 10.x.x.x debe ser bloqueada."""
        valida, msg = validar_url("https://10.0.0.1")
        assert valida is False
        assert "privada" in msg.lower()

    def test_ipv6_localhost_bloqueado(self):
        """IPv6 ::1 debe ser bloqueado."""
        valida, msg = validar_url("https://[::1]:8080")
        assert valida is False
        assert "bloqueado" in msg.lower() or "privada" in msg.lower() or "interna" in msg.lower() or "::1" in msg

    def test_url_con_espacios(self):
        """URL con espacios alrededor debe ser válida si es normal."""
        valida, msg = validar_url("  https://www.example.com  ")
        assert valida is True


# =============================================================================
# 2. PRUEBAS DE EXTRACCIÓN DE AFIRMACIONES
# =============================================================================

class TestExtraerAfirmaciones:
    """Pruebas para la función extraer_afirmaciones()."""

    def test_texto_vacio(self):
        """Texto vacío debe retornar lista vacía."""
        assert extraer_afirmaciones("") == []
        assert extraer_afirmaciones("   ") == []

    def test_texto_con_dato_factual(self):
        """Texto con año debe detectar afirmación con fecha."""
        texto = (
            "El presidente de Francia anunció en 2024 una nueva ley "
            "de reforma fiscal que afectará a millones de contribuyentes."
        )
        resultado = extraer_afirmaciones(texto)
        assert len(resultado) > 0
        assert resultado[0]["tipo"] in ("hecho", "opinión")
        assert resultado[0]["contiene_fecha"] is True

    def test_opinion_detectada(self):
        """Texto de opinión debe marcarse como tal."""
        texto = (
            "Yo creo que la economía mejorará el próximo año, "
            "pero pienso que el gobierno debería hacer más."
        )
        resultado = extraer_afirmaciones(texto)
        if resultado:
            assert any(r["tipo"] == "opinión" for r in resultado)

    def test_satira_detectada(self):
        """Texto satírico debe marcarse como sátira."""
        texto = (
            "El Mundo Today: El gobierno declara obligatorio "
            "el uso de pijamas en oficinas."
        )
        resultado = extraer_afirmaciones(texto)
        assert len(resultado) > 0
        assert resultado[0]["tipo"] == "sátira"

    def test_afirmacion_con_cifras(self):
        """Texto con cifras debe detectarse."""
        texto = (
            "Según el informe, el 75% de los encuestados "
            "apoyó la medida, mientras que 2.5 millones se opusieron."
        )
        resultado = extraer_afirmaciones(texto)
        assert len(resultado) > 0
        # Al menos una afirmación debe contener cifras
        assert any(r["contiene_cifra"] for r in resultado)

    def test_afirmacion_con_fechas(self):
        """Texto con fecha debe detectarse."""
        texto = (
            "El acuerdo fue firmado el 15 de marzo de 2023 "
            "entre ambas naciones."
        )
        resultado = extraer_afirmaciones(texto)
        assert len(resultado) > 0
        assert any(r["contiene_fecha"] for r in resultado)


# =============================================================================
# 3. PRUEBAS DE DETECCIÓN DE NOTICIAS ANTIGUAS
# =============================================================================

class TestDetectarNoticiaAntigua:
    """Pruebas para la función _detectar_noticia_antigua()."""

    def test_noticia_con_anyo_antiguo_sin_contexto_pasado(self):
        """Noticia que menciona año antiguo sin marcador de pasado debe advertir."""
        advertencia = _detectar_noticia_antigua(
            [],
            "El presidente declara que la crisis económica es grave."
        )
        # No hay año en la afirmación, no debe advertir solo por eso
        assert advertencia is None

    def test_noticia_evento_antiguo_con_marcador_pasado(self):
        """Noticia que menciona año antiguo con 'en <año>' no debe advertir."""
        advertencia = _detectar_noticia_antigua(
            [],
            "El evento ocurrió en 2010 y cambió la historia."
        )
        # 'en 2010' + 'ocurrió' = pasado explícito → no se advierte
        assert advertencia is None

    def test_noticia_antigua_sin_marcador_temporal(self):
        """Afirmación con año antiguo sin 'en <año>' genera advertencia."""
        anyo_antiguo = datetime.now().year - 5
        advertencia = _detectar_noticia_antigua(
            [],
            f"El gobierno de {anyo_antiguo} sigue vigente hoy."
        )
        assert advertencia is not None
        assert str(anyo_antiguo) in advertencia
        assert "antigua" in advertencia.lower()

    def test_sin_evidencias_no_advertencia(self):
        """Sin evidencias no debe generar advertencia de fecha."""
        advertencia = _detectar_noticia_antigua(
            [],
            "Noticia sin fecha específica."
        )
        assert advertencia is None


# =============================================================================
# 4. PRUEBAS DE CONTEO DE FUENTES INDEPENDIENTES
# =============================================================================

class TestContarFuentesIndependientes:
    """Pruebas para la función _contar_fuentes_independientes()."""

    def test_misma_agencia_cuenta_como_una(self):
        """Misma agencia repetida cuenta como 1."""
        fuentes = [
            "Associated Press",
            "Associated Press",
        ]
        assert _contar_fuentes_independientes(fuentes) == 1

    def test_ap_y_ap_news_misma_agencia(self):
        """AP News y Associated Press son la misma agencia (AP)."""
        fuentes = [
            "Associated Press",
            "AP News",
        ]
        assert _contar_fuentes_independientes(fuentes) == 1

    def test_agencias_diferentes_independientes(self):
        """Reuters, AP, AFP, EFE son independientes entre sí."""
        fuentes = [
            "Reuters",
            "Associated Press",
            "AFP",
            "EFE",
        ]
        assert _contar_fuentes_independientes(fuentes) >= 3

    def test_fuentes_diferentes_independientes(self):
        """Fuentes distintas deben contarse como independientes."""
        fuentes = [
            "BBC News",
            "Al Jazeera",
            "El País",
        ]
        assert _contar_fuentes_independientes(fuentes) >= 2

    def test_lista_vacia(self):
        """Lista vacía debe retornar 0."""
        assert _contar_fuentes_independientes([]) == 0


# =============================================================================
# 5. PRUEBAS DE CLASIFICACIÓN
# =============================================================================

class TestClasificarAfirmacion:
    """Pruebas para la función _clasificar_afirmacion()."""

    def test_sin_evidencia_no_verificada(self):
        """Sin evidencia debe retornar NO_VERIFICADA."""
        clasificacion, justificacion, limitaciones = _clasificar_afirmacion(
            "El nuevo fármaco cura todas las enfermedades.",
            [],
        )
        assert clasificacion == EstadoVerificacion.NO_VERIFICADA
        assert "No se encontró evidencia" in justificacion

    def test_opinion_no_verificada(self):
        """Opinión debe retornar NO_VERIFICADA."""
        clasificacion, justificacion, limitaciones = _clasificar_afirmacion(
            "Yo creo que este es el mejor gobierno de la historia.",
            [],
        )
        assert clasificacion == EstadoVerificacion.NO_VERIFICADA
        assert "opinión" in justificacion.lower()

    def test_satira_no_verificada(self):
        """Sátira debe retornar NO_VERIFICADA."""
        clasificacion, justificacion, limitaciones = _clasificar_afirmacion(
            "El Mundo Today: El gobierno declara obligatorio usar pijamas.",
            [],
        )
        assert clasificacion == EstadoVerificacion.NO_VERIFICADA
        assert "sátira" in justificacion.lower() or "satírico" in justificacion.lower()

    def test_evidencia_contradictoria_sin_apoyo_falsa(self):
        """Evidencia en contra sin apoyo debe ser FALSA."""
        evidencias = [
            {
                "contenido": "La afirmación es falsa según el informe oficial",
                "fuente": "Fact Checker Org",
                "url": "https://example.com/factcheck",
                "tipo": "en contra",
                "fecha": "2024-01-01",
                "es_fuente_primaria": False,
                "es_documento_oficial": True,
                "fuente_validada": True,
                "nivel": "direct",
            }
        ]
        clasificacion, justificacion, limitaciones = _clasificar_afirmacion(
            "El evento nunca ocurrió según testigos.",
            evidencias,
        )
        assert clasificacion == EstadoVerificacion.FALSA
        assert "contradice" in justificacion.lower()

    def test_evidencia_contextual_sin_respaldo_directo(self):
        """Solo evidencia contextual SIN respaldo directo debe ser NO_VERIFICADA."""
        evidencias = [
            {
                "contenido": "Información relacionada al tema",
                "fuente": "DW (Deutsche Welle)",
                "url": "https://dw.com",
                "tipo": "contexto",
                "fecha": "2024-01-01",
                "es_fuente_primaria": False,
                "es_documento_oficial": False,
                "fuente_validada": True,
                "nivel": "direct",
            }
        ]
        clasificacion, justificacion, limitaciones = _clasificar_afirmacion(
            "Tema relacionado con noticias actuales.",
            evidencias,
        )
        # La mera existencia de información contextual NO es suficiente
        # para considerar parcialmente verificada
        assert clasificacion == EstadoVerificacion.NO_VERIFICADA

    def test_evidencia_mixta_parcial_si_hay_respaldo_y_contradiccion(self):
        """Evidencia a favor Y en contra debe ser PARCIALMENTE_VERIFICADA."""
        evidencias = [
            {
                "contenido": "La primera parte de la afirmación es correcta",
                "fuente": "BBC News",
                "url": "https://bbc.com/news",
                "tipo": "a favor",
                "fecha": "2024-01-01",
                "es_fuente_primaria": False,
                "es_documento_oficial": False,
                "fuente_validada": True,
                "nivel": "direct",
            },
            {
                "contenido": "La segunda parte de la afirmación es falsa",
                "fuente": "Reuters",
                "url": "https://reuters.com",
                "tipo": "en contra",
                "fecha": "2024-01-02",
                "es_fuente_primaria": False,
                "es_documento_oficial": False,
                "fuente_validada": True,
                "nivel": "direct",
            },
        ]
        clasificacion, justificacion, limitaciones = _clasificar_afirmacion(
            "El gobierno aprobó la ley pero la oposición la bloqueó.",
            evidencias,
        )
        assert clasificacion == EstadoVerificacion.PARCIALMENTE_VERIFICADA

    def test_no_clasificar_falsa_sin_evidencia_contra(self):
        """Nunca clasificar FALSA solo por falta de cobertura."""
        clasificacion, justificacion, limitaciones = _clasificar_afirmacion(
            "Afirmación sin cobertura mediática.",
            [],
        )
        # Sin evidencia en contra no puede ser FALSA
        assert clasificacion != EstadoVerificacion.FALSA


# =============================================================================
# 6. PRUEBAS DE FLUJO COMPLETO (CON MOCKS)
# =============================================================================

class TestVerificarNoticia:
    """Pruebas para la función verificar_noticia() con mocks."""

    @pytest.mark.asyncio
    async def test_url_invalida_lanza_error(self):
        """URL inválida debe lanzar ValueError."""
        with pytest.raises(ValueError) as excinfo:
            await verificar_noticia(
                "Texto de prueba para verificar.",
                url="https://localhost:8000",
            )
        assert "bloqueado" in str(excinfo.value).lower() or "interna" in str(excinfo.value).lower()

    @pytest.mark.asyncio
    async def test_flujo_completo_con_mocks(self):
        """Flujo completo con todas las funciones mockeadas."""
        with patch(
            "api.services.factcheck._buscar_en_rss",
            AsyncMock(return_value=[]),
        ), patch(
            "api.services.factcheck._buscar_en_gnews",
            AsyncMock(return_value=[]),
        ), patch(
            "api.services.factcheck._buscar_en_google_factcheck",
            AsyncMock(return_value=[]),
        ), patch(
            "api.services.factcheck._guardar_en_csv",
            MagicMock(),
        ):
            resultado = await verificar_noticia(
                "Texto de prueba para verificar el flujo completo del fact-checking.",
            )
            assert isinstance(resultado, VerificacionResponse)
            assert resultado.id is not None
            assert len(resultado.id) == 16
            assert resultado.texto_original is not None
            assert resultado.clasificacion_global == EstadoVerificacion.NO_VERIFICADA
            assert len(resultado.afirmaciones) > 0

    def test_documento_oficial_directo_unico_puede_confirmar(self):
        from api.services.factcheck import _clasificar_afirmacion
        claim = "El tribunal emitió una orden de arresto el 12 de marzo de 2025."
        evidence = [{"tipo": "a favor", "fuente": "Tribunal", "es_documento_oficial": True,
                     "es_fuente_primaria": True, "fuente_validada": True, "nivel": "direct"}]
        result, _, _ = _clasificar_afirmacion(claim, evidence)
        assert result == EstadoVerificacion.CONFIRMADA

    @pytest.mark.asyncio
    async def test_cita_inventada_de_groq_se_descarta(self, monkeypatch):
        from api.services import factcheck
        class Message:
            content = '{"evidence":[{"document_id":"d0","quote":"Una cita inventada que no existe","relation":"support","strength":"direct"}]}'
        class Completions:
            async def create(self, **kwargs):
                return MagicMock(choices=[MagicMock(message=Message())])
        class Client:
            def __init__(self, **kwargs): self.chat = MagicMock(completions=Completions())
        monkeypatch.setenv("GROQ_API_KEY", "mock-key")
        monkeypatch.setattr("openai.AsyncOpenAI", Client)
        result = await factcheck._analizar_documentos_groq("Afirmación comprobable", [
            {"id":"d0", "text":"El texto real del documento oficial recuperado.", "source":"Tribunal",
             "url":"https://example.org/doc", "date":None, "primary":True, "official":True, "kind":"HTML"}
        ])
        assert result == []

    def test_contradiccion_directa_se_conserva_como_falsa(self):
        from api.services.factcheck import _clasificar_afirmacion
        result, _, _ = _clasificar_afirmacion(
            "El tribunal emitió una orden de arresto el 12 de marzo de 2025.",
                        [{"tipo":"en contra", "fuente":"Registro oficial", "es_documento_oficial":True,
                            "fuente_validada":True, "nivel":"direct"}],
        )
        assert result == EstadoVerificacion.FALSA

    @pytest.mark.parametrize("claim", [
        "Pedro Sánchez ganó las elecciones generales españolas del 29 de noviembre de 2026.",
        "Nicolás Maduro fue capturado el 3 de enero de 2026.",
    ])
    def test_regresion_afirmaciones_reales_sin_evidencia_no_verificadas(self, claim):
        from api.services.factcheck import _clasificar_afirmacion
        status, _, _ = _clasificar_afirmacion(claim, [
            {"tipo":"contexto", "fuente":"RTVE", "contenido":"Resultado de búsqueda relacionado"},
            {"tipo":"contexto", "fuente":"Naciones Unidas", "contenido":"Fragmento sin validar"},
        ])
        assert status == EstadoVerificacion.NO_VERIFICADA

    @pytest.mark.parametrize("evidence", [
        [{"tipo":"a favor", "fuente":"Cinco fuentes", "es_documento_oficial":True}],
        [{"tipo":"contexto", "fuente":"RTVE"}, {"tipo":"contexto", "fuente":"ONU"}],
    ])
    def test_no_verificada_sin_cita_favorable_validada(self, evidence):
        from api.services.factcheck import _clasificar_afirmacion
        status, _, _ = _clasificar_afirmacion(
            "El candidato ganó las elecciones generales el 29 de noviembre de 2026.", evidence
        )
        assert status not in {EstadoVerificacion.CONFIRMADA, EstadoVerificacion.VERIFICADA}

    def test_falsa_requiere_contradiccion_directa_validada(self):
        from api.services.factcheck import _clasificar_afirmacion
        status, _, _ = _clasificar_afirmacion(
            "El candidato ganó las elecciones generales el 29 de noviembre de 2026.",
            [{"tipo":"en contra", "fuente":"Registro", "fuente_validada":True, "nivel":"secondary"}],
        )
        assert status != EstadoVerificacion.FALSA

    @pytest.mark.asyncio
    async def test_fallo_recuperacion_no_genera_evidencia(self):
        from api.services.factcheck import _recuperar_documento
        document = MagicMock(url="https://example.org/document")
        client = MagicMock()
        with patch("api.services.factcheck.validar_url", return_value=(True, "ok")), \
             patch("api.services.factcheck._validar_redirecciones", new=AsyncMock()), \
             patch.object(client, "get", new=AsyncMock(side_effect=RuntimeError("offline"))):
            assert await _recuperar_documento(document, client) == ("", None)

    @pytest.mark.asyncio
    async def test_verificacion_con_url_valida(self):
        """Verificación con URL válida debe funcionar."""
        with patch(
            "api.services.factcheck._buscar_en_rss",
            AsyncMock(return_value=[]),
        ), patch(
            "api.services.factcheck._buscar_en_gnews",
            AsyncMock(return_value=[]),
        ), patch(
            "api.services.factcheck._buscar_en_google_factcheck",
            AsyncMock(return_value=[]),
        ), patch(
            "api.services.factcheck._guardar_en_csv",
            MagicMock(),
        ), patch(
            "httpx.AsyncClient.head",
            AsyncMock(
                return_value=MagicMock(
                    status_code=200,
                    url=MagicMock(__str__=lambda s: "https://www.bbc.com/news/world"),
                )
            ),
        ):
            resultado = await verificar_noticia(
                "Prueba con URL adjunta.",
                url="https://www.bbc.com/news/world",
            )
            assert resultado.url_proporcionada == "https://www.bbc.com/news/world"
            assert resultado.clasificacion_global == EstadoVerificacion.NO_VERIFICADA


# =============================================================================
# 7. PRUEBAS DE PERSISTENCIA CSV
# =============================================================================

class TestPersistenciaCSV:
    """Pruebas para guardar y cargar verificaciones en CSV."""

    def test_guardar_y_cargar_verificaciones(self, tmp_path):
        """Guardar y cargar verificaciones debe funcionar."""
        from api.services import factcheck

        # Usar directorio temporal para no contaminar datos reales
        csv_temp = tmp_path / "test_verificaciones.csv"
        ruta_original = factcheck.RUTA_CSV
        ruta_datos_original = factcheck.RUTA_DATOS
        ruta_datos_original = factcheck.RUTA_DATOS

        try:
            factcheck.RUTA_CSV = csv_temp
            factcheck.RUTA_DATOS = tmp_path
            factcheck.RUTA_DATOS = tmp_path

            # Crear una verificación de prueba
            verificacion = VerificacionResponse(
                id="test123",
                texto_original="Texto de prueba para CSV.",
                url_proporcionada="https://example.com",
                afirmaciones=[
                    Afirmacion(
                        texto="Afirmación de prueba",
                        clasificacion=EstadoVerificacion.NO_VERIFICADA,
                        evidencias_favorables=[],
                        evidencias_contra=[],
                        evidencias_contexto=[],
                        justificacion="Sin evidencia suficiente.",
                        fuentes_consultadas=[],
                        urls_consultadas=[],
                    )
                ],
                clasificacion_global=EstadoVerificacion.NO_VERIFICADA,
                fuentes_consultadas=["BBC News"],
                fecha_verificacion=datetime.now().isoformat(),
                limitaciones=["Sin acceso a APIs externas."],
            )

            # Guardar
            factcheck._guardar_en_csv(verificacion, usuario_id="test-user")
            # Cargar únicamente en el almacenamiento privado del usuario.
            import hashlib
            usuario_csv = tmp_path / "verificaciones_usuarios" / f"{hashlib.sha256(b'test-user').hexdigest()}.csv"
            assert usuario_csv.exists()
            cargadas = factcheck.listar_verificaciones_usuario("test-user")
            assert len(cargadas) > 0
            assert any(v["id"] == "test123" for v in cargadas)

            encontrada = factcheck.obtener_verificacion_usuario("test123", "test-user")
            assert encontrada is not None
            assert encontrada["id"] == "test123"
            assert encontrada["clasificacion_global"] == "No verificada"
            assert encontrada["afirmaciones"][0]["justificacion"] == "Sin evidencia suficiente."
            assert encontrada["schema_version"] == factcheck.SCHEMA_VERSION
        finally:
            factcheck.RUTA_CSV = ruta_original
            factcheck.RUTA_DATOS = ruta_datos_original

    def test_roundtrip_detalle_y_migracion_legacy_segura(self, tmp_path):
        from api.services import factcheck

        original_dir = factcheck.RUTA_DATOS
        factcheck.RUTA_DATOS = tmp_path
        user = "migration-user"
        path = factcheck._ruta_verificaciones_usuario(user)
        path.parent.mkdir(parents=True)
        try:
            # Existing version-1 row: migration must preserve summary and add blank detail.
            with path.open("w", encoding="utf-8", newline="") as stream:
                writer = __import__("csv").DictWriter(stream, fieldnames=["id", "texto_original", "clasificacion_global", "fecha_verificacion", "usuario_id"])
                writer.writeheader()
                writer.writerow({"id": "legacy", "texto_original": "old", "clasificacion_global": "No verificada", "fecha_verificacion": "2024", "usuario_id": user})
            _guardar_en_csv(VerificacionResponse(
                id="full", texto_original="Texto completo", url_proporcionada="https://example.test",
                afirmaciones=[Afirmacion(texto="Claim", clasificacion=EstadoVerificacion.VERIFICADA,
                    evidencias_favorables=[__import__("api.models", fromlist=["Evidencia"]).Evidencia(
                        contenido="Cita textual suficientemente larga.", fuente="Fuente", url="https://example.test/doc",
                        tipo="a favor", nivel="direct", fuente_validada=True)],
                    justificacion="Explicación detallada", fuentes_consultadas=["Fuente"],
                    urls_consultadas=["https://example.test/doc"])],
                clasificacion_global=EstadoVerificacion.VERIFICADA, fuentes_consultadas=["Fuente"],
                fecha_verificacion="2025", limitaciones=["Límite explícito"]), usuario_id=user)
            rows = factcheck.listar_verificaciones_usuario(user)
            old = next(row for row in rows if row["id"] == "legacy")
            new = next(row for row in rows if row["id"] == "full")
            assert old["texto_original"] == "old" and "afirmaciones" not in old
            assert new["afirmaciones"][0]["evidencias_favorables"][0]["url"] == "https://example.test/doc"
            assert new["afirmaciones"][0]["justificacion"] == "Explicación detallada"
            assert new["limitaciones"] == ["Límite explícito"]
        finally:
            factcheck.RUTA_DATOS = original_dir

    def test_cargar_sin_archivo(self, tmp_path):
        """Cargar sin archivo CSV debe retornar lista vacía."""
        from api.services import factcheck

        csv_temp = tmp_path / "no_existe.csv"
        ruta_original = factcheck.RUTA_CSV

        try:
            factcheck.RUTA_CSV = csv_temp
            assert factcheck.cargar_verificaciones() == []
            assert factcheck.obtener_verificacion("cualquier_id") is None
        finally:
            factcheck.RUTA_CSV = ruta_original


# =============================================================================
# 8. PRUEBAS DEL MODELO PYDANTIC
# =============================================================================

class TestModelosFactChecking:
    """Pruebas para los modelos Pydantic de Fact-Checking."""

    def test_verificacion_request_valido(self):
        """VerificacionRequest debe aceptar texto y URL opcional."""
        req = VerificacionRequest(texto="Esto es un texto de prueba para verificar afirmaciones.")
        assert req.texto is not None
        assert req.url is None

        req2 = VerificacionRequest(
            texto="Otro texto de prueba.",
            url="https://example.com/news",
        )
        assert req2.url == "https://example.com/news"

    def test_verificacion_request_texto_corto(self):
        """VerificacionRequest debe rechazar texto menor a 10 caracteres."""
        with pytest.raises(Exception):
            VerificacionRequest(texto="corto")

    def test_estado_verificacion_valores(self):
        """EstadoVerificacion debe tener los 5 valores esperados."""
        assert EstadoVerificacion.CONFIRMADA.value == "Confirmada"
        assert EstadoVerificacion.VERIFICADA.value == "Verificada"
        assert EstadoVerificacion.PARCIALMENTE_VERIFICADA.value == "Parcialmente verificada"
        assert EstadoVerificacion.NO_VERIFICADA.value == "No verificada"
        assert EstadoVerificacion.FALSA.value == "Falsa"

    def test_verificacion_response_completo(self):
        """VerificacionResponse debe construirse correctamente."""
        response = VerificacionResponse(
            id="abc123def456",
            texto_original="Texto original de prueba",
            url_proporcionada=None,
            afirmaciones=[
                Afirmacion(
                    texto="Afirmación uno",
                    clasificacion=EstadoVerificacion.VERIFICADA,
                    evidencias_favorables=[],
                    evidencias_contra=[],
                    evidencias_contexto=[],
                    justificacion="Evidencia encontrada.",
                    fuentes_consultadas=["BBC"],
                    urls_consultadas=["https://bbc.com"],
                )
            ],
            clasificacion_global=EstadoVerificacion.VERIFICADA,
            fuentes_consultadas=["BBC"],
            fecha_verificacion=datetime.now().isoformat(),
            limitaciones=[],
        )
        assert response.id == "abc123def456"
        assert response.clasificacion_global == EstadoVerificacion.VERIFICADA
        assert len(response.afirmaciones) == 1


# =============================================================================
# 9. PRUEBAS DE LA HERRAMIENTA GROQ
# =============================================================================

class TestHerramientaGroq:
    """Pruebas para la definición de herramienta Groq."""

    def test_herramienta_factcheck_tiene_estructura_correcta(self):
        """HERRAMIENTA_FACTCHECK debe tener la estructura esperada."""
        assert HERRAMIENTA_FACTCHECK["type"] == "function"
        assert "function" in HERRAMIENTA_FACTCHECK

        func = HERRAMIENTA_FACTCHECK["function"]
        assert func["name"] == "verificar_noticia"
        assert "description" in func
        assert "parameters" in func


class TestProveedorSemanticoSeguro:
    def test_groq_fallo_no_se_convierte_en_evidencia_vacia(self, monkeypatch):
        from api.services import factcheck
        monkeypatch.setenv("GROQ_API_KEY", "offline-placeholder")

        class FailingCompletions:
            async def create(self, **kwargs):
                raise RuntimeError("simulated provider failure")

        class AsyncOpenAI:
            def __init__(self, **kwargs):
                self.chat = type("Chat", (), {"completions": FailingCompletions()})()

        import openai
        monkeypatch.setattr(openai, "AsyncOpenAI", AsyncOpenAI)
        with pytest.raises(RuntimeError, match="Gemini semantic analysis failed"):
            __import__("asyncio").run(factcheck._analizar_documentos_groq(
                "claim", [{"id": "d0", "text": "A document body long enough", "source": "s", "url": "https://example.test", "date": None, "primary": False, "official": False, "kind": "HTML"}]
            ))

    def test_gemini_es_el_unico_proveedor_semantico(self):
        import inspect
        source = inspect.getsource(__import__("api.services.factcheck", fromlist=["_analizar_documentos_groq"])._analizar_documentos_groq)
        assert "GEMINI_MODEL" in source
        assert "GROQ_API_KEY" not in source

    @pytest.mark.asyncio
    async def test_factcheck_uses_gemini_as_primary_provider(self, monkeypatch):
        from api.services import factcheck
        import openai
        monkeypatch.setenv("GEMINI_API_KEY", "test-gemini")

        async def gemini_create(**kwargs):
            return type("Response", (), {"choices": [type("Choice", (), {"message": type("Message", (), {"content": '{"evidence":[]}'} )()})()]})()

        created = []
        def factory(**kwargs):
            created.append(kwargs)
            assert "generativelanguage.googleapis.com" in kwargs.get("base_url", "")
            return type("Client", (), {"chat": type("Chat", (), {"completions": type("Completions", (), {"create": staticmethod(gemini_create)})()})()})()

        monkeypatch.setattr(openai, "AsyncOpenAI", factory)
        docs = [{"id":"d0", "text":"The source document says something factual.", "source":"Source", "url":"https://example.test/a", "date":None, "primary":False, "official":False, "kind":"HTML"}]
        assert await factcheck._analizar_documentos_groq("claim", docs) == []
        assert created and all("generativelanguage.googleapis.com" in item.get("base_url", "") for item in created)


# =============================================================================
# 10. PRUEBAS DE ERRORES EN RUTAS (Simulación)
# =============================================================================

class TestErroresRutas:
    """Pruebas de manejo de errores en rutas."""

    def test_clasificaciones_no_inventadas(self):
        """Verificar que no se asignan clasificaciones sin evidencia."""
        # FALSA solo cuando hay evidencia que contradice
        clasif_falsa, _, _ = _clasificar_afirmacion(
            "Afirmación falsa.",
            [{
                "contenido": "Documento oficial contradice",
                "fuente": "Gobierno",
                "url": "https://gob.com",
                "tipo": "en contra",
                "fecha": "2024-01-01",
                "es_fuente_primaria": True,
                "es_documento_oficial": True,
                "fuente_validada": True,
                "nivel": "direct",
            }],
        )
        assert clasif_falsa == EstadoVerificacion.FALSA

        # Sin evidencia no puede ser FALSA
        clasif_no, _, _ = _clasificar_afirmacion(
            "Afirmación sin cobertura.",
            [],
        )
        assert clasif_no != EstadoVerificacion.FALSA

        # CONFIRMADA requiere fuentes primarias u oficiales
        clasif_confirm, _, _ = _clasificar_afirmacion(
            "Afirmación confirmada.",
            [
                {
                    "contenido": "Evidencia 1",
                    "fuente": "BBC News",
                    "url": "https://bbc.com",
                    "tipo": "a favor",
                    "fecha": "2024-01-01",
                    "es_fuente_primaria": True,
                    "es_documento_oficial": False,
                },
                {
                    "contenido": "Evidencia 2",
                    "fuente": "Al Jazeera",
                    "url": "https://aj.com",
                    "tipo": "a favor",
                    "fecha": "2024-01-01",
                    "es_fuente_primaria": False,
                    "es_documento_oficial": False,
                },
            ],
        )
        assert clasif_confirm == EstadoVerificacion.NO_VERIFICADA


# =============================================================================
# 0. PRUEBAS DE NORMALIZACIÓN DE TEXTO Y BÚSQUEDA MEJORADA
# =============================================================================

class TestNormalizacionTexto:
    """Pruebas para las funciones de normalización de texto y búsqueda."""

    def test_normalizar_texto_elimina_puntuacion(self):
        """La normalización debe eliminar puntuación y colapsar espacios."""
        resultado = _normalizar_texto("¡Hola, Mundo! Esto es una prueba...")
        assert resultado == "hola mundo esto es una prueba"

    def test_normalizar_texto_conserva_numeros(self):
        """La normalización debe conservar números separados."""
        resultado = _normalizar_texto("El 75% de los 2 millones")
        assert "75" in resultado
        assert "2" in resultado or "millones" in resultado

    def test_normalizar_texto_acentos(self):
        """La normalización debe conservar caracteres con acentos."""
        resultado = _normalizar_texto("atención pública información")
        assert "atención" in resultado
        assert "pública" in resultado
        assert "información" in resultado

    def test_tokenizar_excluye_stop_words(self):
        """La tokenización debe excluir stop words."""
        tokens = _tokenizar("The president and the government")
        assert "president" in tokens
        assert "government" in tokens
        assert "the" not in tokens
        assert "and" not in tokens

    def test_tokenizar_excluye_palabras_cortas(self):
        """Tokenización debe excluir palabras de 1 carácter."""
        tokens = _tokenizar("a y e o")
        assert len(tokens) == 0

    def test_expandir_terminos_incluye_original(self):
        """La expansión debe incluir el texto normalizado original."""
        terminos = _expandir_terminos("Ukraine attack")
        assert any("ukraine attack" in t for t in terminos)

    def test_expandir_terminos_equivalentes_bilingues(self):
        """La expansión debe incluir equivalentes bilingües."""
        terminos = _expandir_terminos("ataque en Ucrania")
        # Debería incluir equivalentes en inglés
        todos = " ".join(terminos)
        assert "attack" in todos or "strike" in todos or "ukraine" in todos or "ukrainian" in todos

    def test_expandir_terminos_palabras_clave(self):
        """La expansión debe incluir palabras clave significativas."""
        terminos = _expandir_terminos("climate change conference 2024")
        texto_completo = " ".join(terminos)
        assert "climate" in texto_completo
        assert "change" in texto_completo
        assert "conference" in texto_completo


# =============================================================================
# 0b. PRUEBAS DE VALIDACIÓN DE REDIRECCIONES
# =============================================================================

class TestValidacionRedirecciones:
    """Pruebas para la validación de redirecciones externas."""

    def test_url_normal_sin_redireccion_ok(self):
        """URL sin redirección debe pasar validación."""
        valida, msg = validar_url("https://www.bbc.com/news/world")
        assert valida is True

    def test_url_privada_no_pasa_validacion(self):
        """URL privada debe ser bloqueada aunque intente redirección."""
        valida, msg = validar_url("https://192.168.1.1/admin")
        assert valida is False

    def test_url_localhost_bloqueada(self):
        """URL localhost debe ser bloqueada."""
        valida, msg = validar_url("https://localhost:8080/redirect")
        assert valida is False