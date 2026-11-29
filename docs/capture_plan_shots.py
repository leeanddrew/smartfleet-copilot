"""Capture the two annotated app screenshots in docs/img/ used by docs/build_plan.py.

Needs the app running (`streamlit run app.py`, with an LLM key and its cached answers) and Playwright with
Chromium plus Pillow, which are dev-only and not in requirements.txt:

    python docs/capture_plan_shots.py docs/img [http://localhost:8501]
"""
import io
import sys
import time

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

OUT = sys.argv[1]
BASE = sys.argv[2] if len(sys.argv) > 2 else "http://localhost:8501"
URL = f"{BASE}/?day=2026-01-25&embed=true"
GREEN = "#1d7a4f"
FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 30)
SC = '[data-testid="stAppScrollToBottomContainer"]'


def marker(d, x, y, n):
    r = 24
    d.ellipse([x - r, y - r, x + r, y + r], fill=GREEN, outline="white", width=4)
    d.text((x, y + 1), str(n), font=FONT, fill="white", anchor="mm")


def box(pg, sel, nth=0):
    return pg.locator(sel).nth(nth).bounding_box()


with sync_playwright() as p:
    b = p.chromium.launch()
    # ---- top: controls, map, tomorrow panel, briefing
    pg = b.new_page(viewport={"width": 1300, "height": 1000})
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_selector("text=Written by", timeout=120000)
    pg.evaluate(f"document.querySelector('{SC}').scrollTo(0, 0)")
    time.sleep(7)
    img = Image.open(io.BytesIO(pg.screenshot())).convert("RGB")
    d = ImageDraw.Draw(img)
    marks = [box(pg, "[data-testid=stDateInput]"), box(pg, ".js-plotly-plot"), box(pg, "[data-testid=stSlider]"),
             pg.get_by_text("Tomorrow", exact=True).bounding_box(), pg.get_by_text("AI briefing").bounding_box()]
    offs = [(-34, 30), (16, 16), (-34, 30), (-34, 14), (-40, 14)]
    for n, (m, (dx, dy)) in enumerate(zip(marks, offs), 1):
        marker(d, m["x"] + dx, m["y"] + dy, n)
    img.crop((10, 20, 1260, 900)).save(f"{OUT}/plan_tour_top.jpg", quality=88)

    # ---- bottom: chat answer and the reveal
    pg = b.new_page(viewport={"width": 1300, "height": 1700})
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_selector("text=Written by", timeout=120000)
    pg.get_by_role("button", name="How many cabs at JFK between 5 and 8 pm?").click()
    pg.wait_for_selector("text=Looked up", timeout=120000)
    pg.get_by_text("Reveal what actually happened").click()
    time.sleep(5)
    top = pg.evaluate(f"""() => {{ const s = document.querySelector('{SC}');
        const e = [...document.querySelectorAll('h4')].find(h => h.textContent.includes('Ask the map'));
        return e.getBoundingClientRect().top + s.scrollTop; }}""")
    pg.evaluate(f"document.querySelector('{SC}').scrollTo(0, {top - 20})")
    time.sleep(3)
    img = Image.open(io.BytesIO(pg.screenshot())).convert("RGB")
    d = ImageDraw.Draw(img)
    ask = [h for h in pg.locator("h4").all() if "Ask the map" in h.inner_text()][0].bounding_box()
    rev = pg.get_by_text("Backtest view.").bounding_box()
    marker(d, ask["x"] - 30, ask["y"] + 16, 6)
    marker(d, rev["x"] - 60, rev["y"] + 8, 7)
    tbl = pg.locator("[data-testid=stDataFrame]").last.bounding_box()
    bottom = min(tbl["y"] + tbl["height"] + 12, 1690)
    img.crop((20, max(0, ask["y"] - 30), 1260, bottom)).save(f"{OUT}/plan_tour_bottom.jpg", quality=88)
    print("bottom crop height", bottom - max(0, ask["y"] - 30))
    b.close()
