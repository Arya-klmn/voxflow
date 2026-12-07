"""Exercise the authenticated navigation shell in Chromium using the local fake-model server.

    python tests/e2e/check_mobile_navigation.py [--server-python PATH]
"""
import argparse
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

from playwright.sync_api import expect, sync_playwright


HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server-python", default=sys.executable)
    parser.add_argument("--chrome", default=shutil.which("chromium") or shutil.which("google-chrome"))
    args = parser.parse_args()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, PORT=str(port), VOXFLOW_PUBLIC="false",
               VOXFLOW_INVITE_CODE="", VOXFLOW_PROVIDER="local")
    env.pop("DATABASE_URL", None)  # Always use a fresh temporary SQLite database.
    server = subprocess.Popen([args.server_python, str(HERE / "e2e_server.py")],
                              cwd=HERE.parents[1], env=env)
    try:
        for _ in range(80):
            if server.poll() is not None:
                raise RuntimeError("VoxFlow E2E server exited")
            try:
                with urllib.request.urlopen(f"{base}/healthz", timeout=1):
                    break
            except (urllib.error.URLError, TimeoutError):
                time.sleep(0.25)
        else:
            raise RuntimeError("VoxFlow E2E server did not become ready")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=args.chrome, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 390, "height": 360}, reduced_motion="reduce")
            page.goto(f"{base}/login.html")
            page.locator("#switch").click()
            page.locator("#email").fill("navigation@example.com")
            page.locator("#password").fill("mobile-navigation-test-only")
            page.locator("#submit").click()
            expect(page.locator(".kpis")).to_be_visible()

            menu = page.locator("#menu-btn")
            sidebar = page.locator("#sidebar")
            close = page.locator("#nav-close")
            view = page.locator("#view")
            expect(sidebar).to_be_hidden()
            assert sidebar.evaluate("(el) => el.inert")
            assert menu.bounding_box()["height"] >= 44
            menu.focus()
            page.keyboard.press("Enter")
            expect(menu).to_have_attribute("aria-expanded", "true")
            expect(sidebar).to_have_attribute("aria-modal", "true")
            expect(close).to_be_focused()
            assert page.locator("#content").evaluate("(el) => el.inert")
            page.keyboard.press("Shift+Tab")
            expect(page.locator("#theme-btn")).to_be_focused()
            assert sidebar.evaluate("(el) => el.scrollHeight > el.clientHeight && el.scrollTop > 0")
            page.keyboard.press("Tab")
            expect(close).to_be_focused()
            page.keyboard.press("Escape")
            expect(menu).to_be_focused()
            expect(sidebar).to_be_hidden()

            menu.click()
            page.locator("#nav a[data-route='history']").click()
            expect(view).to_be_focused()
            expect(page.locator("#nav a[data-route='history']")).to_have_attribute("aria-current", "page")
            expect(sidebar).to_be_hidden()
            menu.click()
            page.locator("#nav a[data-route='history']").click()
            expect(view).to_be_focused()
            expect(sidebar).to_be_hidden()

            menu.click()
            page.locator("#shortcuts-btn").click()
            expect(page.get_by_role("dialog", name="Keyboard shortcuts")).to_be_visible()
            page.keyboard.press("Escape")
            expect(menu).to_be_focused()

            menu.click()
            page.mouse.click(350, 190)  # Outside the drawer, on its backdrop.
            expect(menu).to_be_focused()
            expect(sidebar).to_be_hidden()

            menu.click()
            page.set_viewport_size({"width": 1024, "height": 600})
            expect(sidebar).to_be_visible()
            expect(close).to_be_hidden()
            expect(view).to_be_focused()
            assert not sidebar.evaluate("(el) => el.inert")
            assert not page.locator("#content").evaluate("(el) => el.inert")
            print("Mobile Chromium navigation passed: focus, scroll, close, routing and desktop resize.")
            browser.close()
    finally:
        if server.poll() is None:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
