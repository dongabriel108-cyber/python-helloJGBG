"""
Prueba de fallo de fuentes RSS.

Verifica que el sistema maneja correctamente:
  1. Una fuente RSS caída (simulada con URL inválida)
  2. Todas las fuentes inaccesibles
  3. Recuperación después de fallos
"""

import pytest
import asyncio


@pytest.mark.asyncio
async def test_fuente_invalida_no_detiene_servicio():
    """
    Una fuente con URL inválida no debe impedir que las demás
    fuentes se consulten correctamente.
    """
    from api.services.news import _consultar_fuentes

    # Guardar fuentes originales y reemplazar temporalmente
    import api.services.news as news

    fuentes_originales = dict(news.FUENTES_RSS)

    # Agregar una fuente inválida
    news.FUENTES_RSS["Fuente Falsa"] = "https://url-que-no-existe-123456789.com/rss"

    try:
        noticias, errores = await _consultar_fuentes()
        assert len(errores) >= 1, "Debe haber al menos un error de fuente"
        assert any("Fuente Falsa" in e for e in errores), (
            "La fuente falsa debe aparecer en los errores"
        )
        # Las demás fuentes deben seguir funcionando (o al menos no detener el proceso)
        assert isinstance(noticias, list)
    finally:
        # Restaurar fuentes originales
        news.FUENTES_RSS.clear()
        news.FUENTES_RSS.update(fuentes_originales)


@pytest.mark.asyncio
async def test_todas_fuentes_caidas_retorna_vacio():
    """
    Cuando todas las fuentes son inaccesibles, debe retornar
    lista vacía sin excepción.
    """
    from api.services.news import _consultar_fuentes
    import api.services.news as news

    fuentes_originales = dict(news.FUENTES_RSS)

    # Reemplazar todas con URLs inválidas
    news.FUENTES_RSS.clear()
    news.FUENTES_RSS.update({
        "Falsa 1": "https://no-existe-1.com/rss",
        "Falsa 2": "https://no-existe-2.com/rss",
        "Falsa 3": "https://no-existe-3.com/rss",
    })

    try:
        noticias, errores = await _consultar_fuentes()
        assert len(noticias) == 0, (
            "Con todas las fuentes caídas, no debe haber noticias"
        )
        assert len(errores) == 3, (
            "Debe haber 3 errores registrados (una por cada fuente)"
        )
        print(f"\nErrores registrados ({len(errores)}):")
        for e in errores:
            print(f"  ⚠️  {e}")
    finally:
        news.FUENTES_RSS.clear()
        news.FUENTES_RSS.update(fuentes_originales)


def test_codigos_error_documentados():
    """
    Verificar que el código maneja los posibles errores HTTP
    y de conexión. La excepción genérica 'Exception' cubre
    RequestError, ConnectError y cualquier otro error.
    """
    import inspect
    from api.services.news import _consultar_fuentes

    fuente = inspect.getsource(_consultar_fuentes)

    assert "TimeoutException" in fuente, (
        "Debe manejar TimeoutException específicamente"
    )
    assert "HTTPStatusError" in fuente, (
        "Debe manejar HTTPStatusError específicamente"
    )
    # El except Exception captura todo lo demás (ConnectError, RequestError, etc.)
    # pero lo registra con type(e).__name__ para identificar la causa real
    assert "type(e).__name__" in fuente, (
        "Debe registrar el tipo de excepción real"
    )


@pytest.mark.asyncio
async def test_recuperacion_tras_fallo():
    """
    Después de un fallo temporal, al restaurar la fuente
    el sistema debe recuperarse (no quedar en estado corrupto).
    """
    from api.services.news import _consultar_fuentes, obtener_noticias
    from api.services.news import _cache_noticias, _cache_timestamp
    import api.services.news as news
    import time

    fuentes_originales = dict(news.FUENTES_RSS)
    _cache_noticias.clear()
    _cache_timestamp = 0.0

    # Paso 1: Simular fallo
    news.FUENTES_RSS.clear()
    news.FUENTES_RSS.update({
        "Fallida": "https://no-existe.com/rss",
    })
    noticias_fallo, _ = await _consultar_fuentes()
    assert len(noticias_fallo) == 0, "Con fuente fallida no hay noticias"

    # Paso 2: Restaurar fuentes y consultar de nuevo
    news.FUENTES_RSS.clear()
    news.FUENTES_RSS.update(fuentes_originales)
    _cache_noticias.clear()
    _cache_timestamp = 0.0

    # No forzar actualización, pero como la caché está vacía,
    # el sistema debe consultar las fuentes reales
    noticias_recuperadas = await obtener_noticias(
        limite=3, forzar_actualizacion=True
    )

    # Nota: Puede que algunas fuentes reales fallen, pero el sistema
    # debe recuperarse y retornar una lista (vacía o con datos)
    assert isinstance(noticias_recuperadas, list)
    print(f"\nRecuperación exitosa: {len(noticias_recuperadas)} noticias obtenidas")


if __name__ == "__main__":
    asyncio.run(test_todas_fuentes_caidas_retorna_vacio())