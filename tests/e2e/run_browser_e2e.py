"""Browser end-to-end run: real Chrome, real AudioWorklet/WebSocket/VAD/UI, FAKE microphone (plays
tests/audio/jfk.wav) and FAKE recogniser/translator (see e2e_server.py). It proves the product works end to end,
NOT that speech recognition is accurate.

    python tests/e2e/run_browser_e2e.py [--shots DIR] [--chrome PATH]
"""
import argparse
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
ROUTES = ["overview", "live", "history", "translate", "vocabulary", "analytics", "settings"]


def wait_ready():
    for _ in range(80):
        try:
            urllib.request.urlopen(f"{BASE}/healthz", timeout=1)
            return
        except Exception:
            time.sleep(0.25)
    raise SystemExit("server did not start")


def check(cond, msg, log):
    if not cond:
        raise AssertionError(msg)
    log.append(f"ok  {msg}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default=str(HERE / "shots"))
    ap.add_argument("--chrome", default=shutil.which("google-chrome") or shutil.which("chromium"),
                    help="Chrome/Chromium executable (default: installed Chrome, else Playwright's own browser)")
    args = ap.parse_args()
    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)
    server = subprocess.Popen([sys.executable, str(HERE / "e2e_server.py")], cwd=ROOT)
    problems, log = [], []
    try:
        wait_ready()
        with sync_playwright() as p:
            launch = dict(headless=True, args=[
                "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-audio-capture={ROOT / 'tests/audio/jfk.wav'}", "--no-sandbox"])
            if args.chrome:
                launch["executable_path"] = args.chrome
            browser = p.chromium.launch(**launch)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, permissions=["microphone", "clipboard-read", "clipboard-write"])
            page = ctx.new_page()
            page.goto(f"{BASE}/login.html")
            page.wait_for_selector("#switch")
            page.click("#switch")
            page.fill("#email", "e2e@example.com")
            page.fill("#password", "e2e-password-1234")
            page.click("#submit")
            page.wait_for_selector(".kpis")
            page.on("console", lambda m: m.type in ("error", "warning") and problems.append(f"console.{m.type}: {m.text}"))
            page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
            page.on("requestfailed", lambda r: problems.append(f"requestfailed: {r.url}"))
            page.on("response", lambda r: r.status >= 400 and problems.append(f"http {r.status}: {r.url}"))

            # 1. every page renders, brand colours applied
            for r in ROUTES:
                page.goto(f"{BASE}/#/{r}")
                page.wait_for_selector(".page-head h1")
                page.wait_for_timeout(250)
            check(not problems, "all 7 pages render without console errors", log)
            page.goto(f"{BASE}/#/overview"); page.wait_for_selector(".kpis")
            colours = page.evaluate("""() => ({
                body: getComputedStyle(document.body).backgroundColor,
                sidebar: getComputedStyle(document.querySelector('.sidebar')).backgroundColor,
                primary: getComputedStyle(document.querySelector('#new-btn')).backgroundColor,
                text: getComputedStyle(document.querySelector('h1')).color })""")
            check(colours == {"body": "rgb(221, 227, 232)", "sidebar": "rgb(58, 15, 4)", "primary": "rgb(234, 170, 0)", "text": "rgb(58, 15, 4)"},
                  f"brand colours Ice Silver / Deep Aubergine / Marigold in use {colours}", log)
            page.screenshot(path=shots / "01-overview-empty.png")

            # 2. vocabulary page (bulk add + language scope)
            page.goto(f"{BASE}/#/vocabulary"); page.wait_for_selector(".page-head")
            page.fill("input[aria-label='Word or name']", "Arya, Procucev, Hyderabad")
            page.click("button.primary:has-text('Add')"); page.wait_for_selector("table.mtable")
            page.select_option("select[aria-label='Language']", "te")
            page.fill("input[aria-label='Word or name']", "ఆర్య"); page.keyboard.press("Enter")
            page.wait_for_selector("table.mtable tbody tr:nth-child(4)")
            check(page.locator("td:has-text('Telugu')").count() == 1, "vocabulary: bulk add + Telugu-only term", log)
            page.screenshot(path=shots / "02-vocabulary.png")

            # 3. live recording with translation + romanized panel
            page.goto(f"{BASE}/#/live"); page.wait_for_selector(".mic")
            page.select_option("#tgt", "te")
            page.check("#roman", force=True)
            check(page.locator(".panel").count() == 3, "three panels: original, translation, romanized", log)
            check(page.locator("#micsel option").count() >= 1, "microphone selector populated", log)
            page.screenshot(path=shots / "03-live-idle.png")
            page.click(".mic")
            page.wait_for_selector(".status[data-s='listening'], .status[data-s='hearing']", timeout=8000)
            seen, shot_partial, t0 = set(), False, time.time()
            while time.time() - t0 < 15:
                seen.add(page.get_attribute(".status", "data-s"))
                if not shot_partial and page.locator(".line.partial .tentative:not(:empty)").count():
                    page.screenshot(path=shots / "04-live-partial.png"); shot_partial = True
                page.wait_for_timeout(120)
            check(shot_partial, "tentative words shown while speaking", log)
            check({"hearing", "listening"} <= seen, f"status states seen: {sorted(x for x in seen if x)}", log)
            finals = page.locator(".panel.orig .line.final").count()
            trs = page.locator(".panel.trans .line.tr").count()
            check(finals >= 2 and trs >= 1, f"final sentences ({finals}) and translations ({trs}) appear", log)
            lat = page.inner_text(".latency")
            check("Round trip" in lat and "ms" in lat, f"latency strip shows measurements: {lat.replace(chr(10), ' ')!r}", log)
            page.screenshot(path=shots / "05-live-recording.png")
            page.keyboard.press("Alt+p"); page.wait_for_selector(".status[data-s='paused']", timeout=4000)
            page.keyboard.press("Alt+p"); page.wait_for_selector(".status[data-s='listening'], .status[data-s='hearing'], .status[data-s='processing']", timeout=4000)
            check(True, "pause / resume with Alt+P", log)
            page.click("button:has-text('Stop')")
            page.wait_for_selector(".status[data-s='saved']", timeout=25000)
            check(True, "stop -> auto-saved to history", log)

            # 4. inline sentence correction -> retranslate -> vocabulary suggestion
            first = page.locator(".panel.orig .line.final").first
            first.hover(); first.locator("button[aria-label='Correct this sentence']").click()
            page.fill(".edit-box textarea", "And so, my fellow Indians, said Arya.")
            page.click(".edit-box button.primary")
            page.wait_for_selector(".panel.orig .line.edited")
            page.locator(".panel.trans .line.tr", has_text="Arya").first.wait_for()
            check(True, "inline correction re-translates the sentence", log)
            page.click("text=Teach VoxFlow these words"); page.wait_for_selector(".modal .chip.add")
            page.screenshot(path=shots / "06-vocab-suggest.png")
            chips = page.locator(".modal .chip.add").all_inner_texts()
            check(any("Indians" in c for c in chips) and not any("Arya" in c for c in chips), f"suggests new words, skips known vocabulary: {chips}", log)
            page.click(".modal-foot .btn.primary"); page.wait_for_timeout(400)
            page.click("button:has-text('Save')"); page.wait_for_selector(".status[data-s='saved']")

            # 5. history: search, view, versions, restore, export TXT, delete
            page.goto(f"{BASE}/#/history"); page.wait_for_selector(".item")
            page.wait_for_timeout(300)
            titles = page.locator(".item h3").all_inner_texts()
            check(len(titles) == 1, f"history shows exactly the one saved recording: {titles}", log)
            page.screenshot(path=shots / "07-history.png")
            page.fill("input[type=search]", "zzzzqq"); page.wait_for_selector(".empty")
            page.fill("input[type=search]", "Arya"); page.wait_for_selector(".item")
            check(True, "history search (no-match and match)", log)
            page.click("button[aria-label='Edit']"); page.wait_for_selector(".modal")
            page.fill(".modal input.input", "Inaugural address"); page.click("text=Save changes")
            page.wait_for_selector("text=Inaugural address")
            page.click("button[aria-label='View']"); page.click("text=Edit history"); page.wait_for_selector(".version")
            page.screenshot(path=shots / "08-versions.png")
            page.click(".version button:has-text('Restore')"); page.click(".modal.sm .btn.primary")
            page.wait_for_selector(".item h3:not(:has-text('Inaugural address'))")
            check(True, "edit creates a version; restore brings back the old title", log)
            page.click("button[aria-label='Export']")
            with page.expect_download() as dl:
                page.click("text=Download TXT")
            txt = Path(dl.value.path()).read_text(encoding="utf-8")
            check("Original" in txt and "Translation" in txt and "Arya" in txt, "TXT export contains original + translation", log)
            page.click("button[aria-label='Delete']"); page.wait_for_selector(".modal.sm")
            page.click(".modal-foot .btn.danger"); page.wait_for_selector(".empty")
            check(True, "delete with confirmation", log)

            # 6. translate page + romanize without model output
            page.goto(f"{BASE}/#/translate"); page.wait_for_selector(".tr-grid")
            page.select_option("select[aria-label='From']", "te")
            page.fill("textarea[aria-label='Text to translate']", "నా పేరు ఆర్య.")
            page.click("text=Romanize source")
            page.locator(".tr-out", has_text="Na peru arya").wait_for()
            page.select_option("select[aria-label='To']", "en")
            page.keyboard.press("Control+Enter")
            page.locator(".tr-out", has_text="(eng_Latn)").wait_for()
            page.screenshot(path=shots / "09-translate.png")
            check(True, "translate page: romanize + translate (fake translator)", log)

            # 7. analytics shows real measurements from the session above
            page.goto(f"{BASE}/#/analytics"); page.wait_for_selector("table.mtable")
            rows = page.locator("table.mtable tbody tr").count()
            check(rows >= 8, f"analytics latency table has {rows} measured metrics", log)
            page.screenshot(path=shots / "10-analytics.png", full_page=True)
            page.goto(f"{BASE}/#/overview"); page.wait_for_selector(".kpis"); page.wait_for_timeout(300)
            page.screenshot(path=shots / "11-overview.png")

            # 8. PDF export: script fonts are embedded (machine has only Unifont for Indic)
            html = page.evaluate("""() => import('/js/views/transcript.js').then(m => m.transcriptAsHtml({
                title: 'Script check', created_at: new Date().toISOString(), language: 'te', target_language: 'hi', duration_seconds: 4,
                text: 'నా పేరు ఆర్య. தமிழ் ಕನ್ನಡ മലയാളം বাংলা ગુજરાતી ਪੰਜਾਬੀ ଓଡ଼ିଆ',
                translated_text: 'मेरा नाम आर्य है। اردو', romanized_text: 'Mera nama arya hai' }))""")
            pdf_page = ctx.new_page()
            # same origin + same CSP as the app's print iframe (set_content would use an opaque about:blank origin)
            pdf_page.goto(f"{BASE}/healthz")
            pdf_page.evaluate("html => { document.open(); document.write(html); document.close(); }", html)
            pdf_page.wait_for_load_state("networkidle")
            pdf_page.evaluate("() => document.fonts.ready.then(() => document.fonts.size)")
            pdf_page.pdf(path=str(shots / "export-check.pdf"), format="A4")
            if shutil.which("pdffonts"):
                fonts = subprocess.run(["pdffonts", str(shots / "export-check.pdf")], capture_output=True, text=True).stdout
                want = ["NotoSansTelugu", "NotoSansDevanagari", "NotoSansTamil", "NotoSansKannada", "NotoSansMalayalam", "NotoSansBengali", "NotoSansGujarati", "NotoSansGurmukhi", "NotoSansOriya", "NotoNaskhArabic"]
                missing = [f for f in want if f not in fonts]
                check(not missing, f"PDF export embeds all 10 script fonts (missing: {missing})", log)
            else:
                log.append("--  PDF font check skipped: install poppler (pdffonts) to run it; PDF saved to shots/export-check.pdf")
            if shutil.which("pdftoppm"):
                subprocess.run(["pdftoppm", "-png", "-r", "80", "-singlefile", str(shots / "export-check.pdf"), str(shots / "12-pdf-export")])
            pdf_page.close()

            # 9. dark theme + mobile drawer
            page.goto(f"{BASE}/#/settings"); page.click("[role=radio]:has-text('Dark')"); page.wait_for_timeout(200)
            check(page.evaluate("document.documentElement.dataset.theme") == "dark", "dark theme from settings", log)
            page.goto(f"{BASE}/#/live"); page.wait_for_selector(".mic"); page.wait_for_timeout(300)
            page.screenshot(path=shots / "13-live-dark.png")
            page.click("[role=radio]:has-text('Light')") if page.locator("[role=radio]").count() else None
            page.evaluate("localStorage.setItem('voxflow.settings.v1', JSON.stringify({...JSON.parse(localStorage.getItem('voxflow.settings.v1')), theme: 'light'}))")
            page.set_viewport_size({"width": 390, "height": 844})
            page.goto(f"{BASE}/#/live"); page.wait_for_selector(".mic"); page.wait_for_timeout(300)
            check(page.evaluate("document.documentElement.scrollWidth <= 390"), "mobile: no horizontal overflow on live page", log)
            page.screenshot(path=shots / "14-mobile-live.png", full_page=True)
            page.click("#menu-btn"); page.wait_for_timeout(300)
            page.screenshot(path=shots / "15-mobile-nav.png")
            page.click(".nav a[data-route='history']"); page.wait_for_selector(".page-head h1:has-text('Transcription history')")
            check(not page.evaluate("document.getElementById('app').classList.contains('nav-open')"), "mobile drawer navigates and closes", log)
            for r in ROUTES:
                page.goto(f"{BASE}/#/{r}"); page.wait_for_selector(".page-head h1"); page.wait_for_timeout(150)
                if page.evaluate("document.documentElement.scrollWidth > 392"):
                    problems.append(f"mobile overflow on {r}")
            check(True, "all pages checked at 390 px width", log)
            browser.close()
    finally:
        server.terminate()
    print("\n".join(log))
    real = [x for x in problems if "favicon" not in x]
    print("\nbrowser problems:", real or "none")
    sys.exit(1 if real else 0)


if __name__ == "__main__":
    main()
