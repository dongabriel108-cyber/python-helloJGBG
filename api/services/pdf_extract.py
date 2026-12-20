"""Bounded PDF extraction in a separate process (Linux deployment)."""
from __future__ import annotations

import asyncio
import sys

_WORKER = """
import io, resource, sys
resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
resource.setrlimit(resource.RLIMIT_AS, (384*1024*1024, 384*1024*1024))
from pypdf import PdfReader
pdf = PdfReader(io.BytesIO(sys.stdin.buffer.read(2000001)), strict=False)
if pdf.is_encrypted:
    sys.exit(1)
remaining = 100000
for i in range(min(len(pdf.pages), 40)):
    text = f'[PÁGINA {i+1}] ' + (pdf.pages[i].extract_text() or '')
    print(text[:remaining])
    remaining -= min(len(text), remaining)
    if remaining <= 0:
        break
"""

async def extract_pdf(raw: bytes) -> str:
    """Fail closed on unsupported platforms or excessive input/resources."""
    if len(raw) > 2_000_000 or sys.platform != "linux":
        return ""
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-c", _WORKER,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(raw), timeout=8)
        return output.decode("utf-8", "replace")[:100000] if process.returncode == 0 else ""
    except (TimeoutError, asyncio.CancelledError):
        if process.returncode is None:
            process.kill()
        await process.wait()
        if sys.exc_info()[0] is asyncio.CancelledError:
            raise
        return ""
