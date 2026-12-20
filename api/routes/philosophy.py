"""
Rutas de la API para el módulo de Filosofía.

Endpoints:
  - GET /philosophy/quote     -> Busca citas por autor, escuela y/o tema
  - GET /philosophy/authors   -> Lista todos los autores disponibles
  - GET /philosophy/schools   -> Lista todas las escuelas/corrientes
  - GET /philosophy/topics    -> Lista todos los temas disponibles
  - GET /philosophy/tool      -> Devuelve la definición de la herramienta Groq
"""

from fastapi import APIRouter, Query, HTTPException
from typing import Optional

from api.services.philosophy import (
    buscar_citas,
    obtener_autores,
    obtener_escuelas,
    obtener_temas,
    obtener_herramienta_groq,
)
from api.models import (
    CitaFilosofica,
    AutoresResponse,
    EscuelasResponse,
    TemasResponse,
    CitasResponse,
)

router = APIRouter(prefix="/philosophy", tags=["philosophy"])


@router.get("/quote", response_model=CitasResponse, response_model_by_alias=False)
async def get_quote(
    author: Optional[str] = Query(
        None, description="Filtrar por autor (parcial o completo)"
    ),
    school: Optional[str] = Query(
        None, description="Filtrar por escuela o corriente filosófica"
    ),
    topic: Optional[str] = Query(
        None, description="Filtrar por tema"
    ),
    limit: int = Query(
        10, ge=1, le=50, description="Número máximo de resultados"
    ),
):
    """
    Busca citas filosóficas filtrando por autor, escuela y/o tema.

    Si no se especifica ningún filtro, devuelve una selección aleatoria
    de citas de la base de datos.
    """
    resultados = buscar_citas(
        autor=author,
        escuela=school,
        tema=topic,
        limite=limit,
    )

    if not resultados:
        # No es error 404: simplemente no hay coincidencias
        return CitasResponse(total=0, citas=[])

    citas_modelo = [_dict_a_cita(r) for r in resultados]
    return CitasResponse(total=len(citas_modelo), citas=citas_modelo)


@router.get("/authors", response_model=AutoresResponse)
async def get_authors():
    """
    Devuelve la lista completa de autores/filósofos disponibles.
    """
    autores = obtener_autores()
    return AutoresResponse(total=len(autores), autores=autores)


@router.get("/schools", response_model=EscuelasResponse)
async def get_schools():
    """
    Devuelve la lista completa de escuelas o corrientes filosóficas.
    """
    escuelas = obtener_escuelas()
    return EscuelasResponse(total=len(escuelas), escuelas=escuelas)


@router.get("/topics", response_model=TemasResponse)
async def get_topics():
    """
    Devuelve la lista completa de temas disponibles.
    """
    temas = obtener_temas()
    return TemasResponse(total=len(temas), temas=temas)


@router.get("/tool")
async def get_tool():
    """
    Devuelve la definición de la herramienta Groq para filosofía,
    lista para ser utilizada en el Agent Loop.
    """
    herramienta = obtener_herramienta_groq()
    return {"herramienta": herramienta}


# ---------------------------------------------------------------------------
# Función auxiliar
# ---------------------------------------------------------------------------

def _dict_a_cita(d: dict) -> CitaFilosofica:
    """Convierte un diccionario del CSV a un modelo CitaFilosofica."""
    return CitaFilosofica(
        id=d.get("ID", ""),
        autor=d.get("Autor", ""),
        corriente=d.get("Corriente", ""),
        tema=d.get("Tema", ""),
        obra=d.get("Obra", ""),
        referencia=d.get("Referencia", ""),
        cita=d.get("Cita/Paráfrasis", ""),
        tipo=d.get("Tipo", ""),
        explicacion=d.get("Explicación", ""),
        aplicacion=d.get("Aplicación", ""),
    )