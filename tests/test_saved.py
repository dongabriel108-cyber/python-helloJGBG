"""
Tests del módulo de Noticias Guardadas.

Cubre:
  - Guardar noticias y reflexiones
  - Prevención de duplicados por usuario
  - Listado con filtros
  - Eliminación con verificación de propiedad
  - Endpoints HTTP
  - Herramienta Groq
"""

import os
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from api.services.saved import (
    guardar_noticia,
    listar_guardados,
    eliminar_guardado,
    obtener_herramienta_groq,
)
from api.app import app
from tests.conftest import test_auth


# =============================================================================
# Fixtures
# =============================================================================

RUTA_CSV_TEST = "/tmp/test_saved.csv"


@pytest.fixture(autouse=True)
def limpiar_y_restaurar_csv():
    """
    Antes de cada test, forzamos el uso de un CSV temporal.
    Después, lo eliminamos.
    """
    if os.path.exists(RUTA_CSV_TEST):
        os.remove(RUTA_CSV_TEST)
    
    # Parcheamos la ruta del CSV en el servicio
    import api.services.saved as saved_mod
    ruta_original = saved_mod.RUTA_CSV
    saved_mod.RUTA_CSV = RUTA_CSV_TEST
    yield
    saved_mod.RUTA_CSV = ruta_original
    if os.path.exists(RUTA_CSV_TEST):
        os.remove(RUTA_CSV_TEST)


def _guardar_ejemplo(usuario="user-001", titulo="Noticia de prueba", **kw):
    """Helper para crear registros de prueba."""
    params = {
        "usuario_id": usuario,
        "titulo": titulo,
        "categoria": "política",
        "fuente": "BBC World",
        "tipo": "noticia",
    }
    params.update(kw)
    return guardar_noticia(**params)


# =============================================================================
# Tests del servicio
# =============================================================================

