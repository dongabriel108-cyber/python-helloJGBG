"""
Tests del módulo de Alertas Temáticas.

Cubre:
  - Creación de alertas
  - Prevención de duplicados (usuario + tema + región)
  - Listado con y sin filtro de usuario
  - Eliminación con verificación de propiedad
  - Comprobación de alertas contra noticias RSS
  - Historial de notificaciones (evitar duplicados)
  - Endpoints HTTP
  - Herramienta Groq
"""

import os
import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone

from api.services.alerts import (
    crear_alerta,
    listar_alertas,
    eliminar_alerta,
    comprobar_alertas,
    obtener_herramienta_groq,
    _noticias_ya_enviadas,
    _registrar_noticia_enviada,
)
from api.app import app
from tests.conftest import test_auth


# =============================================================================
# Fixtures
# =============================================================================

RUTA_ALERTS_TEST = "/tmp/test_alerts.csv"
RUTA_HISTORY_TEST = "/tmp/test_alerts_history.csv"


@pytest.fixture(autouse=True)
def limpiar_csvs():
    """Usa CSVs temporales para cada test."""
    for ruta in [RUTA_ALERTS_TEST, RUTA_HISTORY_TEST]:
        if os.path.exists(ruta):
            os.remove(ruta)

    import api.services.alerts as alerts_mod
    ruta_alerts_orig = alerts_mod.RUTA_ALERTS
    ruta_history_orig = alerts_mod.RUTA_HISTORY
    alerts_mod.RUTA_ALERTS = RUTA_ALERTS_TEST
    alerts_mod.RUTA_HISTORY = RUTA_HISTORY_TEST
    yield
    alerts_mod.RUTA_ALERTS = ruta_alerts_orig
    alerts_mod.RUTA_HISTORY = ruta_history_orig
    for ruta in [RUTA_ALERTS_TEST, RUTA_HISTORY_TEST]:
        if os.path.exists(ruta):
            os.remove(ruta)


def _crear_alerta_ejemplo(usuario="user-001", tema="guerra", **kw):
    """Helper para crear alertas de prueba."""
    params = {
        "usuario_id": usuario,
        "tema": tema,
    }
    params.update(kw)
    return crear_alerta(**params)


# =============================================================================
# Tests del servicio
# =============================================================================

