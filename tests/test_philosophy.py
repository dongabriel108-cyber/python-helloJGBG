"""
Tests del módulo de filosofía.

Cubre:
  - Carga correcta del CSV (70 entradas esperadas)
  - Búsqueda por autor, escuela y tema
  - Búsqueda sin filtros (aleatoria)
  - Obtención de autores y escuelas
  - Herramienta Groq
  - Endpoints de la API
"""

import pytest
from fastapi.testclient import TestClient

from api.services.philosophy import (
    _cargar_csv,
    _obtener_entradas,
    buscar_citas,
    obtener_autores,
    obtener_escuelas,
    obtener_temas,
    obtener_herramienta_groq,
    recargar_cache,
)
from api.app import app


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture(autouse=True)
def limpiar_cache():
    """Limpia el cache antes de cada test para partir de estado conocido."""
    recargar_cache()
    yield


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


# =============================================================================
# Tests de carga de datos
# =============================================================================

class TestCargaCSV:
    """Pruebas de carga del archivo CSV de filosofía."""

    def test_cargar_csv_devuelve_lista(self):
        """La carga del CSV debe devolver al menos 60 entradas."""
        entradas = _cargar_csv()
        assert len(entradas) >= 60, (
            f"Se esperaban al menos 60 entradas, se obtuvieron {len(entradas)}"
        )

    def test_cargar_csv_tiene_claves_esperadas(self):
        """Cada entrada debe tener las claves del formato CSV."""
        entradas = _cargar_csv()
        assert len(entradas) > 0
        claves_esperadas = {
            "ID", "Autor", "Corriente", "Tema", "Obra",
            "Referencia", "Cita/Paráfrasis", "Tipo",
            "Explicación", "Aplicación",
        }
        for entrada in entradas[:5]:
            for clave in claves_esperadas:
                assert clave in entrada, (
                    f"Falta clave '{clave}' en entrada: {entrada}"
                )

    def test_cargar_csv_cache_funciona(self):
        """El cache debe mantener las entradas entre llamadas."""
        primeras = _obtener_entradas()
        segundas = _obtener_entradas()
        assert len(primeras) == len(segundas)
        assert primeras is segundas  # Mismo objeto en memoria

    def test_cargar_csv_autores_importantes_presentes(self):
        """Autores clave deben estar presentes en la base de datos."""
        entradas = _cargar_csv()
        autores_encontrados = {e.get("Autor") for e in entradas}
        autores_esperados = {
            "Sócrates", "Platón", "Aristóteles", "Marco Aurelio",
            "Séneca", "Epicteto", "Maquiavelo", "Kant",
            "Nietzsche", "Marx", "Dostoyevski", "Foucault",
        }
        for autor in autores_esperados:
            assert autor in autores_encontrados, (
                f"Falta autor esperado: {autor}"
            )

    def test_cargar_csv_escuelas_importantes_presentes(self):
        """Escuelas clave deben estar presentes."""
        entradas = _cargar_csv()
        escuelas = {e.get("Corriente") for e in entradas}
        escuelas_esperadas = {
            "Estoicismo", "Existencialismo", "Filosofía Política",
            "Idealismo Alemán", "Filosofía Clásica",
            "Filosofía Contemporánea",
        }
        for escuela in escuelas_esperadas:
            assert escuela in escuelas, (
                f"Falta escuela esperada: {escuela}"
            )


# =============================================================================
# Tests de búsqueda
# =============================================================================

