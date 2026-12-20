"""
Configuración global de pytest para los tests del Agente de Noticias y Pensamiento.

Proporciona:
  - AuthOverride: sistema mutable para simular diferentes usuarios autenticados
  - client: fixture HTTP con autenticación automática
  - client_no_auth: fixture HTTP sin autenticación (para probar 401)
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.app import app
from api.auth import UsuarioAutenticado, verificar_token


# =============================================================================
# AuthOverride: permite cambiar el usuario autenticado entre tests
# =============================================================================

class AuthOverride:
    """Override mutable de autenticación para tests.

    Se asigna a app.dependency_overrides[verificar_token].
    Cambiando .user_id y .nombre se simulan diferentes usuarios.

    Uso:
        from tests.conftest import test_auth

        test_auth.user_id = "user-owner"
        client.post("/saved", json={...})  # create como user-owner

        test_auth.user_id = "user-other"
        response = client.delete(f"/saved/{id}")  # delete como user-other
    """

    def __init__(self) -> None:
        self.user_id: str = "user-test"
        self.nombre: str = "Usuario Test"

    def get_usuario(self) -> UsuarioAutenticado:
        """Devuelve un UsuarioAutenticado con los valores actuales."""
        return UsuarioAutenticado(
            user_id=self.user_id,
            nombre=self.nombre,
            token=f"tk-{self.user_id}",
        )


# Instancia global para acceder desde los tests
test_auth = AuthOverride()


def _override_verificar_token() -> UsuarioAutenticado:
    """Callback para app.dependency_overrides."""
    return test_auth.get_usuario()


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def client() -> TestClient:
    """
    Cliente HTTP con autenticación automática.

    El usuario autenticado se controla mediante test_auth
    (disponible como from tests.conftest import test_auth).
    Por defecto, el usuario es "user-test".
    """
    app.dependency_overrides[verificar_token] = _override_verificar_token
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def client_no_auth() -> TestClient:
    """
    Cliente HTTP sin autenticación.

    Útil para probar que los endpoints devuelven 401
    cuando no se proporciona un token válido.
    """
    app.dependency_overrides.pop(verificar_token, None)
    with TestClient(app) as c:
        yield c