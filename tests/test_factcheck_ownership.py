"""Ownership regression tests for private fact-check records (no network)."""
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from api.app import app
from api.services import factcheck


@pytest.fixture
def private_csv_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(factcheck, "RUTA_DATOS", tmp_path)
    monkeypatch.setattr(factcheck, "RUTA_CSV", tmp_path / "verificaciones.csv")
    return tmp_path


def test_private_records_are_partitioned_by_owner(private_csv_dir):
    from api.models import EstadoVerificacion, VerificacionResponse

    def record(record_id):
        return VerificacionResponse(
            id=record_id,
            texto_original="ejemplo",
            clasificacion_global=EstadoVerificacion.NO_VERIFICADA,
            fecha_verificacion=datetime.now().isoformat(),
            afirmaciones=[],
            fuentes_consultadas=[],
            limitaciones=[],
        )

    factcheck._guardar_en_csv(record("a"), usuario_id="alice")
    factcheck._guardar_en_csv(record("b"), usuario_id="bob")
    assert [row["id"] for row in factcheck.listar_verificaciones_usuario("alice")] == ["a"]
    assert factcheck.obtener_verificacion_usuario("b", "alice") is None
    assert [row["id"] for row in factcheck.listar_verificaciones_usuario("bob")] == ["b"]


def test_legacy_csv_is_not_modified_or_exposed(private_csv_dir):
    legacy = private_csv_dir / "verificaciones.csv"
    legacy.write_text("id,texto_original\nlegacy,registro antiguo\n", encoding="utf-8")
    original = legacy.read_bytes()
    assert factcheck.listar_verificaciones_usuario("alice") == []
    assert factcheck.obtener_verificacion_usuario("legacy", "alice") is None
    assert legacy.read_bytes() == original


def test_factcheck_api_requires_authentication():
    client = TestClient(app)
    response = client.get("/news/verifications")
    assert response.status_code == 401
