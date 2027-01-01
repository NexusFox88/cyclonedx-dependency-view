"""Exercise the packaged application in an offline browser."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright


def inspect(browser, folder, width, theme):
    failures = []
    page = browser.new_page(
        viewport={"width": width, "height": 920}, offline=True, color_scheme=theme
    )
    page.set_default_timeout(4500)
    page.on("pageerror", lambda e: failures.append(str(e)))
    page.on(
        "request",
        lambda req: (
            failures.append(req.url) if not req.url.startswith("file:") else None
        ),
    )
    page.goto((folder / "index.html").as_uri())
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("svg [data-part-id]").count() == 6
    assert page.locator("[data-from]").count() == 6
    assert page.locator("aside button").count() == 6
    if width == 390:
        assert page.locator(".short-label").first.is_visible()
        assert page.locator("aside button").first.bounding_box()["height"] >= 44
    page.locator("[data-part-id=c5]").press("Enter")
    assert page.locator("#detail button").count() == 2
    assert "currency" in page.locator("h3").inner_text()
    page.locator("#detail button").first.click()
    assert "tax @ 1.2" in page.locator("h3").inner_text()
    assert "checkout" in page.locator("#detail button").first.inner_text()
    page.locator("#more").click()
    page.locator("#fit").click()
    assert page.locator("#find").input_value() == "c3"
    page.keyboard.press("Escape")
    assert not page.locator("#find").input_value()
    page.locator("#find").select_option("c4")
    assert "catalog" in page.locator("#detail button").first.inner_text()
    assert not failures, failures
    page.close()


def main():
    exe = Path("build/cdx-view.pyz").resolve()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        folder = Path(tmp) / "example"
        doc = json.loads(Path("multihop.json").read_bytes())
        doc["metadata"]["component"]["name"] = (
            "Bookshop </script><img src=x> & DIAGRAM_SVG"
        )
        bom = folder.parent / "bom.json"
        bom.write_text(json.dumps(doc))
        subprocess.run([sys.executable, exe, bom, folder], cwd=tmp, check=True)
        browser = p.chromium.launch(channel=os.getenv("CHROME_CHANNEL"))
        for w in (390, 1024, 1440):
            for theme in ("light", "dark"):
                inspect(browser, folder, w, theme)
                print(w, theme, "OK")
        browser.close()


if __name__ == "__main__":
    main()