class TestServicioGuardados:

    def test_guardar_noticia_crea_registro(self):
        """Guardar una noticia debe crear un registro con todos los campos."""
        resultado = _guardar_ejemplo()
        assert resultado["ID"].startswith("S-")
        assert resultado["UsuarioID"] == "user-001"
        assert resultado["Titulo"] == "Noticia de prueba"
        assert resultado["Categoria"] == "política"
        assert resultado["Fuente"] == "BBC World"
        assert resultado["Tipo"] == "noticia"
        assert resultado["FechaCreacion"] != ""

    def test_guardar_reflexion(self):
        """Guardar una reflexión debe funcionar igual que una noticia."""
        resultado = _guardar_ejemplo(
            titulo="Reflexión sobre la existencia",
            tipo="reflexión",
            categoria="filosofía",
            fuente="Personal",
            nota_personal="Interesante reflexión",
        )
        assert resultado["Tipo"] == "reflexión"
        assert resultado["NotaPersonal"] == "Interesante reflexión"

    def test_duplicado_mismo_usuario_rechazado(self):
        """Mismo usuario + mismo título debe dar error."""
        _guardar_ejemplo()
        with pytest.raises(Exception) as exc:
            _guardar_ejemplo()
        assert "409" in str(exc) or "conflicto" in str(exc).lower() or "Ya existe" in str(exc)

    def test_mismo_titulo_distinto_usuario_ok(self):
        """Mismo título para distinto usuario debe funcionar."""
        r1 = _guardar_ejemplo(usuario="user-001")
        r2 = _guardar_ejemplo(usuario="user-002")
        assert r1["ID"] != r2["ID"]
        assert r1["UsuarioID"] != r2["UsuarioID"]

    def test_listar_por_usuario(self):
        """Listar debe devolver solo los registros del usuario indicado."""
        _guardar_ejemplo(usuario="user-001", titulo="A")
        _guardar_ejemplo(usuario="user-002", titulo="B")
        _guardar_ejemplo(usuario="user-001", titulo="C")
        resultados = listar_guardados(usuario_id="user-001")
        assert len(resultados) == 2
        for r in resultados:
            assert r["UsuarioID"] == "user-001"

    def test_listar_filtro_tipo(self):
        """Listar con filtro de tipo debe funcionar."""
        _guardar_ejemplo(titulo="Noti", tipo="noticia")
        _guardar_ejemplo(titulo="Refle", tipo="reflexión")
        noticias = listar_guardados(usuario_id="user-001", tipo="noticia")
        reflexiones = listar_guardados(usuario_id="user-001", tipo="reflexión")
        assert len(noticias) == 1
        assert len(reflexiones) == 1
        assert noticias[0]["Tipo"] == "noticia"
        assert reflexiones[0]["Tipo"] == "reflexión"

    def test_listar_filtro_categoria(self):
        """Listar con filtro de categoría debe funcionar."""
        _guardar_ejemplo(titulo="Política", categoria="política")
        _guardar_ejemplo(titulo="Tecnología", categoria="tecnología")
        resultados = listar_guardados(usuario_id="user-001", categoria="tecnología")
        assert len(resultados) == 1
        assert resultados[0]["Categoria"] == "tecnología"

    def test_listar_limite(self):
        """El límite de resultados debe respetarse."""
        for i in range(5):
            _guardar_ejemplo(titulo=f"Noticia {i}")
        resultados = listar_guardados(usuario_id="user-001", limite=3)
        assert len(resultados) == 3

    def test_eliminar_registro_propio(self):
        """Eliminar un registro propio debe funcionar."""
        r = _guardar_ejemplo()
        eliminado = eliminar_guardado(registro_id=r["ID"], usuario_id="user-001")
        assert eliminado["ID"] == r["ID"]
        # Verificar que ya no está
        resultados = listar_guardados(usuario_id="user-001")
        assert len(resultados) == 0

    def test_eliminar_registro_ajeno_rechazado(self):
        """Eliminar un registro de otro usuario debe dar error."""
        r = _guardar_ejemplo(usuario="user-001")
        with pytest.raises(Exception) as exc:
            eliminar_guardado(registro_id=r["ID"], usuario_id="user-002")
        assert "403" in str(exc) or "no pertenece" in str(exc)

    def test_eliminar_inexistente(self):
        """Eliminar un ID que no existe debe dar error."""
        with pytest.raises(Exception) as exc:
            eliminar_guardado(registro_id="S-999", usuario_id="user-001")
        assert "404" in str(exc) or "no encontrado" in str(exc)

    def test_herramienta_groq_tiene_estructura(self):
        """La herramienta Groq debe tener el formato esperado."""
        herramienta = obtener_herramienta_groq()
        assert herramienta["type"] == "function"
        assert herramienta["function"]["name"] == "consultar_guardados"
        assert "parameters" in herramienta["function"]

    def test_listar_sin_registros_devuelve_vacio(self):
        """Listar sin registros debe devolver lista vacía."""
        resultados = listar_guardados(usuario_id="user-001")
        assert resultados == []

    def test_url_opcional(self):
        """El campo URL debe ser opcional."""
        r = _guardar_ejemplo(url="https://example.com")
        assert r["URL"] == "https://example.com"
        r2 = _guardar_ejemplo(titulo="Sin URL")
        assert r2["URL"] == ""

    def test_nota_personal_opcional(self):
        """La nota personal debe ser opcional."""
        r = _guardar_ejemplo(nota_personal="Mi nota")
        assert r["NotaPersonal"] == "Mi nota"
        r2 = _guardar_ejemplo(titulo="Sin nota")
        assert r2["NotaPersonal"] == ""


# =============================================================================
# Tests de endpoints HTTP
# =============================================================================

