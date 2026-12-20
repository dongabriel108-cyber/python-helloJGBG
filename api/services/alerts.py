"""
Servicio de Alertas Temáticas - Agente de Noticias y Pensamiento

Gestiona alertas configurables por el usuario que vigilan temas
específicos en las noticias RSS entrantes.

Cuando se ejecuta una comprobación, se consulta el servicio de noticias
y se detectan novedades que coincidan con el tema vigilado.

Formato del archivo CSV (data/alerts.csv):
  - ID único generado automáticamente (UUID-like secuencial)
  - Identificador de usuario
  - Tema vigilado
  - Región opcional
  - Estado (activo/inactivo)
  - Fecha de creación ISO 8601
  - Fecha de última comprobación ISO 8601

Formato del archivo CSV (data/alerts_history.csv):
  - ID de la alerta
  - ID de noticia (para evitar notificaciones repetidas)
  - Título de la noticia
  - URL de la noticia
  - Fecha de detección

Seguridad:
  - Escritura atómica con archivo temporal + rename.
  - Separación por usuario.
  - Evita duplicados de alertas (mismo usuario + tema + región).
  - Evita notificaciones repetidas sobre la misma noticia.
"""

import csv
import os
import shutil
import tempfile
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException

# =============================================================================
# Constantes
# =============================================================================

RUTA_ALERTS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "data",
    "alerts.csv",
)

RUTA_HISTORY = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "data",
    "alerts_history.csv",
)

CAMPOS_ALERTS = [
    "ID",
    "UsuarioID",
    "Tema",
    "Region",
    "Activo",
    "FechaCreacion",
    "UltimaComprobacion",
]

CAMPOS_HISTORY = [
    "AlertaID",
    "NoticiaID",
    "Titulo",
    "URL",
    "FechaDeteccion",
]


# =============================================================================
# Funciones auxiliares de archivo
# =============================================================================

def _generar_id(ids_existentes: set[str], prefijo: str = "A") -> str:
    """
    Genera un ID secuencial único.
    """
    if not ids_existentes:
        return f"{prefijo}-001"
    numeros = []
    for id_str in ids_existentes:
        try:
            num = int(id_str.split("-")[1])
            numeros.append(num)
        except (IndexError, ValueError):
            continue
    siguiente = max(numeros) + 1 if numeros else 1
    return f"{prefijo}-{siguiente:03d}"


def _leer_csv(ruta: str) -> list[dict]:
    """
    Lee un archivo CSV y devuelve todas las filas como lista de diccionarios.
    """
    if not os.path.exists(ruta):
        return []
    try:
        with open(ruta, mode="r", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    except (csv.Error, IOError) as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al leer {ruta}: {e}",
        )


def _escribir_csv(ruta: str, filas: list[dict], campos: list[str]) -> None:
    """
    Escribe la lista de diccionarios al CSV usando escritura atómica.
    """
    try:
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        fd, ruta_temp = tempfile.mkstemp(
            suffix=".csv",
            prefix=os.path.basename(ruta).replace(".csv", "_"),
            dir=os.path.dirname(ruta),
        )
        with os.fdopen(fd, mode="w", encoding="utf-8", newline="") as f:
            escritor = csv.DictWriter(f, fieldnames=campos)
            escritor.writeheader()
            for fila in filas:
                escritor.writerow(fila)
        shutil.move(ruta_temp, ruta)
    except (OSError, csv.Error) as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al escribir {ruta}: {e}",
        )


def _ids_existentes(filas: list[dict]) -> set[str]:
    """Extrae el conjunto de IDs de una lista de filas."""
    return {f["ID"] for f in filas if f.get("ID")}


def _ahora_iso() -> str:
    """Devuelve la fecha/hora actual en formato ISO 8601."""
    return datetime.now(timezone.utc).isoformat()


# =============================================================================
# Operaciones CRUD - Alertas
# =============================================================================

def crear_alerta(
    usuario_id: str,
    tema: str,
    region: Optional[str] = None,
) -> dict:
    """
    Crea una nueva alerta temática.

    Evita duplicados: misma combinación usuario_id + tema (+ región).
    Devuelve la alerta creada.
    """
    filas = _leer_csv(RUTA_ALERTS)
    tema_lower = tema.lower().strip()
    region_lower = region.lower().strip() if region else None

    for fila in filas:
        if fila.get("UsuarioID", "") != usuario_id:
            continue
        if fila.get("Tema", "").lower().strip() != tema_lower:
            continue
        fila_region = fila.get("Region", "").lower().strip() if fila.get("Region") else None
        if fila_region != region_lower:
            continue
        raise HTTPException(
            status_code=409,
            detail=(
                f"Ya existe una alerta para el tema '{tema}'"
                f"{' en ' + region if region else ''}"
                f" del usuario '{usuario_id}'"
            ),
        )

    ahora = _ahora_iso()
    nuevo_id = _generar_id(_ids_existentes(filas))
    nueva_fila = {
        "ID": nuevo_id,
        "UsuarioID": usuario_id,
        "Tema": tema,
        "Region": region or "",
        "Activo": "activo",
        "FechaCreacion": ahora,
        "UltimaComprobacion": ahora,
    }
    filas.append(nueva_fila)
    _escribir_csv(RUTA_ALERTS, filas, CAMPOS_ALERTS)
    return nueva_fila


