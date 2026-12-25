"""Manual end-to-end check in a real browser (Playwright + Firefox/Chromium).

Starts the app on a scratch database, then:
  * desktop account A signs up via the sample statement,
  * phone-size account B signs up by hand and says hi to A,
  * A sees the hi (polling, no reload), says hi back, chat opens,
  * messages flow both ways; typing survives a poll,
  * screenshots are saved next to this file's output directory.

Usage:  PYTHONPATH=/tmp/pw-libs python3 tests/browser_flow.py [outdir]
"""
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "screenshots")
OUT.mkdir(parents=True, exist_ok=True)
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"


def wait_ready():
    for _ in range(60):
        try:
            urllib.request.urlopen(BASE + "/api/interests", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("server did not start")


def signup_via_sample(page, nickname, email):
    page.goto(BASE)
    page.click("#use-sample")
    page.wait_for_selector("#view-choose:not([hidden])")
    assert "purchases" in page.inner_text("#found-interests")
    page.fill("#nickname", nickname)
    page.fill("#city", "Test City")
    page.select_option("#region", "Europe")
    page.check("#age-confirmed")
    page.click("#choose-continue")
    page.wait_for_selector("#view-account:not([hidden])")
    page.fill("#email", email)
    page.fill("#password", "correct horse battery")
    page.click("#account-submit")
    page.wait_for_selector("#view-app:not([hidden])")
    page.wait_for_selector(".match-card")


def signup_by_hand(page, nickname, email, interests):
    page.goto(BASE)
    page.click("#pick-by-hand")
    page.wait_for_selector("#view-choose:not([hidden])")
    for label in interests:
        page.click(f"#all-interests .chip:text-is('{label}')")
    page.fill("#nickname", nickname)
    page.select_option("#region", "Europe")
    page.check("#age-confirmed")
    page.click("#choose-continue")
    page.fill("#email", email)
    page.fill("#password", "correct horse battery")
    page.click("#account-submit")
    page.wait_for_selector("#view-app:not([hidden])")
    page.wait_for_selector(".match-card")


def main():
    tmp = tempfile.mkdtemp()
    env = {**os.environ, "PORT": str(PORT),
           "DATABASE_PATH": str(Path(tmp) / "browser.db")}
    server = subprocess.Popen(
        [sys.executable, str(ROOT / "server.py")], env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_ready()
        with sync_playwright() as pw:
            browser = pw.firefox.launch()
            desktop = browser.new_context(viewport={"width": 1280, "height": 900})
            phone = browser.new_context(
                viewport={"width": 390, "height": 844}, device_scale_factor=2)
            a = desktop.new_page()
            b = phone.new_page()
            errors = []
            for page in (a, b):
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.on("console", lambda msg: errors.append(msg.text)
                        if msg.type == "error" else None)

            a.goto(BASE)
            a.screenshot(path=str(OUT / "desktop-home.png"))
            signup_via_sample(a, "BrowserAda", "ada@browser.test")
            a.screenshot(path=str(OUT / "desktop-matches.png"))
            assert "demo person" in a.inner_text("#matches").lower()

            signup_by_hand(b, "BrowserBen", "ben@browser.test",
                           ["Ramen", "Books", "Coffee", "Climbing"])
            b.screenshot(path=str(OUT / "phone-matches.png"))
            # Ben says hi to Ada.
            ada_card = b.locator(".match-card", has_text="BrowserAda")
            ada_card.locator("button", has_text="Say hi").first.click()
            b.wait_for_selector(".match-card:has-text('Waiting for them')")

            # Ada's page updates by polling: Ben said hi.
            a.wait_for_selector(".match-card:has-text('BrowserBen said hi to you')",
                                timeout=15000)
            ben_card = a.locator(".match-card", has_text="BrowserBen")
            ben_card.locator("button", has_text="Say hi back").click()
            a.wait_for_selector(".match-card:has-text('chat is open')", timeout=10000)

            # Ada opens chat and types; a poll must not erase the draft.
            ben_card.locator("button", has_text="Open chat").click()
            a.wait_for_selector("#chat-box:not([hidden])")
            a.fill("#chat-input", "Draft that must survive polling")
            a.wait_for_timeout(5000)
            assert a.input_value("#chat-input") == "Draft that must survive polling"
            a.fill("#chat-input", "Hi Ben! Ramen fan too?")
            a.click("#chat-form button[type=submit]")
            a.wait_for_selector(".bubble.mine:has-text('Ramen fan')")

            # Ben (phone) sees the chat and replies.
            b.click("#tab-chats")
            b.wait_for_selector(".conversation:has-text('BrowserAda')", timeout=15000)
            b.click(".conversation:has-text('BrowserAda')")
            b.wait_for_selector(".bubble:has-text('Ramen fan')", timeout=10000)
            b.fill("#chat-input", "Yes! Best bowl near you?")
            b.click("#chat-form button[type=submit]")
            b.wait_for_selector(".bubble.mine:has-text('Best bowl')")
            b.screenshot(path=str(OUT / "phone-chat.png"))

            # Ada receives Ben's reply without reloading.
            a.wait_for_selector(".bubble:has-text('Best bowl')", timeout=15000)
            a.screenshot(path=str(OUT / "desktop-chat.png"))

            # Filters work.
            a.click("#tab-matches")
            a.select_option("#filter-region", "Asia")
            a.wait_for_timeout(800)
            assert "BrowserBen" not in a.inner_text("#matches")
            a.select_option("#filter-region", "")

            # Dark mode rendering (phone).
            dark = browser.new_context(
                viewport={"width": 390, "height": 844}, color_scheme="dark")
            dark_page = dark.new_page()
            dark_page.goto(BASE)
            dark_page.screenshot(path=str(OUT / "phone-home-dark.png"))

            # PDF statement upload (PDF.js reads it in the browser).
            pdf_path = Path(tmp) / "statement.pdf"
            lines = ["01/03 ICHIRAN RAMEN 18.40", "01/04 WATERSTONES BOOKS 12.00",
                     "01/05 MOVEMENT CLIMBING GYM 24.00",
                     "01/06 CARD PAYMENT THANK YOU -450.00"]
            stream = "BT /F1 14 Tf 50 750 Td " + " ".join(
                f"({line}) Tj 0 -24 Td" for line in lines) + " ET"
            objects = [
                "<< /Type /Catalog /Pages 2 0 R >>",
                "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                "/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
                f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
                "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            ]
            pdf = "%PDF-1.4\n"
            offsets = []
            for i, obj in enumerate(objects, 1):
                offsets.append(len(pdf.encode()))
                pdf += f"{i} 0 obj\n{obj}\nendobj\n"
            xref = len(pdf.encode())
            pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
            for off in offsets:
                pdf += f"{off:010d} 00000 n \n"
            pdf += (f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\n"
                    f"startxref\n{xref}\n%%EOF")
            pdf_path.write_bytes(pdf.encode())
            pdf_ctx = browser.new_context(viewport={"width": 1280, "height": 900})
            pdf_page = pdf_ctx.new_page()
            pdf_page.goto(BASE)
            pdf_page.set_input_files("#statement-file", str(pdf_path))
            pdf_page.wait_for_selector("#view-choose:not([hidden])", timeout=20000)
            found = pdf_page.inner_text("#found-interests")
            assert "Ramen" in found and "Books" in found, found
            pdf_page.screenshot(path=str(OUT / "desktop-pdf-choose.png"))

            # Keyboard: first Tab reaches the skip link.
            pdf_page.goto(BASE)
            pdf_page.keyboard.press("Tab")
            assert pdf_page.evaluate(
                "document.activeElement.className") == "skip-link"

            browser.close()
            real_errors = [e for e in errors
                           if "favicon" not in e and "net::ERR" not in e]
            assert not real_errors, f"browser errors: {real_errors}"
        print("browser flow OK; screenshots in", OUT)
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
