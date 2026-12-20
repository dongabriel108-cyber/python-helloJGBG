"""
Aplicación principal FastAPI - Agente de Noticias y Pensamiento

Punto de entrada del servidor API. Configura la aplicación FastAPI,
los handlers de errores y las rutas disponibles.

Seguridad implementada:
  - Middleware de seguridad web (cabeceras CSP, rate limiting, etc.)
  - Autenticación mediante API key (cabecera X-API-Key)
  - CORS con lista explícita de orígenes permitidos
  - Límite de tamaño de solicitudes
  - Detección de path traversal e inyección de comandos
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from api.middleware import setup_security_middleware
from api.routes import router_principal
from api.routes.factcheck import router_factcheck
from api.routes.philosophy import router as router_filosofia
from api.routes.saved import router as router_guardados
from api.routes.alerts import router as router_alertas
from api.routes.agent import router as router_agent


# =============================================================================
# Creación de la aplicación FastAPI con metadatos
# =============================================================================
app = FastAPI(
    title="Agente de Noticias y Pensamiento",
    description="""
    API del Agente de Noticias y Pensamiento.
    Especializado en noticias internacionales, geopolítica, historia y filosofía.

    ## Autenticación
    La mayoría de los endpoints requieren autenticación mediante API key.
    Incluye la cabecera `X-API-Key` con tu token en todas las solicitudes.

    ## Seguridad
    - Rate limiting por IP y por sesión
    - Content-Security-Policy restrictiva
    - Protección contra XSS, CSRF, SSRF, path traversal e inyección
    - Validación temática del agente
    - Detección de jailbreak y fuga de información

    Endpoints disponibles:
      - GET  /health                 → Verificación del servidor
      - GET  /news/live              → Noticias internacionales en vivo
      - GET  /news/search            → Búsqueda por palabras clave
      - GET  /news/categories        → Categorías disponibles
      - POST /news/verify            → Verificar noticia (Fact-Checking)
      - GET  /news/verifications     → Historial de verificaciones
      - GET  /news/verifications/{id} → Detalle de verificación
      - GET  /philosophy/quote       → Buscar citas filosóficas
      - GET  /philosophy/authors     → Autores disponibles
      - GET  /philosophy/schools     → Escuelas filosóficas
      - GET  /philosophy/topics      → Temas disponibles
      - POST /saved                  → Guardar noticia/reflexión
      - GET  /saved                  → Listar registros guardados
      - DELETE /saved/{id}           → Eliminar registro guardado
      - POST /alerts                 → Crear alerta temática
      - GET  /alerts                 → Listar alertas
      - GET  /alerts/check           → Comprobar alertas vs noticias RSS
      - DELETE /alerts/{id}          → Eliminar alerta temática
      - POST /agent/chat             → Agent Loop conversacional
    """,
    version="0.2.0",
    contact={
        "name": "Agente de Noticias y Pensamiento",
    },
)


# =============================================================================
# Configuración de seguridad (middleware, CORS, cabeceras)
# =============================================================================
setup_security_middleware(app)


# =============================================================================
# Manejador global de excepciones no capturadas
# =============================================================================

@app.exception_handler(Exception)
async def error_general_handler(request: Request, exc: Exception):
    """
    Captura cualquier excepción no manejada por los endpoints
    y retorna una respuesta JSON estructurada.

    No incluye información confidencial en los mensajes de error.
    """
    return JSONResponse(
        status_code=500,
        content={
            "error": "Error interno del servidor",
            "detalle": (
                "Ocurrió un error inesperado. Si el problema persiste, "
                "contacta al administrador."
            ),
        },
    )


# =============================================================================
# Incluir rutas
# =============================================================================
app.include_router(router_principal)
app.include_router(router_factcheck)
app.include_router(router_filosofia)
app.include_router(router_guardados)
app.include_router(router_alertas)
app.include_router(router_agent)


# =============================================================================
# Servir interfaz gráfica (StaticFiles al final para que las rutas API
# tengan prioridad sobre el catch-all de "")
# =============================================================================
app.mount("/", StaticFiles(directory="web", html=True), name="web")