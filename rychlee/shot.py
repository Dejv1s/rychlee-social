#!/usr/bin/env python3
"""Obrázky a karusely: HTML -> JPG.

python3 shot.py stranka.html vystup/ 1080x1350 [1200x1350 ...]
Když stránka obsahuje prvky .slide, uloží se každý zvlášť (slide-01.jpg ...) a k nim nahled.jpg s mřížkou.
Jinak se uloží celá stránka jednou pro každý rozměr (obrazek-1080x1350.jpg ...).
"""
import sys, pathlib
from PIL import Image
from playwright.sync_api import sync_playwright

page, out, sizes = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]), sys.argv[3:] or ["1080x1350"]
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--allow-file-access-from-files"])
    for size in sizes:
        w, h = map(int, size.split("x"))
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.goto(page.as_uri())
        pg.evaluate("Promise.all([...document.fonts].map(f => f.load())).then(() => 0)")
        pg.wait_for_timeout(300)
        slides = pg.query_selector_all(".slide")
        if slides:
            files = []
            for i, s in enumerate(slides, 1):
                files.append(out / f"slide-{i:02d}.jpg"); s.screenshot(path=files[-1], type="jpeg", quality=93)
            sheet = Image.new("RGB", (4 * 440, -(-len(files) // 4) * 550))
            for i, f in enumerate(files):
                sheet.paste(Image.open(f).resize((432, 540)), (i % 4 * 440, i // 4 * 550))
            sheet.save(out / "nahled.jpg", quality=88)
        else:
            pg.screenshot(path=out / f"obrazek-{size}.jpg", type="jpeg", quality=94)
    b.close()
print("hotovo", out)