class TestBuscarCitas:
    """Pruebas de búsqueda de citas filosóficas."""

    def test_buscar_por_autor(self):
        """Buscar por autor debe devolver citas de ese autor."""
        resultados = buscar_citas(autor="Nietzsche")
        assert len(resultados) > 0
        for r in resultados:
            assert "Nietzsche" in r.get("Autor", "")

    def test_buscar_por_autor_parcial(self):
        """Búsqueda parcial de autor debe funcionar."""
        resultados = buscar_citas(autor="Aristót")
        assert len(resultados) > 0
        for r in resultados:
            assert "Aristót" in r.get("Autor", "")

    def test_buscar_por_escuela(self):
        """Buscar por escuela debe devolver citas de esa corriente."""
        resultados = buscar_citas(escuela="Estoicismo")
        assert len(resultados) > 0
        for r in resultados:
            assert "Estoicismo" in r.get("Corriente", "")

    def test_buscar_por_tema(self):
        """Buscar por tema debe devolver citas relacionadas."""
        resultados = buscar_citas(tema="libertad")
        assert len(resultados) > 0

    def test_buscar_por_tema_y_autor(self):
        """Filtrar por tema y autor simultáneamente."""
        resultados = buscar_citas(autor="Kant", tema="ética")
        assert len(resultados) > 0
        for r in resultados:
            assert "Kant" in r.get("Autor", "")
            assert "ética" in r.get("Tema", "").lower() or \
                   "Ética" in r.get("Tema", "")

    def test_buscar_sin_filtros(self):
        """Sin filtros debe devolver una selección aleatoria."""
        resultados = buscar_citas(limite=5)
        assert len(resultados) == 5

    def test_buscar_sin_resultados(self):
        """Búsqueda sin coincidencias debe devolver lista vacía."""
        resultados = buscar_citas(autor="FilósofoInventadoXYZ")
        assert len(resultados) == 0

    def test_buscar_limite_respetado(self):
        """El límite de resultados debe respetarse."""
        resultados = buscar_citas(limite=3)
        assert len(resultados) <= 3

    def test_buscar_escuela_parcial(self):
        """Búsqueda parcial de escuela debe funcionar."""
        resultados = buscar_citas(escuela="Existencial")
        assert len(resultados) > 0
        for r in resultados:
            assert "Existencial" in r.get("Corriente", "")

    def test_buscar_tema_case_insensitive(self):
        """La búsqueda debe ser case-insensitive."""
        resultados_mayus = buscar_citas(tema="Libertad")
        resultados_minus = buscar_citas(tema="libertad")
        assert len(resultados_mayus) == len(resultados_minus)


# =============================================================================
# Tests de listados
# =============================================================================

class TestListados:
    """Pruebas de obtención de autores, escuelas y temas."""

    def test_obtener_autores(self):
        """Debe devolver una lista de autores no vacía."""
        autores = obtener_autores()
        assert len(autores) > 10  # Al menos 10 autores distintos
        assert autores == sorted(autores)  # Orden alfabético

    def test_obtener_autores_sin_duplicados(self):
        """La lista de autores no debe tener duplicados."""
        autores = obtener_autores()
        assert len(autores) == len(set(autores))

    def test_obtener_escuelas(self):
        """Debe devolver una lista de escuelas no vacía."""
        escuelas = obtener_escuelas()
        assert len(escuelas) >= 5
        assert escuelas == sorted(escuelas)

    def test_obtener_temas(self):
        """Debe devolver una lista de temas no vacía."""
        temas = obtener_temas()
        assert len(temas) >= 10
        assert temas == sorted(temas)


# =============================================================================
# Tests de herramienta Groq
# =============================================================================

class TestHerramientaGroq:
    """Pruebas de la definición de herramienta Groq."""

    def test_herramienta_tiene_estructura_correcta(self):
        """La herramienta Groq debe tener el formato esperado."""
        herramienta = obtener_herramienta_groq()
        assert herramienta["type"] == "function"
        assert "function" in herramienta
        assert herramienta["function"]["name"] == "consultar_filosofia"
        assert "parameters" in herramienta["function"]
        assert "properties" in herramienta["function"]["parameters"]

    def test_herramienta_tiene_descripcion(self):
        """La herramienta debe tener una descripción significativa."""
        herramienta = obtener_herramienta_groq()
        desc = herramienta["function"]["description"]
        assert len(desc) > 20

    def test_herramienta_parametros_opcionales(self):
        """Todos los parámetros de la herramienta deben ser opcionales."""
        herramienta = obtener_herramienta_groq()
        params = herramienta["function"]["parameters"]
        assert "required" in params
        assert params["required"] == []

    def test_herramienta_cache_funciona(self):
        """La herramienta debe ser cacheada."""
        h1 = obtener_herramienta_groq()
        h2 = obtener_herramienta_groq()
        assert h1 is h2


# =============================================================================
# Tests de endpoints API
# =============================================================================

