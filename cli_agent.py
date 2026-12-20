#!/usr/bin/env python3
"""
CLI interactivo para el Agente de Noticias y Pensamiento.

Uso:
    python3 cli_agent.py [--token TOKEN] [--session SESION]

    --token TOKEN   Token de API (X-API-Key). Por defecto: tk-demo-1234
    --session ID    Identificador de sesión. Por defecto: default

Ejemplo:
    python3 cli_agent.py
    python3 cli_agent.py --token tk-demo-1234 --session mi-sesion

Comandos especiales:
    /salir    → Termina la conversación
    /nueva    → Reinicia la sesión
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import datetime, timezone

# Agregar raíz del proyecto al path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv

load_dotenv(override=False)


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="CLI interactivo del Agente de Noticias y Pensamiento"
    )
    parser.add_argument(
        "--token", default="tk-demo-1234",
        help="Token de API (X-API-Key). Default: tk-demo-1234",
    )
    parser.add_argument(
        "--session", default="default",
        help="Identificador de sesión. Default: default",
    )
    args = parser.parse_args()

    from api.agent.agent import groq_agent

    session_id = args.session
    token = args.token

    print("=" * 60)
    print("  🧠 Agente de Noticias y Pensamiento")
    print(f"  Sesión: {session_id}")
    print("  Token:  [configurado]")
    print("=" * 60)
    print('  Escribe /salir para terminar, /nueva para reiniciar')
    print()

    while True:
        try:
            user_input = input("👤 Tú: ")
        except (EOFError, KeyboardInterrupt):
            print("\n👋 ¡Hasta luego!")
            break

        if not user_input.strip():
            continue

        if user_input.strip().lower() in ("/salir", "/exit", "/quit", "/q"):
            print("👋 ¡Hasta luego!")
            break

        if user_input.strip().lower() in ("/nueva", "/new", "/reset"):
            session_id = f"{args.session}_{datetime.now(timezone.utc).strftime('%H%M%S')}"
            print(f"🔄 Sesión reiniciada: {session_id}")
            continue

        try:
            result = await groq_agent(
                user_message=user_input.strip(),
                session_id=session_id,
            )
            print(f"🤖 Agente: {result['response']}")
            if result["tools_used"]:
                print(f"   🔧 Herramientas: {', '.join(result['tools_used'])}")
            print()
        except Exception:
            print("❌ No se pudo completar la solicitud. Revisa los registros locales.")
            print()


if __name__ == "__main__":
    asyncio.run(main())