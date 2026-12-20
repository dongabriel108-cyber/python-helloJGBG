"""
Servicio de filosofía: carga y consulta de citas filosóficas desde CSV.

Proporciona funciones para:
  - Cargar la base de datos de citas desde data/philosophy.csv
  - Buscar citas por autor, escuela filosófica y tema
  - Obtener listas de autores y escuelas disponibles
  - Definir la herramienta Groq para el Agent Loop

Formato del CSV:
  ID;Autor;Corriente;Tema;Obra;Referencia;Cita/Paráfrasis;Tipo;Explicación;Aplicación
"""

from __future__ import annotations

import csv
import os
import random
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

RUTA_CSV = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "data",
    "philosophy.csv",
)

_HERRAMIENTA_FILOSOFIA: Optional[dict[str, Any]] = None


# ---------------------------------------------------------------------------
# Carga de datos
# ---------------------------------------------------------------------------

def _cargar_csv() -> list[dict[str, str]]:
    """
    Carga todas las entradas del archivo CSV de filosofía.

    Returns:
        list[dict[str, str]]: Lista de entradas con claves normalizadas.
    """
    entradas: list[dict[str, str]] = []
    try:
        with open(RUTA_CSV, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter=";")
            for fila in reader:
                entrada = {
                    k.strip(): v.strip()
                    for k, v in fila.items()
                }
                if entrada.get("Autor") and entrada.get("Cita/Paráfrasis"):
                    entradas.append(entrada)
    except (FileNotFoundError, KeyError):
        pass
    return entradas


# Cache en memoria para evitar leer el CSV en cada request
_cache_entradas: Optional[list[dict[str, str]]] = None


def _obtener_entradas() -> list[dict[str, str]]:
    """Obtiene las entradas cacheadas o las carga desde CSV."""
    global _cache_entradas
    if _cache_entradas is None:
        _cache_entradas = _cargar_csv()
    return _cache_entradas


# ---------------------------------------------------------------------------
# Búsqueda
# ---------------------------------------------------------------------------

def buscar_citas(
    autor: Optional[str] = None,
    escuela: Optional[str] = None,
    tema: Optional[str] = None,
    limite: int = 20,
) -> list[dict[str, str]]:
    """
    Busca citas filosóficas filtrando por autor, escuela y/o tema.

    Los filtros son case-insensitive y hacen matching parcial (subcadena).
    Si no se especifica ningún filtro, devuelve una selección aleatoria.

    Args:
        autor: Nombre del autor (parcial o completo).
        escuela: Corriente filosófica (parcial o completo).
        tema: Tema de la cita (parcial o completo).
        limite: Número máximo de resultados (default 20).

    Returns:
        list[dict[str, str]]: Entradas que coinciden con los filtros.
    """
    entradas = _obtener_entradas()
    if not entradas:
        return []

    if not autor and not escuela and not tema:
        seleccion = random.sample(
            entradas, min(limite, len(entradas))
        )
        return seleccion

    resultados: list[dict[str, str]] = []

    for entrada in entradas:
        coincide = True

        if autor:
            autor_entrada = (entrada.get("Autor") or "").lower()
            if autor.lower() not in autor_entrada:
                coincide = False

        if coincide and escuela:
            escuela_entrada = (entrada.get("Corriente") or "").lower()
            if escuela.lower() not in escuela_entrada:
                coincide = False

        if coincide and tema:
            tema_entrada = (entrada.get("Tema") or "").lower()
            if tema.lower() not in tema_entrada:
                coincide = False

        if coincide:
            resultados.append(entrada)

    return resultados[:limite]


def obtener_autores() -> list[str]:
    """
    Obtiene la lista de autores disponibles ordenados alfabéticamente.

    Returns:
        list[str]: Nombres de autores únicos.
    """
    entradas = _obtener_entradas()
    autores: set[str] = set()
    for e in entradas:
        if autor := e.get("Autor"):
            autores.add(autor)
    return sorted(autores)


def obtener_escuelas() -> list[str]:
    """
    Obtiene la lista de corrientes filosóficas disponibles ordenadas.

    Returns:
        list[str]: Nombres de escuelas/corrientes únicas.
    """
    entradas = _obtener_entradas()
    escuelas: set[str] = set()
    for e in entradas:
        if escuela := e.get("Corriente"):
            escuelas.add(escuela)
    return sorted(escuelas)


def obtener_temas() -> list[str]:
    """
    Obtiene la lista de temas disponibles ordenados alfabéticamente.

    Returns:
        list[str]: Temas únicos.
    """
    entradas = _obtener_entradas()
    temas: set[str] = set()
    for e in entradas:
        if tema := e.get("Tema"):
            temas.add(tema)
    return sorted(temas)


# ---------------------------------------------------------------------------
# Herramienta Groq para Agent Loop
# ---------------------------------------------------------------------------

def obtener_herramienta_groq() -> dict[str, Any]:
    """
    Define la herramienta de filosofía para el Agent Loop de Groq.

    Esta herramienta permite al agente de IA consultar la base de datos
    de filosofía y obtener citas, autores y escuelas para enriquecer
    sus respuestas con sustento filosófico.

    Returns:
        dict: Especificación de herramienta en formato Groq function calling.
    """
    global _HERRAMIENTA_FILOSOFIA
    if _HERRAMIENTA_FILOSOFIA is not None:
        return _HERRAMIENTA_FILOSOFIA

    _HERRAMIENTA_FILOSOFIA = {
        "type": "function",
        "function": {
            "name": "consultar_filosofia",
            "description": (
                "Busca citas y referencias filosóficas por autor, "
                "corriente de pensamiento o tema. Útil para fundamentar "
                "argumentos con pensadores clásicos y contemporáneos. "
                "Responde con citas textuales o paráfrasis verificables "
                "con referencia a la obra original."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "autor": {
                        "type": "string",
                        "description": (
                            "Nombre del filósofo o autor. "
                            "Ej: 'Kant', 'Nietzsche', 'Platón'"
                        ),
                    },
                    "escuela": {
                        "type": "string",
                        "description": (
                            "Corriente o escuela filosófica. "
                            "Ej: 'Estoicismo', 'Idealismo Alemán', "
                            "'Existencialismo'"
                        ),
                    },
                    "tema": {
                        "type": "string",
                        "description": (
                            "Tema o concepto a consultar. "
                            "Ej: 'libertad', 'poder', 'ética', 'justicia'"
                        ),
                    },
                    "limite": {
                        "type": "integer",
                        "description": (
                            "Número máximo de resultados (1-20). "
                            "Default: 5."
                        ),
                        "default": 5,
                    },
                },
                "required": [],
            },
        },
    }
    return _HERRAMIENTA_FILOSOFIA


def recargar_cache() -> None:
    """Fuerza la recarga del cache desde el CSV."""
    global _cache_entradas
    global _HERRAMIENTA_FILOSOFIA
    _cache_entradas = None
    _HERRAMIENTA_FILOSOFIA = None