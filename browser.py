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
    assert page.locator("#detail button").count() == 6
    if width == 390:
        assert page.locator(".short-label").first.is_visible()
        assert page.locator("#detail button").first.bounding_box()["height"] >= 44
    page.locator("[data-part-id=c5]").press("Enter")
    assert page.locator("#route").inner_text() == "Shortest path 1 of 2"
    assert "2.6" in page.locator("#steps").inner_text()
    assert page.locator("[data-from].trace").count() == 3
    page.locator("#alternate").press("Enter")
    assert page.locator("#route").inner_text() == "Shortest path 2 of 2"
    assert "tax @ 1.2" in page.locator("#steps").inner_text()
    assert page.locator("[data-from=c3][data-to=c5].trace").count() == 1
    page.locator("#alternate").click()
    assert "2.6" in page.locator("#steps").inner_text()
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
        source = Path("fixtures/semver.yml").resolve()
        if source.exists():
            target = Path(tmp) / "semver"
            subprocess.run(
                [
                    sys.executable,
                    exe,
                    source,
                    target,
                    "--ort-project",
                    "Maven:com.vdurmont:semver4j:3.1.0",
                    "--scope",
                    "test",
                ],
                cwd=tmp,
                check=True,
            )
            page = browser.new_page(
                offline=True, viewport={"width": 390, "height": 844}
            )
            page.goto((target / "index.html").as_uri())
            page.locator("[data-part-id=c3]").press("Space")
            assert page.locator("#steps li").all_text_contents() == [
                "semver4j @ 3.1.0",
                "junit @ 4.12",
                "hamcrest-core @ 1.3",
            ]
            assert page.locator("#alternate").is_hidden()
            assert page.locator(".trace").count() == 2
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