class TestServicioAlertas:

    def test_crear_alerta_activa(self):
        """Crear una alerta debe tener estado activo y fechas."""
        alerta = _crear_alerta_ejemplo()
        assert alerta["ID"].startswith("A-")
        assert alerta["UsuarioID"] == "user-001"
        assert alerta["Tema"] == "guerra"
        assert alerta["Activo"] == "activo"
        assert alerta["FechaCreacion"] != ""
        assert alerta["UltimaComprobacion"] != ""

    def test_crear_alerta_con_region(self):
        """Crear alerta con región opcional."""
        alerta = _crear_alerta_ejemplo(tema="elecciones", region="América Latina")
        assert alerta["Region"] == "América Latina"

    def test_crear_alerta_sin_region(self):
        """Crear alerta sin región."""
        alerta = _crear_alerta_ejemplo(tema="economía")
        assert alerta["Region"] == ""

    def test_duplicado_mismo_usuario_tema_region_rechazado(self):
        """Mismo usuario + tema + región debe dar error."""
        _crear_alerta_ejemplo(tema="conflicto", region="Europa")
        with pytest.raises(Exception) as exc:
            _crear_alerta_ejemplo(tema="conflicto", region="Europa")
        assert "409" in str(exc) or "Ya existe" in str(exc)

    def test_mismo_tema_distinta_region_ok(self):
        """Mismo tema pero distinta región debe funcionar."""
        r1 = _crear_alerta_ejemplo(tema="clima", region="Europa")
        r2 = _crear_alerta_ejemplo(tema="clima", region="Asia")
        assert r1["ID"] != r2["ID"]

    def test_mismo_tema_distinto_usuario_ok(self):
        """Mismo tema pero distinto usuario debe funcionar."""
        r1 = _crear_alerta_ejemplo(usuario="user-001", tema="tecnología")
        r2 = _crear_alerta_ejemplo(usuario="user-002", tema="tecnología")
        assert r1["ID"] != r2["ID"]

    def test_listar_todas_sin_filtro(self):
        """Listar sin filtro de usuario devuelve todas."""
        _crear_alerta_ejemplo(usuario="user-001", tema="A")
        _crear_alerta_ejemplo(usuario="user-002", tema="B")
        todas = listar_alertas()
        assert len(todas) == 2

    def test_listar_por_usuario(self):
        """Listar con filtro de usuario."""
        _crear_alerta_ejemplo(usuario="user-001", tema="A")
        _crear_alerta_ejemplo(usuario="user-002", tema="B")
        _crear_alerta_ejemplo(usuario="user-001", tema="C")
        resultados = listar_alertas(usuario_id="user-001")
        assert len(resultados) == 2
        for r in resultados:
            assert r["UsuarioID"] == "user-001"

    def test_listar_sin_alertas(self):
        """Listar sin alertas devuelve lista vacía."""
        assert listar_alertas() == []

    def test_eliminar_alerta_propia(self):
        """Eliminar alerta propia debe funcionar."""
        a = _crear_alerta_ejemplo()
        eliminado = eliminar_alerta(alerta_id=a["ID"], usuario_id="user-001")
        assert eliminado["ID"] == a["ID"]
        assert len(listar_alertas()) == 0

    def test_eliminar_alerta_ajena_rechazado(self):
        """Eliminar alerta de otro usuario debe dar error."""
        a = _crear_alerta_ejemplo(usuario="user-001")
        with pytest.raises(Exception) as exc:
            eliminar_alerta(alerta_id=a["ID"], usuario_id="user-002")
        assert "403" in str(exc) or "no pertenece" in str(exc)

    def test_eliminar_alerta_inexistente(self):
        """Eliminar alerta inexistente debe dar error."""
        with pytest.raises(Exception) as exc:
            eliminar_alerta(alerta_id="A-999", usuario_id="user-001")
        assert "404" in str(exc) or "no encontrada" in str(exc)

    def test_herramienta_groq_estructura(self):
        """La herramienta Groq debe tener el formato esperado."""
        h = obtener_herramienta_groq()
        assert h["type"] == "function"
        assert h["function"]["name"] == "consultar_alertas"
        assert "parameters" in h["function"]

    def test_noticias_ya_enviadas_vacio(self):
        """Sin historial, no debe haber noticias enviadas."""
        enviadas = _noticias_ya_enviadas("A-001")
        assert enviadas == set()

    def test_registrar_noticia_enviada(self):
        """Registrar noticia enviada debe persistir."""
        _registrar_noticia_enviada(
            alerta_id="A-001",
            noticia_id="news-123",
            titulo="Noticia de prueba",
            url="https://example.com",
        )
        enviadas = _noticias_ya_enviadas("A-001")
        assert "news-123" in enviadas

    def test_noticias_ya_enviadas_por_alerta(self):
        """El historial debe estar separado por alerta."""
        _registrar_noticia_enviada("A-001", "n1", "T1", "url")
        _registrar_noticia_enviada("A-002", "n2", "T2", "url")
        assert _noticias_ya_enviadas("A-001") == {"n1"}
        assert _noticias_ya_enviadas("A-002") == {"n2"}


# =============================================================================
# Tests de endpoints HTTP
# =============================================================================

