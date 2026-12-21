"""Gemini client configuration helpers.

Groq failover has been disabled. Provider response bodies and credentials are
never logged here.
"""
from __future__ import annotations

import os
from typing import Any, Callable

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


def make_gemini_client(factory: Callable[..., Any], *, timeout: float | None = None) -> Any:
    kwargs: dict[str, Any] = {
        "api_key": os.getenv("GEMINI_API_KEY", "").strip(),
        "base_url": GEMINI_BASE_URL,
    }
    if timeout is not None:
        kwargs["timeout"] = timeout
    return factory(**kwargs)