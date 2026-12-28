import os, json, sys
from playwright.sync_api import sync_playwright
from pathlib import Path

src = Path(sys.argv[1]).resolve().as_uri()
rows = []
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ["CHROMIUM_PATH"])
    for w in [390, 1280]:
        p = browser.new_page(viewport={"width": w, "height": 842}, offline=True)
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(src)
        audio = p.locator("audio")
        assert audio.count() == 44
        p.evaluate(
            "Promise.all(Array.from(document.querySelectorAll('audio'),a=>new Promise((resolve,reject)=>{if(a.duration>0) return resolve(); a.onloadedmetadata=resolve;a.onerror=()=>reject(Error('audio'));a.load()})))"
        )
        assert p.evaluate("document.body.scrollWidth <= innerWidth")
        results = {}
        for k, n in [("fr", 2), ("en", 29), ("zh", 8), ("", 39)]:
            p.locator('[data-filter="' + k + '"]').click()
            results[k or "total"] = p.locator(
                "#catalogue article.sample:visible"
            ).count()
            assert results[k or "total"] == n
        assert not errors, errors
        rows.append(
            dict(width=w, readableAudio=audio.count(), filters=results, offline=True)
        )
        p.close()
    print(json.dumps(dict(version=browser.version, viewports=rows), indent=2))
    browser.close()