class TestEndpointsAlertas:

    def test_post_alerta_201(self, client):
        """POST /alerts debe crear y devolver 201."""
        test_auth.user_id = "user-test"
        response = client.post("/alerts", json={
            "tema": "inteligencia artificial",
        })
        assert response.status_code == 201
        data = response.json()
        assert data["id"].startswith("A-")
        assert data["tema"] == "inteligencia artificial"
        assert data["activo"] == "activo"

    def test_post_alerta_con_region(self, client):
        """POST /alerts con región."""
        test_auth.user_id = "user-test"
        response = client.post("/alerts", json={
            "tema": "elecciones",
            "region": "América Latina",
        })
        assert response.status_code == 201
        assert response.json()["region"] == "América Latina"

    def test_post_alerta_duplicado_409(self, client):
        """POST /alerts duplicado debe dar 409."""
        test_auth.user_id = "user-test"
        payload = {
            "tema": "conflicto",
            "region": "Europa",
        }
        client.post("/alerts", json=payload)
        response = client.post("/alerts", json=payload)
        assert response.status_code == 409

    def test_get_alertas_sin_filtro(self, client):
        """GET /alerts sin filtro devuelve las del usuario autenticado."""
        test_auth.user_id = "user-a"
        client.post("/alerts", json={"tema": "guerra"})
        client.post("/alerts", json={"tema": "paz"})
        response = client.get("/alerts")
        assert response.status_code == 200
        assert response.json()["total"] == 2

    def test_get_alertas_con_filtro(self, client):
        """GET /alerts sin filtro devuelve solo las del usuario."""
        test_auth.user_id = "user-1"
        client.post("/alerts", json={"tema": "A"})
        client.post("/alerts", json={"tema": "B"})
        # Cambiar a otro usuario y crear más alertas
        test_auth.user_id = "user-2"
        client.post("/alerts", json={"tema": "C"})

        # Volver a user-1 y listar
        test_auth.user_id = "user-1"
        response = client.get("/alerts")
        assert response.status_code == 200
        assert response.json()["total"] == 2

    def test_delete_alerta_ok(self, client):
        """DELETE /alerts/{id} debe eliminar."""
        test_auth.user_id = "user-del"
        crear = client.post("/alerts", json={"tema": "a eliminar"})
        id_creado = crear.json()["id"]
        response = client.delete(f"/alerts/{id_creado}")
        assert response.status_code == 200
        assert response.json()["id_eliminado"] == id_creado

    def test_delete_alerta_ajena_403(self, client):
        """DELETE /alerts/{id} de otro usuario debe dar 403."""
        test_auth.user_id = "user-owner"
        crear = client.post("/alerts", json={"tema": "propia"})
        id_creado = crear.json()["id"]

        test_auth.user_id = "user-other"
        response = client.delete(f"/alerts/{id_creado}")
        assert response.status_code == 403

    def test_delete_alerta_inexistente_404(self, client):
        """DELETE /alerts/{id} inexistente debe dar 404."""
        test_auth.user_id = "user-test"
        response = client.delete("/alerts/A-999")
        assert response.status_code == 404

    def test_get_check_sin_alertas(self, client):
        """GET /alerts/check sin alertas activas."""
        test_auth.user_id = "user-check"
        response = client.get("/alerts/check")
        assert response.status_code == 200
        data = response.json()
        assert data["total_alertas"] == 0
        assert data["resultados"] == []

    def test_get_check_con_alerta(self, client):
        """GET /alerts/check con una alerta activa."""
        test_auth.user_id = "user-check"
        client.post("/alerts", json={"tema": "guerra"})
        response = client.get("/alerts/check")
        # No debe fallar, aunque no haya noticias RSS reales
        assert response.status_code == 200

    def test_get_alerts_tool(self, client):
        """GET /alerts/tool debe devolver la herramienta Groq."""
        test_auth.user_id = "user-test"
        response = client.get("/alerts/tool")
        assert response.status_code == 200
        data = response.json()
        assert data["herramienta"]["type"] == "function"
        assert data["herramienta"]["function"]["name"] == "consultar_alertas"

    def test_health_sigue_funcionando(self, client):
        """El endpoint health no debe verse afectado."""
        test_auth.user_id = "user-test"
        response = client.get("/health")
        assert response.status_code == 200