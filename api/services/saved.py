"""
Servicio de Noticias Guardadas - Agente de Noticias y Pensamiento

Gestiona el almacenamiento persistente de noticias y reflexiones
que los usuarios desean conservar para consulta posterior.

Formato del archivo CSV (data/saved.csv):
  - ID único generado automáticamente (UUID-like secuencial)
  - Identificador de usuario
  - Título
  - URL opcional
  - Categoría
  - Fuente
  - Nota personal
  - Tipo: noticia o reflexión
  - Fecha de creación ISO 8601

Seguridad:
  - Escritura atómica: se escribe a un archivo temporal y luego se renombra.
  - Separación por usuario: cada registro pertenece a un usuario_id.
  - Validación de duplicados: misma combinación usuario + título no se repite.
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

RUTA_CSV = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "data",
    "saved.csv",
)

CAMPOS_CSV = [
    "ID",
    "UsuarioID",
    "Titulo",
    "URL",
    "Categoria",
    "Fuente",
    "NotaPersonal",
    "Tipo",
    "FechaCreacion",
]


# =============================================================================
# Funciones auxiliares de archivo
# =============================================================================

def _generar_id(ids_existentes: set[str]) -> str:
    """
    Genera un ID secuencial único basado en los IDs existentes.
    """
    if not ids_existentes:
        return "S-001"
    numeros = []
    for id_str in ids_existentes:
        try:
            num = int(id_str.split("-")[1])
            numeros.append(num)
        except (IndexError, ValueError):
            continue
    siguiente = max(numeros) + 1 if numeros else 1
    return f"S-{siguiente:03d}"


def _leer_csv() -> list[dict]:
    """
    Lee el archivo CSV y devuelve todas las filas como lista de diccionarios.
    Si el archivo no existe, devuelve lista vacía.
    """
    if not os.path.exists(RUTA_CSV):
        return []
    try:
        with open(RUTA_CSV, mode="r", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    except (csv.Error, IOError) as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al leer el archivo de guardados: {e}",
        )


def _escribir_csv(filas: list[dict]) -> None:
    """
    Escribe la lista de diccionarios al CSV usando escritura atómica:
    se escribe a un archivo temporal y luego se renombra.
    """
    try:
        os.makedirs(os.path.dirname(RUTA_CSV), exist_ok=True)
        fd, ruta_temp = tempfile.mkstemp(
            suffix=".csv",
            prefix="saved_",
            dir=os.path.dirname(RUTA_CSV),
        )
        with os.fdopen(fd, mode="w", encoding="utf-8", newline="") as f:
            escritor = csv.DictWriter(f, fieldnames=CAMPOS_CSV)
            escritor.writeheader()
            for fila in filas:
                escritor.writerow(fila)
        shutil.move(ruta_temp, RUTA_CSV)
    except (OSError, csv.Error) as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al escribir el archivo de guardados: {e}",
        )


def _ids_existentes(filas: list[dict]) -> set[str]:
    """Extrae el conjunto de IDs de una lista de filas."""
    return {f["ID"] for f in filas if f.get("ID")}


def _ahora_iso() -> str:
    """Devuelve la fecha/hora actual en formato ISO 8601."""
    return datetime.now(timezone.utc).isoformat()


# =============================================================================
# Operaciones CRUD
# =============================================================================

def guardar_noticia(
    usuario_id: str,
    titulo: str,
    categoria: str,
    fuente: str,
    tipo: str,
    url: Optional[str] = None,
    nota_personal: Optional[str] = None,
) -> dict:
    """
    Guarda una noticia o reflexión en el CSV.

    Evita duplicados: misma combinación usuario_id + título.
    Devuelve el registro creado como diccionario.
    """
    filas = _leer_csv()

    # Validar duplicado por usuario + título
    for fila in filas:
        if (fila.get("UsuarioID", "") == usuario_id
                and fila.get("Titulo", "").lower() == titulo.lower()):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Ya existe un registro con el título '{titulo}' "
                    f"para el usuario '{usuario_id}'"
                ),
            )

    nuevo_id = _generar_id(_ids_existentes(filas))
    nueva_fila = {
        "ID": nuevo_id,
        "UsuarioID": usuario_id,
        "Titulo": titulo,
        "URL": url or "",
        "Categoria": categoria,
        "Fuente": fuente,
        "NotaPersonal": nota_personal or "",
        "Tipo": tipo,
        "FechaCreacion": _ahora_iso(),
    }
    filas.append(nueva_fila)
    _escribir_csv(filas)
    return nueva_fila


def listar_guardados(
    usuario_id: Optional[str] = None,
    tipo: Optional[str] = None,
    categoria: Optional[str] = None,
    limite: int = 50,
) -> list[dict]:
    """
    Lista los registros guardados, opcionalmente filtrados por usuario.

    Args:
        usuario_id: Si se especifica, solo devuelve registros de ese usuario.
        tipo: Filtrar por tipo (noticia/reflexión).
        categoria: Filtrar por categoría.
        limite: Número máximo de resultados (default 50).
    """
    filas = _leer_csv()
    resultados = []

    for fila in filas:
        if usuario_id and fila.get("UsuarioID", "") != usuario_id:
            continue
        if tipo and fila.get("Tipo", "") != tipo:
            continue
        if categoria and fila.get("Categoria", "").lower() != categoria.lower():
            continue
        resultados.append(fila)

    # Ordenar descendente por fecha de creación (más recientes primero)
    resultados.sort(key=lambda r: r.get("FechaCreacion", ""), reverse=True)
    return resultados[:limite]


def eliminar_guardado(registro_id: str, usuario_id: str) -> dict:
    """
    Elimina un registro guardado por su ID, verificando que pertenezca al usuario.

    Devuelve el registro eliminado.
    """
    filas = _leer_csv()
    encontrado = None
    filas_restantes = []

    for fila in filas:
        if fila.get("ID") == registro_id:
            if fila.get("UsuarioID", "") != usuario_id:
                raise HTTPException(
                    status_code=403,
                    detail=(
                        f"El registro '{registro_id}' no pertenece "
                        f"al usuario '{usuario_id}'"
                    ),
                )
            encontrado = fila
        else:
            filas_restantes.append(fila)

    if encontrado is None:
        raise HTTPException(
            status_code=404,
            detail=f"Registro '{registro_id}' no encontrado",
        )

    _escribir_csv(filas_restantes)
    return encontrado


def obtener_herramienta_groq() -> dict:
    """
    Devuelve la definición de herramienta Groq para consultar guardados.
    Se importa desde models para mantener la coherencia.
    """
    from api.models import obtener_herramienta_groq_guardados
    return obtener_herramienta_groq_guardados()