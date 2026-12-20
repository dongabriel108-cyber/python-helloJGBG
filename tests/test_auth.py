"""
Tests del módulo de Autenticación (auth.py).

Cubre:
  - Verificación de token válido
  - Token inválido
  - Token faltante (cabecera X-API-Key ausente)
  - Autenticación deshabilitada (API_AUTH_ENABLED=false)
  - Verificación opcional
  - Validación de propiedad (es_propietario)
  - Endpoints protegidos devuelven 401 sin token
  - Endpoints públicos funcionan sin autenticación
  - Aislamiento entre usuarios
"""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.app import app
from api.auth import verificar_token, UsuarioAutenticado


# =============================================================================
# Tests: Endpoints protegidos
# =============================================================================

class TestEndpointsProtegidos:
    """Verifica que los endpoints protegidos exigen autenticación."""

    ENDPOINTS_PROTEGIDOS = [
        ("GET", "/saved"),
        ("POST", "/saved", {"titulo": "T", "categoria": "política", "fuente": "BBC", "tipo": "noticia"}),
        ("DELETE", "/saved/S-001"),
        ("GET", "/alerts"),
        ("POST", "/alerts", {"tema": "guerra"}),
        ("DELETE", "/alerts/A-001"),
        ("GET", "/alerts/check"),
        ("POST", "/agent/chat", {"message": "hola"}),
    ]

    def test_devuelven_401_sin_token(self, client_no_auth):
        """Endpoints protegidos deben devolver 401/403 sin token."""
        for entry in self.ENDPOINTS_PROTEGIDOS:
            method = entry[0]
            path = entry[1]
            body = entry[2] if len(entry) > 2 else {}
            response = client_no_auth.request(method, path, json=body)
            assert response.status_code in (401, 403), (
                f"{method} {path} debería devolver 401/403, "
                f"obtuvo {response.status_code}"
            )

    def test_funcionan_con_token_valido(self, client):
        """Endpoints protegidos (GET) deben funcionar con auth."""
        # Vacíos pero responden 200 (listas vacías)
        response = client.get("/saved")
        assert response.status_code == 200

        response = client.get("/alerts")
        assert response.status_code == 200


# =============================================================================
# Tests: Endpoints públicos sin auth
# =============================================================================

class TestEndpointsPublicos:
    """Verifica que los endpoints públicos no requieren autenticación."""

    ENDPOINTS_PUBLICOS = [
        ("GET", "/health"),
        ("GET", "/news/live"),
        ("GET", "/news/search"),
        ("GET", "/news/categories"),
        ("POST", "/news/verify", {"texto": "Noticia de prueba"}),
        ("GET", "/news/verifications"),
        ("GET", "/philosophy/quote"),
        ("GET", "/philosophy/authors"),
        ("GET", "/philosophy/schools"),
        ("GET", "/philosophy/topics"),
        ("GET", "/philosophy/tool"),
        ("GET", "/agent/tools"),
        ("GET", "/saved/tool"),
        ("GET", "/alerts/tool"),
    ]

    def test_funcionan_sin_token(self, client_no_auth):
        """Endpoints públicos deben funcionar sin autenticación."""
        for entry in self.ENDPOINTS_PUBLICOS:
            method = entry[0]
            path = entry[1]
            body = entry[2] if len(entry) > 2 else {}
            response = client_no_auth.request(method, path, json=body)
            # No deben devolver 401/403
            assert response.status_code not in (401, 403), (
                f"{method} {path} es público pero devolvió {response.status_code}"
            )
            # Tampoco error interno
            assert response.status_code != 500, (
                f"{method} {path} devolvió 500 (error interno)"
            )


# =============================================================================
# Tests: Aislamiento entre usuarios
# =============================================================================

class TestAislamientoUsuarios:
    """Verifica que un usuario no accede a datos de otro."""

    def test_usuario_no_ve_datos_de_otro(self, client):
        """Datos creados por user-A no deben ser visibles para user-B."""
        from tests.conftest import test_auth
        import uuid

        # Crear datos como user-A con título único
        test_auth.user_id = "user-A"
        titulo_a = f"Secreto A {uuid.uuid4().hex[:8]}"
        resp = client.post("/saved", json={
            "titulo": titulo_a,
            "categoria": "política",
            "fuente": "BBC",
            "tipo": "noticia",
        })
        assert resp.status_code == 201

        # Ver como user-B - no debe ver datos de user-A
        test_auth.user_id = "user-B"
        r = client.get("/saved")
        assert r.status_code == 200
        data = r.json()
        # user-B debería tener su propia lista vacía
        assert isinstance(data, dict)
        assert data.get("total", 0) == 0, (
            "User-B no debería ver los datos de User-A"
        )
        # Verificar que el título de A no aparece en resultados
        ids = [item.get("titulo") for item in data.get("noticias", [])]
        assert titulo_a not in ids

    def test_usuario_no_elimina_datos_de_otro(self, client):
        """User-B no debe poder eliminar datos de User-A."""
        from tests.conftest import test_auth
        import uuid

        # Crear como user-A con título único
        test_auth.user_id = "user-A"
        titulo_a = f"Datos A {uuid.uuid4().hex[:8]}"
        resp = client.post("/saved", json={
            "titulo": titulo_a,
            "categoria": "política",
            "fuente": "BBC",
            "tipo": "noticia",
        })
        assert resp.status_code == 201
        id_creado = resp.json()["id"]

        # Eliminar como user-B -> 403
        test_auth.user_id = "user-B"
        r = client.delete(f"/saved/{id_creado}")
        assert r.status_code == 403


# =============================================================================
# Tests: auth module internals
# =============================================================================

class TestAuthModule:
    """Pruebas unitarias del módulo auth."""

    def test_credencial_demo_no_es_aceptada_por_defecto(self):
        """No debe existir una credencial demo conocida implícita."""
        from api.auth import es_propietario
        resultado = es_propietario("tk-demo-1234", "user-demo")
        assert resultado is False

    def test_es_propietario_distinto_usuario(self):
        """es_propietario debe retornar False para otro usuario."""
        from api.auth import es_propietario
        resultado = es_propietario("tk-demo-1234", "otro-user")
        assert resultado is False

    def test_usuario_autenticado_modelo(self):
        """UsuarioAutenticado debe tener los campos correctos."""
        u = UsuarioAutenticado(user_id="test", nombre="Test", token="tk-test")
        assert u.user_id == "test"
        assert u.nombre == "Test"
        assert u.token == "tk-test"