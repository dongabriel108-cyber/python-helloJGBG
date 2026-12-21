"""
Paquete del Agent Loop - Agente de Noticias y Pensamiento

Proporciona el bucle principal de razonamiento del agente de IA
que orquesta las herramientas disponibles (noticias, filosofía,
fact-checking, guardados y alertas) mediante Groq.
"""

from api.agent.agent import gemini_agent

__all__ = ["gemini_agent"]