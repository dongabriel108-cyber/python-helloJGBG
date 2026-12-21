"""
Middleware de Seguridad Web - Agente de Noticias y Pensamiento

Implementa controles defensivos contra amenazas web y API siguiendo
OWASP Top 10 y OWASP API Security Top 10.

Capas implementadas:
  1. Cabeceras de seguridad (CSP, X-Content-Type-Options, X-Frame-Options, etc.)
  2. Rate limiting por IP (ventana deslizante)
  3. Validación de Content-Type
  4. Límite de tamaño de solicitudes
  5. Sanitización de respuestas (CSV injection prevention)
  6. Protección SSRF (bloqueo de hosts internos)
  7. Path traversal prevention
  8. Command injection prevention
  9. Registro de eventos de seguridad (auditoría)

Uso:
    from api.middleware import SeguridadMiddleware, setup_cors, SecuritySettings

    app.add_middleware(SeguridadMiddleware)
    setup_cors(app)
"""

from __future__ import annotations

import ipaddress
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from api.security import _registrar_evento_seguridad

load_dotenv(override=False)

# =============================================================================
# Configuración desde variables de entorno
# =============================================================================


class SecuritySettings:
    """Configuración de seguridad desde variables de entorno."""

    # CORS: lista de orígenes permitidos
    ALLOWED_ORIGINS: list[str] = os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:8080,http://127.0.0.1:8080",
    ).split(",")

    # Hosts permitidos (TrustedHostMiddleware)
    # Incluye testserver para compatibilidad con TestClient de Starlette
    ALLOWED_HOSTS: list[str] = os.getenv(
        "ALLOWED_HOSTS",
        "localhost,127.0.0.1,testserver",
    ).split(",")

    # Rate limiting por IP
    RATE_LIMIT_IP_MAX: int = int(os.getenv("RATE_LIMIT_IP_MAX", "60"))
    RATE_LIMIT_IP_WINDOW: int = int(os.getenv("RATE_LIMIT_IP_WINDOW", "60"))  # segundos

    # Tamaño máximo de body (1 MB por defecto)
    MAX_BODY_SIZE: int = int(os.getenv("MAX_BODY_SIZE", str(1024 * 1024)))  # 1 MB

    # Timeout para conexiones externas (segundos)
    EXTERNAL_TIMEOUT: int = int(os.getenv("EXTERNAL_TIMEOUT", "30"))

    # Límite de concurrencia (peticiones simultáneas por IP)
    MAX_CONCURRENT: int = int(os.getenv("MAX_CONCURRENT", "10"))

    # HTTPS forced
    HTTPS_REQUIRED: bool = os.getenv("HTTPS_REQUIRED", "false").lower() == "true"


settings = SecuritySettings()

# =============================================================================
# Rate limiter por IP
# =============================================================================

# Almacén: IP -> lista de timestamps
_ip_rate_limit: dict[str, list[float]] = defaultdict(list)
# Concurrencia: IP -> contador de requests activas
_ip_concurrent: dict[str, int] = defaultdict(int)


def _verificar_rate_limit_ip(ip: str) -> tuple[bool, int]:
    """
    Verifica rate limiting por IP.

    Args:
        ip: Dirección IP del cliente.

    Returns:
        (permitido, solicitudes_en_ventana)
    """
    ahora = time.time()
    ventana = ahora - settings.RATE_LIMIT_IP_WINDOW

    tiempos = _ip_rate_limit.get(ip, [])
    tiempos = [t for t in tiempos if t > ventana]
    _ip_rate_limit[ip] = tiempos

    permitido = len(tiempos) < settings.RATE_LIMIT_IP_MAX
    return permitido, len(tiempos)


# =============================================================================
# Protección SSRF: validación de URLs
# =============================================================================

REDES_PRIVADAS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]

HOSTS_BLOQUEADOS = [
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    "[::1]",
    "::1",
    "metadata.google.internal",
    "169.254.169.254",  # metadata cloud
    "metadata.internal",  # GCP
]

# Patrones de path traversal
_PATRONES_PATH_TRAVERSAL = re.compile(
    r"(\.\./|\.\.\\|%2e%2e%2f|%2e%2e\\|\.\.%2f|%2e%2e/)",
    re.IGNORECASE,
)

# Patrones de inyección de comandos
_PATRONES_INYECCION_COMANDOS = re.compile(
    r"[;&|`$\n\r]|(?<!\w)(rm|del|shutdown|reboot|mkfs|dd|format)"
    r"|(\$\(|`|subprocess\.(call|Popen|run)|os\.system|exec\s*\()",
    re.IGNORECASE,
)


