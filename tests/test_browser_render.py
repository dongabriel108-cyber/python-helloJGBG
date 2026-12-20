"""
Playwright Browser Tests for El Observador IA GUI.

Tests real browser rendering with JavaScript execution,
console error detection, and CSP verification.
"""

import pytest
import time
from playwright.sync_api import sync_playwright, Page, ConsoleMessage
from tests.test_browser_integration import live_app, launch_browser, TEST_TOKEN


@pytest.fixture(scope="module")
def browser():
    """Launch headless Chromium browser."""
    with sync_playwright() as p:
        b = launch_browser(p)
        yield b
        b.close()


class TestBrowserRender:
    """Real browser rendering tests with Playwright."""

    def _collect_console_errors(self, page: Page):
        """Return a list of console errors and warnings."""
        errors = []
        def on_console(msg: ConsoleMessage):
            if msg.type in ("error", "warning"):
                errors.append(f"[{msg.type.upper()}] {msg.text}")
        page.on("console", on_console)
        return errors

    def test_page_loads_and_no_critical_errors(self, browser, live_app):
        """The SPA should load without JS errors."""
        page = browser.new_page()
        page.add_init_script(f"sessionStorage.setItem('observador:apikey', '{TEST_TOKEN}')")
        errors = self._collect_console_errors(page)
        page.goto(live_app, wait_until="networkidle")
        time.sleep(1)  # Let JS finish initialization

        # Check main elements are present
        root = page.locator("#view")
        assert root.is_visible(), "#view should be visible"

        topbar_title = page.locator("#topbar-title")
        assert topbar_title.is_visible(), "topbar-title should be visible"

        # Check that the masthead rendered (home page content)
        masthead = page.locator(".masthead")
        assert masthead.is_visible(), "Masthead should be visible on home page"

        # Filter for actual JS errors only (ignore CSS warnings)
        js_errors = [e for e in errors if "[ERROR]" in e]
        assert len(js_errors) == 0, f"JS errors found: {js_errors}"

        page.close()

    def test_sidebar_navigation_works(self, browser, live_app):
        """Clicking nav links should change the view."""
        page = browser.new_page()
        page.add_init_script(f"sessionStorage.setItem('observador:apikey', '{TEST_TOKEN}')")
        self._collect_console_errors(page)
        page.goto(live_app, wait_until="networkidle")
        time.sleep(0.5)

        # Check navigation links are present
        nav_links = page.locator(".nav a")
        assert nav_links.count() > 0, "Navigation links should exist"

        # Click on 'Noticias' link
        noticias_link = page.locator('.nav a[href="#noticias"]')
        assert noticias_link.is_visible()
        noticias_link.click()
        time.sleep(1)

        # Check hash changed
        assert page.url.endswith("#noticias") or "#noticias" in page.url

        # Check view content changed
        view = page.locator("#view")
        assert view.is_visible()

        # Check topbar title changed
        topbar = page.locator("#topbar-title")
        assert "Noticias" in topbar.text_content()

        page.close()

    def test_all_views_render(self, browser, live_app):
        """All views should render without errors."""
        views = [
            "#inicio", "#asistente", "#noticias", "#geopolitica",
            "#historia", "#filosofia", "#verificacion", "#guardados",
            "#alertas", "#configuracion"
        ]

        page = browser.new_page()
        page.add_init_script(f"sessionStorage.setItem('observador:apikey', '{TEST_TOKEN}')")
        errors = self._collect_console_errors(page)

        for view_hash in views:
            page.goto(f"{live_app}/{view_hash}", wait_until="networkidle")
            time.sleep(0.5)

            # The view container should always exist
            view_el = page.locator("#view")
            assert view_el.is_visible(), f"#view should be visible for {view_hash}"

            # Should have some content (not empty)
            content = view_el.text_content()
            assert content and len(content.strip()) > 0, f"View {view_hash} should have content"

        js_errors = [e for e in errors if "[ERROR]" in e]
        assert len(js_errors) == 0, f"JS errors found during view navigation: {js_errors}"

        page.close()

    def test_settings_view_has_api_key_input(self, browser, live_app):
        """Configuración view should have API Key input."""
        page = browser.new_page()
        page.add_init_script(f"sessionStorage.setItem('observador:apikey', '{TEST_TOKEN}')")
        self._collect_console_errors(page)
        page.goto(f"{live_app}/#configuracion", wait_until="networkidle")
        time.sleep(0.5)

        # Check API Key form exists
        apikey_form = page.locator("#apikey-form")
        assert apikey_form.is_visible(), "API Key form should be visible"

        # Check API base form exists
        api_form = page.locator("#api-form")
        assert api_form.is_visible(), "API base form should be visible"

        page.close()

    def test_responsive_sidebar(self, browser, live_app):
        """Mobile sidebar should open and close."""
        page = browser.new_page(viewport={"width": 480, "height": 800})
        self._collect_console_errors(page)
        page.goto(live_app, wait_until="networkidle")
        time.sleep(0.5)

        # Menu button should be visible on mobile
        menu_btn = page.locator("#menu-btn")
        assert menu_btn.is_visible()

        # Open sidebar
        menu_btn.click()
        time.sleep(0.3)
        sidebar = page.locator("#sidebar")
        assert "open" in (sidebar.get_attribute("class") or ""), "Sidebar should have 'open' class"

        # Close sidebar
        close_btn = page.locator("#sidebar-close")
        close_btn.click()
        time.sleep(0.3)
        assert "open" not in (sidebar.get_attribute("class") or ""), "Sidebar should NOT have 'open' class"

        page.close()

    def test_theme_toggle_works(self, browser, live_app):
        """Theme toggle should change data-theme attribute."""
        page = browser.new_page()
        page.add_init_script(f"sessionStorage.setItem('observador:apikey', '{TEST_TOKEN}')")
        self._collect_console_errors(page)
        page.goto(live_app, wait_until="networkidle")
        time.sleep(0.5)

        theme_btn = page.locator("#theme-toggle")
        assert theme_btn.is_visible()

        initial_theme = page.locator("html").get_attribute("data-theme")
        theme_btn.click()
        time.sleep(0.3)
        new_theme = page.locator("html").get_attribute("data-theme")
        assert new_theme != initial_theme, "Theme should have changed after click"

        page.close()

    def test_hashchange_navigation(self, browser, live_app):
        """Direct URL hash changes should update the view."""
        page = browser.new_page()
        page.add_init_script(f"sessionStorage.setItem('observador:apikey', '{TEST_TOKEN}')")
        self._collect_console_errors(page)
        page.goto(live_app, wait_until="networkidle")
        time.sleep(0.5)

        # Navigate by setting hash
        page.evaluate("location.hash = '#filosofia'")
        time.sleep(1)

        # Check view changed
        topbar = page.locator("#topbar-title")
        assert "Filosofía" in topbar.text_content(), f"Expected 'Filosofía', got '{topbar.text_content()}'"

        # Navigate again
        page.evaluate("location.hash = '#verificacion'")
        time.sleep(1)

        topbar = page.locator("#topbar-title")
        assert "Verificación" in topbar.text_content(), f"Expected 'Verificación', got '{topbar.text_content()}'"

        page.close()

    def test_api_response_format(self, browser, live_app):
        """Verify actual API responses from the running server."""
        import httpx

        # Test public endpoint
        resp = httpx.get(f"{live_app}/news/categories")
        assert resp.status_code == 200
        data = resp.json()
        assert "categorias" in data or "categories" in data

        # Test live news
        resp = httpx.get(f"{live_app}/news/live")
        assert resp.status_code == 200
        data = resp.json()
        assert "noticias" in data or "news" in data or "articles" in data

        # Test philosophy
        resp = httpx.get(f"{live_app}/philosophy/quote")
        assert resp.status_code == 200
        data = resp.json()
        assert "citas" in data or "total" in data

        # Test static files
        resp = httpx.get(f"{live_app}/app.js")
        assert resp.status_code == 200
        assert "javascript" in resp.headers.get("content-type", "").lower() or \
               "text" in resp.headers.get("content-type", "").lower()

        resp = httpx.get(f"{live_app}/styles.css")
        assert resp.status_code == 200
        assert "css" in resp.headers.get("content-type", "").lower()

    def test_router_initialization(self, browser, live_app):
        """Test that the router initializes correctly on page load."""
        page = browser.new_page()
        page.add_init_script(f"sessionStorage.setItem('observador:apikey', '{TEST_TOKEN}')")
        errors = self._collect_console_errors(page)
        page.goto(live_app, wait_until="networkidle")
        time.sleep(1)

        # Check that the router function exists and is working
        # by evaluating that the topbar-title is populated
        topbar_text = page.evaluate("document.getElementById('topbar-title').textContent")
        assert topbar_text and len(topbar_text) > 0, "Topbar should have a title after router initialization"

        # Check hash is set to #inicio (default)
        hash_val = page.evaluate("location.hash")
        assert hash_val in ("", "#inicio") or "#inicio" in hash_val

        # Check dom content
        view_html = page.evaluate("document.getElementById('view').innerHTML.length")
        assert view_html > 100, f"View should have substantial HTML content, got {view_html} chars"

        js_errs = [e for e in errors if "[ERROR]" in e]
        assert len(js_errs) == 0, f"JS errors on init: {js_errs}"

        page.close()