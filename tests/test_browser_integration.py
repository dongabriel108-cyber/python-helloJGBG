"""Pruebas de integración con Chromium real y FastAPI servido por Uvicorn."""
from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
import httpx
import shutil
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
TEST_TOKEN = "browser-test-token-not-production"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def live_app():
    port = free_port()
    env = os.environ.copy()
    env["API_AUTH_ENABLED"] = "true"
    env["API_AUTH_TOKENS"] = json.dumps({TEST_TOKEN: {"user_id": "browser-test", "nombre": "Browser test"}})
    env["ALLOWED_HOSTS"] = "127.0.0.1,localhost"
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api.app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                pytest.fail("Uvicorn terminó antes de estar listo")
            try:
                if httpx.get(base + "/health", timeout=0.5).is_success:
                    break
            except httpx.RequestError:
                time.sleep(0.1)
        else:
            pytest.fail("Uvicorn no arrancó")
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def launch_browser(p):
    try:
        return p.chromium.launch(headless=True)
    except Exception as exc:
        try:
            path = shutil.which("chromium")
            if path:
                return p.chromium.launch(headless=True, executable_path=path)
        except Exception:
            pass
        pytest.skip(f"Chromium no disponible: {type(exc).__name__}")


def test_browser_assets_public_json_and_views(live_app):
    response = httpx.get(live_app + "/app.js", timeout=5)
    assert response.status_code == 200
    assert hashlib.sha256(response.content).digest() == hashlib.sha256((ROOT / "web/app.js").read_bytes()).digest()

    with sync_playwright() as p:
        browser = launch_browser(p)
        page = browser.new_page()
        page_errors: list[str] = []
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.goto(live_app, wait_until="networkidle")
        assert page.locator("#view").is_visible()
        assert page.locator(".masthead").is_visible()
        results = page.evaluate("""async () => {
          const paths = ['/news/live','/philosophy/quote','/philosophy/authors','/philosophy/schools','/philosophy/topics'];
          const out = {};
          for (const path of paths) {
            const r = await fetch(path, {headers:{Accept:'application/json'}});
            const data = await r.json();
            out[path] = {status:r.status, json:!!data && typeof data === 'object'};
          }
          return out;
        }""")
        assert all(v["status"] == 200 and v["json"] for v in results.values()), results
        for route in ("#noticias", "#filosofia", "#verificacion", "#guardados", "#alertas", "#configuracion"):
            page.goto(live_app + "/" + route, wait_until="networkidle")
            page.wait_for_timeout(200)
            assert page.locator("#view").is_visible(), route
        assert not page_errors, page_errors
        browser.close()


def test_browser_authentication_private_apis_and_401(live_app):
    with sync_playwright() as p:
        browser = launch_browser(p)
        page = browser.new_page()
        page.goto(live_app + "/#configuracion", wait_until="networkidle")
        page.locator("#apikey-input").fill(TEST_TOKEN)
        page.locator("#apikey-form button[type=submit]").click()
        page.wait_for_timeout(100)
        assert page.evaluate("sessionStorage.getItem('observador:apikey')") == TEST_TOKEN

        # El propio cliente frontend incluye el token en sus peticiones.
        observed: list[dict[str, str]] = []
        page.on("request", lambda req: observed.append(req.headers) if req.url.endswith("/saved") else None)
        page.goto(live_app + "/#guardados", wait_until="networkidle")
        page.wait_for_timeout(250)
        assert any(h.get("x-api-key") == TEST_TOKEN for h in observed), observed

        actual = page.evaluate("""async () => {
          const key = sessionStorage.getItem('observador:apikey');
          const paths = ['/saved','/alerts'];
          const out = {};
          for (const path of paths) {
            const r = await fetch(path, {headers:{'X-API-Key':key}});
            out[path] = {status:r.status, data:await r.json()};
          }
          const verify = await fetch('/news/verify', {method:'POST',headers:{'X-API-Key':key,'Content-Type':'application/json'},body:JSON.stringify({texto:'La Tierra orbita alrededor del Sol'})});
          out.verify = {status:verify.status,data:await verify.json()};
          return out;
        }""")
        assert actual["/saved"]["status"] == 200 and isinstance(actual["/saved"]["data"], dict)
        assert actual["/alerts"]["status"] == 200 and isinstance(actual["/alerts"]["data"], dict)
        assert actual["verify"]["status"] in (200, 422, 502, 503), actual["verify"]
        assert isinstance(actual["verify"]["data"], dict)

        no_auth = httpx.post(live_app + "/agent/chat", json={"message":"hola"}, timeout=5)
        assert no_auth.status_code == 401
        assert isinstance(no_auth.json().get("detail"), dict)
        message = page.evaluate("""async () => {
          const r = await fetch('/agent/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:'hola'})});
          const detail = (await r.json()).detail;
          return typeof detail === 'object' ? detail.mensaje || detail.error : detail;
        }""")
        assert "token de api" in message.lower(), message
        browser.close()