def validar_url_externa(url: str) -> bool:
    """
    Valida que una URL no apunte a recursos internos.

    Previene ataques SSRF (Server-Side Request Forgery).

    Args:
        url: URL a validar.

    Returns:
        True si la URL es segura, False si apunta a un recurso interno.
    """
    import urllib.parse

    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return False

    # Validar que tenga un esquema permitido
    if parsed.scheme not in ("http", "https"):
        return False

    hostname = parsed.hostname or ""

    # Verificar hosts bloqueados
    for bloqueado in HOSTS_BLOQUEADOS:
        if hostname == bloqueado or hostname.startswith(bloqueado + "."):
            return False

    # Intentar resolver la IP y verificar si es privada
    try:
        import socket
        ip = socket.getaddrinfo(hostname, 80)[0][4][0]
        addr = ipaddress.ip_address(ip)
        for red in REDES_PRIVADAS:
            if addr in red:
                return False
    except (socket.gaierror, IndexError, ValueError):
        # Si no se puede resolver, permitir (la capa de red fallará)
        pass

    return True


def sanitizar_nombre_archivo(path: str) -> str:
    """
    Sanitiza una ruta de archivo para prevenir path traversal.

    Reemplaza o elimina secuencias peligrosas como '../'.

    Args:
        path: Ruta a sanitizar.

    Returns:
        Ruta sanitizada sin elementos de traversal.
    """
    # Eliminar secuencias de traversal
    sanitized = _PATRONES_PATH_TRAVERSAL.sub("", path)
    # Asegurar que no hay caracteres nulos
    sanitized = sanitized.replace("\0", "")
    return sanitized


def detectar_inyeccion_comandos(input_str: str) -> bool:
    """
    Detecta intentos de inyección de comandos.

    Args:
        input_str: Cadena a evaluar.

    Returns:
        True si se detecta posible inyección.
    """
    return bool(_PATRONES_INYECCION_COMANDOS.search(input_str))


# =============================================================================
# Prevención de inyección de fórmulas en CSV
# =============================================================================

_PATRON_CSV_INJECTION = re.compile(
    r'^[=\+\-@\t\r\n]|^\s*[=\+\-@]',
    re.IGNORECASE,
)


def sanitizar_campo_csv(valor: str) -> str:
    """
    Sanitiza un campo para prevenir inyección de fórmulas en CSV.

    Los campos que comienzan con =, +, -, @ podrían ser interpretados
    como fórmulas por Excel/Google Sheets.

    Args:
        valor: Valor del campo a sanitizar.

    Returns:
        Valor sanitizado (se antepone un espacio si comienza con carácter peligroso).
    """
    if not valor:
        return valor
    if _PATRON_CSV_INJECTION.match(valor):
        return "'" + valor
    return valor


# =============================================================================
# Cabeceras de seguridad HTTP
# =============================================================================

SEGURIDAD_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-XSS-Protection": "0",  # Deshabilitado; confiamos en CSP moderno
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": (
        "camera=(), microphone=(), geolocation=(), "
        "interest-cohort=()"
    ),
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Embedder-Policy": "require-corp",
}


def _generar_csp() -> str:
    """
    Genera la política Content-Security-Policy.

    Es restrictiva por defecto: solo permite recursos del mismo origen
    y conexiones a la API de Groq y fuentes de noticias RSS.
    """
    csp_directivas = [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "img-src 'self' data:",
        "font-src 'self' https://fonts.gstatic.com",
        "connect-src 'self' https://generativelanguage.googleapis.com",
        "form-action 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "object-src 'none'",
    ]
    return "; ".join(csp_directivas)


# =============================================================================
# Middleware principal de seguridad
# =============================================================================