class TestEndpointsFilosofia:
    """Pruebas de los endpoints HTTP de filosofía."""

    def test_get_quote_sin_filtros(self, client):
        """GET /philosophy/quote sin filtros devuelve citas."""
        response = client.get("/philosophy/quote")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] > 0
        assert len(data["citas"]) > 0
        # Verificar estructura
        cita = data["citas"][0]
        assert "autor" in cita
        assert "corriente" in cita
        assert "cita" in cita
        assert "obra" in cita

    def test_get_quote_con_filtro_autor(self, client):
        """GET /philosophy/quote con filtro de autor."""
        response = client.get("/philosophy/quote?author=Kant")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] > 0
        for cita in data["citas"]:
            assert "Kant" in cita["autor"]

    def test_get_quote_con_filtro_escuela(self, client):
        """GET /philosophy/quote con filtro de escuela."""
        response = client.get("/philosophy/quote?school=Estoicismo")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] > 0
        for cita in data["citas"]:
            assert "Estoicismo" in cita["corriente"]

    def test_get_quote_con_filtro_tema(self, client):
        """GET /philosophy/quote con filtro de tema."""
        response = client.get("/philosophy/quote?topic=poder")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] > 0

    def test_get_quote_filtros_combinados(self, client):
        """GET /philosophy/quote con filtros combinados."""
        response = client.get(
            "/philosophy/quote?author=Nietzsche&topic=moral"
        )
        assert response.status_code == 200

    def test_get_quote_sin_resultados(self, client):
        """GET /philosophy/quote sin coincidencias."""
        response = client.get(
            "/philosophy/quote?author=XYZInventado"
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 0
        assert data["citas"] == []

    def test_get_authors(self, client):
        """GET /philosophy/authors devuelve autores."""
        response = client.get("/philosophy/authors")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 10
        assert len(data["autores"]) == data["total"]
        assert data["autores"] == sorted(data["autores"])

    def test_get_schools(self, client):
        """GET /philosophy/schools devuelve escuelas."""
        response = client.get("/philosophy/schools")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 5
        assert len(data["escuelas"]) == data["total"]

    def test_get_topics(self, client):
        """GET /philosophy/topics devuelve temas."""
        response = client.get("/philosophy/topics")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 10
        assert len(data["temas"]) == data["total"]

    def test_get_tool(self, client):
        """GET /philosophy/tool devuelve la herramienta Groq."""
        response = client.get("/philosophy/tool")
        assert response.status_code == 200
        data = response.json()
        assert "herramienta" in data
        assert data["herramienta"]["type"] == "function"
        assert (
            data["herramienta"]["function"]["name"]
            == "consultar_filosofia"
        )

    def test_get_quote_limit_respetado(self, client):
        """El parámetro limit debe ser respetado."""
        response = client.get("/philosophy/quote?limit=3")
        assert response.status_code == 200
        data = response.json()
        assert len(data["citas"]) <= 3

    def test_health_sigue_funcionando(self, client):
        """El endpoint health no debe verse afectado."""
        response = client.get("/health")
        assert response.status_code == 200

    def test_recargar_cache_funciona(self):
        """recargar_cache() debe limpiar el cache."""
        antes = _obtener_entradas()
        assert len(antes) > 0
        recargar_cache()
        # Después de recargar, debe seguir cargando los datos
        despues = _obtener_entradas()
        assert len(despues) == len(antes)


# =============================================================================
# Tests de integridad de datos
# =============================================================================

class TestIntegridadDatos:
    """Pruebas de integridad y calidad de los datos filosóficos."""

    def test_sin_citas_vacias(self):
        """No debe haber entradas con citas vacías."""
        entradas = _obtener_entradas()
        for e in entradas:
            cita = e.get("Cita/Paráfrasis", "")
            assert len(cita) > 10, (
                f"Cita demasiado corta en entrada {e.get('ID')}: {cita}"
            )

    def test_sin_autores_vacios(self):
        """No debe haber entradas con autores vacíos."""
        entradas = _obtener_entradas()
        for e in entradas:
            assert e.get("Autor", ""), (
                f"Entrada {e.get('ID')} sin autor"
            )

    def test_sin_obras_vacias(self):
        """No debe haber entradas sin obra de referencia."""
        entradas = _obtener_entradas()
        for e in entradas:
            assert e.get("Obra", ""), (
                f"Entrada {e.get('ID')} sin obra"
            )

    def test_tipo_valido(self):
        """El campo Tipo debe contener valores esperados."""
        entradas = _obtener_entradas()
        tipos_validos = {"cita textual", "paráfrasis", "paráfrasis clásica"}
        for e in entradas:
            tipo = e.get("Tipo", "").lower()
            # Aceptar variantes con/sin tilde
            tipo_normalizado = tipo.replace("á", "a").replace("é", "e")
            assert tipo_normalizado in {
                "cita textual", "parafrasis", "parafrasis clasica"
            }, f"Tipo inválido '{tipo}' en entrada {e.get('ID')}"

    def test_ids_unicos(self):
        """Los IDs deben ser únicos."""
        entradas = _obtener_entradas()
        ids = [e.get("ID") for e in entradas if e.get("ID")]
        assert len(ids) == len(set(ids)), "Hay IDs duplicados"

    def test_ids_secuenciales(self):
        """Los IDs deben ser numéricos secuenciales."""
        entradas = _obtener_entradas()
        ids = sorted(
            int(e.get("ID")) for e in entradas if e.get("ID")
        )
        assert ids == list(range(1, len(ids) + 1)), (
            f"IDs no secuenciales: esperados 1-{len(ids)}, "
            f"obtenidos {ids[0]}-{ids[-1]}"
        )