def listar_alertas(usuario_id: Optional[str] = None) -> list[dict]:
    """
    Lista todas las alertas, opcionalmente filtradas por usuario.

    Si no se especifica usuario, devuelve todas las alertas.
    """
    filas = _leer_csv(RUTA_ALERTS)
    if usuario_id:
        filas = [f for f in filas if f.get("UsuarioID", "") == usuario_id]
    filas.sort(key=lambda r: r.get("FechaCreacion", ""), reverse=True)
    return filas


def eliminar_alerta(alerta_id: str, usuario_id: str) -> dict:
    """
    Elimina una alerta por su ID, verificando que pertenezca al usuario.
    """
    filas = _leer_csv(RUTA_ALERTS)
    encontrado = None
    filas_restantes = []

    for fila in filas:
        if fila.get("ID") == alerta_id:
            if fila.get("UsuarioID", "") != usuario_id:
                raise HTTPException(
                    status_code=403,
                    detail=f"La alerta '{alerta_id}' no pertenece al usuario '{usuario_id}'",
                )
            encontrado = fila
        else:
            filas_restantes.append(fila)

    if encontrado is None:
        raise HTTPException(
            status_code=404,
            detail=f"Alerta '{alerta_id}' no encontrada",
        )

    _escribir_csv(RUTA_ALERTS, filas_restantes, CAMPOS_ALERTS)
    return encontrado


# =============================================================================
# Comprobación de alertas contra noticias RSS
# =============================================================================

def _noticias_ya_enviadas(alerta_id: str) -> set[str]:
    """
    Obtiene el conjunto de noticia IDs ya registradas en el historial
    para una alerta determinada.

    Esto evita notificar dos veces la misma noticia.
    """
    filas = _leer_csv(RUTA_HISTORY)
    return {
        f["NoticiaID"] for f in filas
        if f.get("AlertaID", "") == alerta_id
    }


def _registrar_noticia_enviada(
    alerta_id: str,
    noticia_id: str,
    titulo: str,
    url: str,
) -> None:
    """
    Registra una noticia como ya notificada para una alerta.
    Solo se registra después de que se ha preparado para entrega.
    """
    filas = _leer_csv(RUTA_HISTORY)
    filas.append({
        "AlertaID": alerta_id,
        "NoticiaID": noticia_id,
        "Titulo": titulo,
        "URL": url,
        "FechaDeteccion": _ahora_iso(),
    })
    _escribir_csv(RUTA_HISTORY, filas, CAMPOS_HISTORY)


async def comprobar_alertas(
    usuario_id: Optional[str] = None,
) -> list[dict]:
    """
    Comprueba todas las alertas activas contra las noticias RSS disponibles.

    Para cada alerta activa, busca noticias cuyo título o resumen contengan
    el tema vigilado. Las noticias que ya han sido notificadas no se incluyen.

    Actualiza la fecha de última comprobación de cada alerta.

    Args:
        usuario_id: Si se especifica, solo comprueba alertas de ese usuario.
    """
    from api.services.news import obtener_noticias

    alertas = listar_alertas(usuario_id)
    alertas_activas = [a for a in alertas if a.get("Activo", "") == "activo"]

    if not alertas_activas:
        return []

    # Obtener todas las noticias recientes (de todas las fuentes, máximo 100)
    noticias_recientes = await obtener_noticias(
        limite=100, topic=None, region=None
    )
    resultados = []

    for alerta in alertas_activas:
        alerta_id = alerta["ID"]
        tema = alerta.get("Tema", "").lower()
        region = alerta.get("Region", "").lower() if alerta.get("Region") else ""

        ya_enviadas = _noticias_ya_enviadas(alerta_id)
        noticias_nuevas = []

        for noticia in noticias_recientes:
            titulo = (noticia.get("titulo", "") or "").lower()
            resumen = (noticia.get("resumen", "") or "").lower()
            contenido = titulo + " " + resumen

            # Coincidencia del tema
            if tema not in contenido:
                continue

            # Si hay región, debe coincidir
            if region and region not in contenido:
                continue

            noticia_id = noticia.get("id", "")
            if noticia_id in ya_enviadas:
                continue  # Ya notificada

            noticias_nuevas.append({
                "id": noticia_id,
                "titulo": noticia.get("titulo", ""),
                "url": noticia.get("url_original", ""),
            })

            # Registrar como ya enviada (para evitar duplicados)
            _registrar_noticia_enviada(
                alerta_id=alerta_id,
                noticia_id=noticia_id,
                titulo=noticia.get("titulo", ""),
                url=noticia.get("url_original", ""),
            )

        # Actualizar la fecha de última comprobación
        _actualizar_ultima_comprobacion(alerta_id)

        resultados.append({
            "alerta_id": alerta_id,
            "tema": alerta.get("Tema", ""),
            "nuevas_noticias": len(noticias_nuevas),
            "noticias": noticias_nuevas,
        })

    return resultados


def _actualizar_ultima_comprobacion(alerta_id: str) -> None:
    """
    Actualiza el campo UltimaComprobacion de una alerta.
    """
    filas = _leer_csv(RUTA_ALERTS)
    ahora = _ahora_iso()
    for fila in filas:
        if fila.get("ID") == alerta_id:
            fila["UltimaComprobacion"] = ahora
            break
    _escribir_csv(RUTA_ALERTS, filas, CAMPOS_ALERTS)


def obtener_herramienta_groq() -> dict:
    """
    Devuelve la definición de herramienta Groq para consultar alertas.
    """
    from api.models import obtener_herramienta_groq_alertas
    return obtener_herramienta_groq_alertas()