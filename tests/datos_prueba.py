"""
Datos de prueba separados para el servicio de noticias.

Contiene noticias simuladas que imitan la estructura de las
noticias reales pero sin depender de fuentes RSS externas.
"""

from datetime import datetime

AHORA = datetime.now()

# =============================================================================
# Noticias de prueba con fechas
# =============================================================================

NOTICIAS_CON_FECHA = [
    {
        "id": "test_001",
        "titulo": "Ukraine war escalates as Russia launches new offensive",
        "fuente": "BBC World",
        "fecha_publicacion": "2026-12-19T10:00:00",
        "resumen": "Russian forces have launched a major offensive in eastern Ukraine.",
        "url_original": "https://test.com/ukraine-war",
        "categoria": "conflictos internacionales",
    },
    {
        "id": "test_002",
        "titulo": "US economy adds 300,000 jobs in November",
        "fuente": "Al Jazeera",
        "fecha_publicacion": "2026-12-19T09:30:00",
        "resumen": "The United States economy continues to grow with strong job numbers.",
        "url_original": "https://test.com/us-economy",
        "categoria": "economía",
    },
    {
        "id": "test_003",
        "titulo": "Middle East peace talks resume in Cairo",
        "fuente": "BBC World",
        "fecha_publicacion": "2026-12-19T08:00:00",
        "resumen": "Diplomatic efforts continue in the Middle East region.",
        "url_original": "https://test.com/middle-east-talks",
        "categoria": "geopolítica",
    },
    {
        "id": "test_004",
        "titulo": "China-Taiwan tensions rise over military drills",
        "fuente": "Al Jazeera",
        "fecha_publicacion": "2026-12-18T22:00:00",
        "resumen": "Taiwan reports increased Chinese military activity near the strait.",
        "url_original": "https://test.com/china-taiwan",
        "categoria": "geopolítica",
    },
    {
        "id": "test_005",
        "titulo": "Germany announces new climate policy framework",
        "fuente": "DW (Deutsche Welle)",
        "fecha_publicacion": "2026-12-18T15:00:00",
        "resumen": "Germany's coalition government agrees on ambitious climate targets.",
        "url_original": "https://test.com/germany-climate",
        "categoria": "política",
    },
    {
        "id": "test_006",
        "titulo": "United Nations warns of humanitarian crisis in Gaza",
        "fuente": "Al Jazeera",
        "fecha_publicacion": "2026-12-18T12:00:00",
        "resumen": "The UN calls for immediate ceasefire and humanitarian access.",
        "url_original": "https://test.com/un-gaza",
        "categoria": "conflictos internacionales",
    },
    {
        "id": "test_007",
        "titulo": "Artificial intelligence revolution in healthcare",
        "fuente": "BBC World",
        "fecha_publicacion": "2026-12-17T20:00:00",
        "resumen": "AI technology is transforming medical diagnosis and treatment.",
        "url_original": "https://test.com/ai-healthcare",
        "categoria": "tecnología",
    },
]

# =============================================================================
# Noticias de prueba SIN fecha (como DW)
# =============================================================================

NOTICIAS_SIN_FECHA = [
    {
        "id": "test_008",
        "titulo": "A new era for United Nations peacekeeping missions",
        "fuente": "DW (Deutsche Welle)",
        "fecha_publicacion": None,
        "resumen": "Analysis of UN peacekeeping operations around the world.",
        "url_original": "https://test.com/un-peacekeeping",
        "categoria": "conflictos internacionales",
    },
    {
        "id": "test_009",
        "titulo": "Russia and NATO: Understanding the new cold war",
        "fuente": "DW (Deutsche Welle)",
        "fecha_publicacion": None,
        "resumen": "A comprehensive analysis of Russia-NATO relations.",
        "url_original": "https://test.com/russia-nato",
        "categoria": "geopolítica",
    },
    {
        "id": "test_010",
        "titulo": "War and peace in the 21st century",
        "fuente": "DW (Deutsche Welle)",
        "fecha_publicacion": None,
        "resumen": "How conflicts have evolved in the modern era.",
        "url_original": "https://test.com/war-peace",
        "categoria": "filosofía",
    },
]

# =============================================================================
# Noticias duplicadas (mismo título, misma fuente)
# =============================================================================

NOTICIAS_DUPLICADAS = [
    {
        "id": "dup_001",
        "titulo": "Ukraine war escalates as Russia launches new offensive",
        "fuente": "BBC World",
        "fecha_publicacion": "2026-12-19T10:00:00",
        "resumen": "Russian forces have launched a major offensive in eastern Ukraine.",
        "url_original": "https://test.com/ukraine-war-dup1",
        "categoria": "conflictos internacionales",
    },
    {
        "id": "dup_002",
        "titulo": "Middle East peace talks resume in Cairo",
        "fuente": "BBC World",
        "fecha_publicacion": "2026-12-19T08:00:00",
        "resumen": "Diplomatic efforts continue in the Middle East region.",
        "url_original": "https://test.com/middle-east-talks",
        "categoria": "geopolítica",
    },
    # Este ES duplicado (mismo título+fuente que test_003)
    {
        "id": "dup_003",
        "titulo": "Middle East peace talks resume in Cairo",
        "fuente": "BBC World",
        "fecha_publicacion": "2026-12-19T08:01:00",
        "resumen": "Diplomatic efforts continue.",
        "url_original": "https://test.com/middle-east-talks-dup",
        "categoria": "geopolítica",
    },
]

# =============================================================================
# Todas las noticias combinadas (para pruebas de orden)
# =============================================================================

TODAS_LAS_NOTICIAS = NOTICIAS_CON_FECHA + NOTICIAS_SIN_FECHA