"""Record docs/demo.gif, the README demo (storm night of 25 Jan 2026).

Needs the app running (`streamlit run app.py`, with an LLM key and its cached answers) and Playwright with
Chromium plus Pillow, which are dev-only and not in requirements.txt:

    python docs/record_demo.py docs/demo.gif [http://localhost:8501]
"""
import sys
import time

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

OUT = sys.argv[1]
BASE = sys.argv[2] if len(sys.argv) > 2 else "http://localhost:8501"
URL = f"{BASE}/?day=2026-01-25&embed=true"
W, H, GIF_W = 1300, 1000, 1000
FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 21)
FONT_B = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 21)
frames, durations = [], []


def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H})
        scroller = '[data-testid="stAppScrollToBottomContainer"]'

        def scroll_to(y):
            pg.evaluate(f"document.querySelector('{scroller}').scrollTo(0, {y})")
            time.sleep(0.8)

        def scroll_el(sel, offset=-20):
            y = pg.evaluate(f"""() => {{ const s = document.querySelector('{scroller}');
                const e = document.querySelector('{sel}'); return e.getBoundingClientRect().top + s.scrollTop; }}""")
            scroll_to(max(0, y + offset))

        def snap(ms, step, caption):
            img = Image.open(__import__("io").BytesIO(pg.screenshot())).convert("RGB")
            bar = 46
            canvas = Image.new("RGB", (W, H + bar), "#1d7a4f")
            canvas.paste(img, (0, 0))
            d = ImageDraw.Draw(canvas)
            d.text((18, H + 11), step, font=FONT_B, fill="white")
            d.text((18 + d.textlength(step, font=FONT_B) + 12, H + 11), caption, font=FONT, fill="white")
            canvas = canvas.resize((GIF_W, round((H + bar) * GIF_W / W)), Image.LANCZOS)
            frames.append(canvas)
            durations.append(ms)

        def set_hour(h):
            box = pg.locator('[data-testid="stSlider"]').bounding_box()
            pad = 8
            x = box["x"] + pad + (box["width"] - 2 * pad) * h / 23
            pg.mouse.click(x, box["y"] + box["height"] - 14)
            time.sleep(3.5)

        pg.goto(URL, wait_until="networkidle")
        pg.wait_for_selector("text=Written by", timeout=120000)
        scroll_to(0)
        time.sleep(7)  # map tiles
        snap(4200, "1  Pick a night.", "Sun 25 Jan 2026, seen at 6 pm the evening before: a winter storm warning is out.")

        scroll_to(500)
        time.sleep(1.5)
        snap(5200, "2  AI briefing.", "One LLM call turns the computed numbers into a note; the storm caution is decided by code.")
        scroll_to(0)
        time.sleep(2)

        for h, cap in [(8, "8 am: GBM stages fewer cabs than the usual rule (blue) across Midtown."),
                       (0, "Midnight: GBM adds cabs in the East and West Village (red)."),
                       (18, "6 pm: back to the evening peak.")]:
            set_hour(h)
            time.sleep(2.5)
            snap(2300, "3  Map by hour.", cap)

        pg.get_by_text("GBM cabs", exact=True).click()
        time.sleep(5)
        snap(2300, "3  Map by hour.", "Or show either model's cabs instead of the difference.")
        pg.get_by_text("GBM minus naive", exact=True).click()
        time.sleep(4)

        sel = pg.locator("[data-testid=stSelectbox]").first
        sel.click()
        pg.keyboard.type("Midtown Center", delay=40)
        pg.keyboard.press("Enter")
        time.sleep(4)
        scroll_el('[data-testid="stSelectbox"]', -10)
        time.sleep(2)
        snap(3000, "4  Zone plan.", "Midtown Center hour by hour: GBM (blue) vs the four-week average (orange).")

        pg.get_by_role("button", name="How many cabs at JFK between 5 and 8 pm?").click()
        pg.wait_for_selector("text=Looked up", timeout=120000)
        time.sleep(2)
        scroll_to(10 ** 6)
        time.sleep(1.5)
        snap(4800, "5  Ask the map.", "Answers come only from read-only lookups, listed under each answer.")

        box = pg.locator("[data-testid=stChatInputTextArea]")
        q = "How many cabs should I send to Williamsburg?"
        box.click()
        for i in range(0, len(q), 9):
            box.type(q[i:i + 9], delay=15)
            snap(180, "5  Ask the map.", "Out of scope questions are declined...")
        box.press("Enter")
        pg.wait_for_function("document.querySelectorAll('[data-testid=stChatMessage]').length >= 4", timeout=120000)
        time.sleep(2)
        scroll_to(10 ** 6)
        time.sleep(1.5)
        snap(4200, "5  Ask the map.", "...instead of guessing: Brooklyn is not in the 49 modelled zones.")

        pg.get_by_text("Reveal what actually happened").click()
        time.sleep(4)
        scroll_el('[data-testid="stSelectbox"]', -10)
        time.sleep(2)
        snap(3600, "6  Reveal what happened.", "Backtest only: actual demand (black) collapsed in the storm.")
        y = pg.evaluate(f"""() => {{ const s = document.querySelector('{scroller}');
            const e = [...document.querySelectorAll('[data-testid="stMetric"]')].pop();
            return e.getBoundingClientRect().top + s.scrollTop; }}""")
        scroll_to(y - 430)
        time.sleep(2)
        snap(5200, "6  Reveal what happened.", "Each model's errors in dollars: GBM still cost $111,561 less than the usual rule.")
        b.close()

    frames[0].save(OUT, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
    print(f"{len(frames)} frames, {sum(durations) / 1000:.1f} s")


if __name__ == "__main__":
    main()