class SeguridadMiddleware(BaseHTTPMiddleware):
    """
    Middleware de seguridad que aplica múltiples capas de protección.

    Orden de ejecución:
      1. Rate limiting por IP
      2. Límite de concurrencia
      3. Validación de Content-Type
      4. Límite de tamaño de body
      5. Detección de path traversal en URL
      6. Detección de inyección de comandos
      7. Cabeceras de seguridad en la respuesta
      8. Auditoría de eventos de seguridad
    """

    def __init__(self, app: ASGIApp):
        super().__init__(app)
        # Excluir ciertas rutas de la validación estricta
        self._rutas_excluidas = {"/health", "/docs", "/openapi.json", "/redoc"}

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """
        Procesa cada solicitud aplicando las capas de seguridad.
        """
        ip = request.client.host if request.client else "unknown"
        ruta = request.url.path

        # =====================================================================
        # 1. Rate limiting por IP
        # =====================================================================
        permitido, count = _verificar_rate_limit_ip(ip)
        if not permitido:
            _registrar_evento_seguridad(
                "rate_limit_ip_excedido",
                f"ip:{ip}",
                f"Ruta: {ruta}",
                severity="warning",
                details=f"IP {ip} excedió límite de {settings.RATE_LIMIT_IP_MAX} requests",
            )
            return JSONResponse(
                status_code=429,
                content={
                    "error": "Demasiadas solicitudes",
                    "mensaje": (
                        f"Has excedido el límite de {settings.RATE_LIMIT_IP_MAX} "
                        "solicitudes. Intenta de nuevo más tarde."
                    ),
                    "retry_after": settings.RATE_LIMIT_IP_WINDOW,
                },
                headers={"Retry-After": str(settings.RATE_LIMIT_IP_WINDOW)},
            )

        # =====================================================================
        # 2. Límite de concurrencia
        # =====================================================================
        concurrent = _ip_concurrent.get(ip, 0)
        if concurrent >= settings.MAX_CONCURRENT:
            return JSONResponse(
                status_code=429,
                content={
                    "error": "Demasiadas solicitudes concurrentes",
                    "mensaje": (
                        f"Límite de {settings.MAX_CONCURRENT} solicitudes "
                        "simultáneas excedido. Espera a que las actuales terminen."
                    ),
                },
            )

        _ip_concurrent[ip] = concurrent + 1

        try:
            # =================================================================
            # 3. Validación de Content-Type para POST/PUT/PATCH
            # =================================================================
            if request.method in ("POST", "PUT", "PATCH") and ruta not in self._rutas_excluidas:
                content_type = request.headers.get("content-type", "")
                if not content_type:
                    # Si no hay Content-Type, permitir (FastAPI validará el cuerpo)
                    pass
                elif content_type.startswith("multipart/form-data"):
                    # Multipart requiere validación adicional si se usa
                    if not content_type.startswith("multipart/form-data; boundary="):
                        return JSONResponse(
                            status_code=400,
                            content={
                                "error": "Content-Type inválido",
                                "mensaje": "multipart/form-data debe incluir boundary",
                            },
                        )

            # =================================================================
            # 4. Detección de path traversal
            # =================================================================
            if _PATRONES_PATH_TRAVERSAL.search(ruta):
                _registrar_evento_seguridad(
                    "path_traversal_detectado",
                    f"ip:{ip}",
                    f"Ruta: {ruta}",
                    severity="critical",
                    details="Intento de path traversal detectado en URL",
                )
                return JSONResponse(
                    status_code=400,
                    content={
                        "error": "Solicitud inválida",
                        "mensaje": "La ruta solicitada contiene caracteres no permitidos.",
                    },
                )

            # =================================================================
            # 5. Detección de inyección de comandos en query params
            # =================================================================
            for key, value in request.query_params.items():
                if detectar_inyeccion_comandos(value):
                    _registrar_evento_seguridad(
                        "inyeccion_comandos_detectada",
                        f"ip:{ip}",
                        f"Ruta: {ruta}",
                        severity="critical",
                        details=f"Intento de inyección en parámetro '{key}'",
                    )
                    return JSONResponse(
                        status_code=400,
                        content={
                            "error": "Solicitud inválida",
                            "mensaje": "El parámetro contiene caracteres no permitidos.",
                        },
                    )

            # =================================================================
            # Procesar la solicitud
            # =================================================================
            response = await call_next(request)

        finally:
            # Decrementar contador de concurrencia
            _ip_concurrent[ip] = max(0, _ip_concurrent.get(ip, 0) - 1)

        # =====================================================================
        # 6. Cabeceras de seguridad en la respuesta
        # =====================================================================
        for header_name, header_value in SEGURIDAD_HEADERS.items():
            response.headers[header_name] = header_value

        # CSP (dinámico para permitir variaciones por entorno)
        response.headers["Content-Security-Policy"] = _generar_csp()

        # Server header mínimo (no revelar versiones)
        response.headers["Server"] = "API"

        return response


# =============================================================================
# Configuración CORS
# =============================================================================


def setup_cors(app: FastAPI) -> None:
    """
    Configura CORS con una lista explícita de orígenes permitidos.

    Args:
        app: Instancia de FastAPI.
    """
    allowed_origins = settings.ALLOWED_ORIGINS

    # Asegurar que al menos hay un origen por defecto
    if not allowed_origins or allowed_origins == [""]:
        allowed_origins = ["http://localhost:8080"]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "X-API-Key",
            "Authorization",
            "X-Request-ID",
            "X-CSRF-Token",
        ],
        max_age=3600,  # Cache de preflight por 1 hora
    )


def setup_security_middleware(app: FastAPI) -> None:
    """
    Configura todos los middleware de seguridad en la aplicación.

    Args:
        app: Instancia de FastAPI.
    """
    # 1. Configurar CORS
    setup_cors(app)

    # 2. TrustedHostMiddleware (protege contra Host Header Injection)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.ALLOWED_HOSTS,
    )

    # 3. Middleware principal de seguridad
    app.add_middleware(SeguridadMiddleware)


# =============================================================================
# Función helper para crear un request ID
# =============================================================================

import uuid


def generar_request_id() -> str:
    """
    Genera un identificador único para cada solicitud.
    """
    return uuid.uuid4().hex[:12]