class TestEndpointsGuardados:

    def test_post_guardar_201(self, client):
        """POST /saved debe crear y devolver 201."""
        test_auth.user_id = "user-test"
        response = client.post("/saved", json={
            "titulo": "Noticia HTTP",
            "categoria": "geopolítica",
            "fuente": "Al Jazeera",
            "tipo": "noticia",
        })
        assert response.status_code == 201
        data = response.json()
        assert data["id"].startswith("S-")
        assert data["titulo"] == "Noticia HTTP"
        assert data["usuario_id"] == "user-test"

    def test_post_guardar_con_url_y_nota(self, client):
        """POST /saved con campos opcionales."""
        test_auth.user_id = "user-test"
        response = client.post("/saved", json={
            "titulo": "Con URL",
            "categoria": "tecnología",
            "fuente": "BBC",
            "tipo": "noticia",
            "url": "https://example.com",
            "nota_personal": "Importante",
        })
        assert response.status_code == 201
        data = response.json()
        assert data["url"] == "https://example.com"
        assert data["nota_personal"] == "Importante"

    def test_post_guardar_duplicado_409(self, client):
        """POST /saved duplicado debe dar 409."""
        test_auth.user_id = "user-test"
        payload = {
            "titulo": "Duplicado",
            "categoria": "política",
            "fuente": "BBC",
            "tipo": "noticia",
        }
        client.post("/saved", json=payload)
        response = client.post("/saved", json=payload)
        assert response.status_code == 409

    def test_get_saved_listar(self, client):
        """GET /saved debe listar registros del usuario."""
        test_auth.user_id = "user-list"
        client.post("/saved", json={
            "titulo": "Item 1",
            "categoria": "política",
            "fuente": "BBC",
            "tipo": "noticia",
        })
        client.post("/saved", json={
            "titulo": "Item 2",
            "categoria": "filosofía",
            "fuente": "Personal",
            "tipo": "reflexión",
        })
        response = client.get("/saved")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 2
        assert len(data["items"]) == 2

    def test_get_saved_filtro_tipo(self, client):
        """GET /saved con filtro tipo."""
        test_auth.user_id = "user-filter"
        client.post("/saved", json={
            "titulo": "Noticia",
            "categoria": "política",
            "fuente": "BBC",
            "tipo": "noticia",
        })
        response = client.get("/saved?tipo=noticia")
        assert response.status_code == 200
        assert response.json()["total"] == 1

    def test_get_saved_filtro_categoria(self, client):
        """GET /saved con filtro categoría."""
        test_auth.user_id = "user-cat"
        client.post("/saved", json={
            "titulo": "Tecno",
            "categoria": "tecnología",
            "fuente": "BBC",
            "tipo": "noticia",
        })
        response = client.get("/saved?categoria=tecnología")
        assert response.status_code == 200
        assert response.json()["total"] == 1

    def test_get_saved_tipo_invalido_400(self, client):
        """GET /saved con tipo inválido debe dar 400."""
        test_auth.user_id = "user"
        response = client.get("/saved?tipo=invalido")
        assert response.status_code == 400

    def test_delete_saved_ok(self, client):
        """DELETE /saved/{id} debe eliminar."""
        test_auth.user_id = "user-del"
        crear = client.post("/saved", json={
            "titulo": "A eliminar",
            "categoria": "política",
            "fuente": "BBC",
            "tipo": "noticia",
        })
        id_creado = crear.json()["id"]
        response = client.delete(f"/saved/{id_creado}")
        assert response.status_code == 200
        data = response.json()
        assert data["id_eliminado"] == id_creado

    def test_delete_saved_ajeno_403(self, client):
        """DELETE /saved/{id} de otro usuario debe dar 403."""
        # Crear como user-owner
        test_auth.user_id = "user-owner"
        crear = client.post("/saved", json={
            "titulo": "Propio",
            "categoria": "política",
            "fuente": "BBC",
            "tipo": "noticia",
        })
        id_creado = crear.json()["id"]

        # Intentar eliminar como user-other -> debe ser 403
        test_auth.user_id = "user-other"
        response = client.delete(f"/saved/{id_creado}")
        assert response.status_code == 403

    def test_delete_saved_inexistente_404(self, client):
        """DELETE /saved/{id} inexistente debe dar 404."""
        test_auth.user_id = "user-test"
        response = client.delete("/saved/S-999")
        assert response.status_code == 404

    def test_get_saved_tool(self, client):
        """GET /saved/tool debe devolver la herramienta Groq."""
        test_auth.user_id = "user-test"
        response = client.get("/saved/tool")
        assert response.status_code == 200
        data = response.json()
        assert data["herramienta"]["type"] == "function"
        assert data["herramienta"]["function"]["name"] == "consultar_guardados"

    def test_health_sigue_funcionando(self, client):
        """El endpoint health no debe verse afectado."""
        test_auth.user_id = "user-test"
        response = client.get("/health")
        assert response.status_code == 200

    def test_saved_con_reflexion_sin_tilde(self, client):
        """POST /saved con tipo 'reflexion' (sin tilde) debe normalizarse."""
        test_auth.user_id = "user-tilde"
        response = client.post("/saved", json={
            "titulo": "Reflexión sin tilde",
            "categoria": "filosofía",
            "fuente": "Personal",
            "tipo": "reflexion",
        })
        assert response.status_code == 201
        assert response.json()["tipo"] == "reflexión"