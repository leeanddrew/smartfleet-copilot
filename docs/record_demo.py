"""Record docs/demo.gif (and docs/demo.mp4), the README demo: a guided tour of St Patrick's Day, Tue 17 Mar 2026.

A "camera" pans and zooms over full-page screenshots of the running app, spotlights the part being explained, and
eases between scenes, so each frame shows one piece at readable size. Needs the app running (`streamlit run
app.py`, with an LLM key and its cached answers), Playwright with Chromium, Pillow and ffmpeg (all dev-only, not in
requirements.txt):

    python docs/record_demo.py docs/demo.gif [http://localhost:8501]
"""
import io
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont
from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1])
BASE = sys.argv[2] if len(sys.argv) > 2 else "http://localhost:8501"
URL = f"{BASE}/?day=2026-03-17&embed=true"
VW, VH, DPR = 1400, 3000, 1.25          # one tall viewport: the whole page without scrolling, so the camera can pan
OUT_W, OUT_H, BAR = 1000, 625, 64       # camera frame (16:10) plus a caption bar
FPS = 12
GIF_W = 880  # the README GIF is scaled down to stay under ~10 MB; the MP4 keeps full size
GREEN, GOLD = "#1d7a4f", "#d99a00"


def font(bold=False):
    for p in (["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
              if bold else ["/System/Library/Fonts/Supplemental/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]):
        if Path(p).exists():
            return ImageFont.truetype(p, 22)
    return ImageFont.load_default()


F, FB = font(), font(bold=True)
shots = []  # each: screenshot (PNG bytes), camera rect, spotlight rect, step, caption, hold seconds, transition seconds


def union(*boxes, pad=16):
    x0 = min(b["x"] for b in boxes) - pad
    y0 = min(b["y"] for b in boxes) - pad
    x1 = max(b["x"] + b["width"] for b in boxes) + pad
    y1 = max(b["y"] + b["height"] for b in boxes) + pad
    return [x0, y0, x1 - x0, y1 - y0]


def fit(rect, margin=40):
    """Grow a rect (CSS px) to the camera's aspect ratio, with a margin, kept inside the page."""
    x, y, w, h = rect
    w, h = w + 2 * margin, h + 2 * margin
    cx, cy = x + rect[2] / 2, y + rect[3] / 2
    if w / h < OUT_W / OUT_H:
        w = h * OUT_W / OUT_H
    else:
        h = w * OUT_H / OUT_W
    w, h = min(w, VW), min(h, VW * OUT_H / OUT_W)
    x = min(max(cx - w / 2, 0), VW - w)
    y = min(max(cy - h / 2, 0), VH - h)
    return [x, y, w, h]


def record():
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": VW, "height": VH}, device_scale_factor=DPR)

        def settle(s=2.0):
            time.sleep(s)
            pg.evaluate("document.querySelector('[data-testid=\"stAppScrollToBottomContainer\"]')?.scrollTo(0, 0)")
            time.sleep(0.6)

        def box(locator):
            return locator.first.bounding_box()

        def shot(step, caption, cam, spot=None, hold=2.5, trans=0.8):
            shots.append(dict(png=pg.screenshot(), cam=cam, spot=spot, step=step, caption=caption, hold=hold,
                              trans=trans))

        def set_hour(h):
            s = box(pg.locator('[data-testid="stSlider"]'))
            pad = 8
            pg.mouse.click(s["x"] + pad + (s["width"] - 2 * pad) * h / 23, s["y"] + s["height"] - 14)

        pg.goto(URL, wait_until="networkidle")
        pg.wait_for_selector("text=How the scout decided", timeout=180000)
        pg.wait_for_selector("text=Written by", timeout=180000)
        settle(8)  # map tiles

        top = union(box(pg.locator('[data-testid="stDateInput"]')), box(pg.get_by_text("Tomorrow's dispatch")),
                    box(pg.locator('[data-testid="stPlotlyChart"]')), pad=10)
        shot("1  Pick a night.", "Replay any night of the test year. Here: 6 pm Monday, planning St Patrick's Day.",
             fit([0, 0, VW, top[1] + top[3]], 0), spot=union(box(pg.locator('[data-testid="stDateInput"]')),
                                                              box(pg.get_by_text("Tomorrow's dispatch")), pad=8),
             hold=3.2, trans=0)

        # ---- the map, swept through the day
        m = box(pg.locator('[data-testid="stPlotlyChart"]'))
        map_cam = fit(union(m, pad=0), 20)
        hours = [17, 18, 19, 20, 21, 22]  # after the parade, so gold outlines first appear in step 4
        for i, h in enumerate(hours):
            set_hour(h)
            settle(2.2)
            shot("2  The map.", f"{h - 12} pm. Red: GBM stages more cabs than the usual rule. Blue: fewer.",
                 map_cam, spot=union(m, pad=4), hold=0.8 if i < len(hours) - 1 else 2.0, trans=0.5 if i == 0 else 0.2)

        # ---- the event scout
        card = box(pg.locator('[data-testid="stAlert"]', has_text="Patricks"))
        head = box(pg.locator("h4", has_text="Event alerts"))
        btns = box(pg.get_by_role("button", name="Show on map"))
        alert_area = union(head, card, btns, pad=12)
        shot("3  Event scout (AI agent).", "It read tomorrow's 4 permits, found last year's parade and measured it.",
             fit(alert_area, 30), spot=alert_area, hold=3.4, trans=0.8)
        shot("3  Event scout (AI agent).", "Code checks the flag. Last year: 56% of usual pickups here.",
             fit(alert_area, 30), spot=union(card, pad=6), hold=3.6, trans=0.3)

        pg.get_by_role("button", name="Show on map").first.click()
        settle(4)
        m = box(pg.locator('[data-testid="stPlotlyChart"]'))
        shot("4  Show on map.", "11 am: parade zones in gold. GBM still plans more cabs there.",
             fit(union(m, pad=0), 20), spot=union(m, pad=4), hold=3.4, trans=0.8)

        # ---- zone plan + reveal
        sel = pg.locator("[data-testid=stSelectbox]").first
        sel.click()
        pg.keyboard.type("Midtown Center", delay=30)
        pg.keyboard.press("Enter")
        settle(4)
        zc = box(pg.locator('[data-testid="stPlotlyChart"]').nth(1))
        zs = box(sel)
        shot("5  Zone plan.", "Midtown Center: GBM (blue) vs usual rule (orange); parade hours shaded.",
             fit(union(zs, zc, pad=0), 20), spot=union(zc, pad=4), hold=3.0, trans=0.8)
        pg.get_by_text("Reveal what actually happened").click()
        settle(4)
        zc = box(pg.locator('[data-testid="stPlotlyChart"]').nth(1))
        shot("6  Reveal (backtest).", "Actual demand (black) fell far below GBM during the parade.",
             fit(union(zs, zc, pad=0), 20), spot=union(zc, pad=4), hold=3.8, trans=0.3)

        # ---- briefing
        bh = box(pg.locator("h4", has_text="AI briefing"))
        bw = box(pg.get_by_text("Written by", exact=False))
        br = union(bh, bw, pad=10)
        shot("7  AI briefing.", "One LLM call turns the computed numbers into a dispatcher note.",
             fit(br, 30), spot=br, hold=3.2, trans=0.8)

        # ---- ask the map
        pg.get_by_role("button", name="Where does GBM cut the most cabs?").click()
        pg.wait_for_function("document.querySelectorAll('[data-testid=stChatMessage]').length >= 2", timeout=180000)
        settle(3)
        msgs = pg.locator('[data-testid="stChatMessage"]')
        chat = union(box(pg.locator("h4", has_text="Ask the map")), msgs.nth(msgs.count() - 1).bounding_box(), pad=12)
        shot("8  Ask the map.", "Answers come only from read-only lookups, listed under each answer.",
             fit(chat, 30), spot=chat, hold=4.0, trans=0.8)

        # ---- dollars
        metrics = pg.locator('[data-testid="stMetric"]')
        k = [metrics.nth(i).bounding_box() for i in range(metrics.count())][-4:]
        tbl = box(pg.locator('[data-testid="stDataFrame"]'))
        cost = union(*k, tbl, pad=12)
        shot("9  The cost of errors.", "Missed rides and idle cabs, priced with the Project 1 cost model.",
             fit(cost, 30), spot=cost, hold=3.6, trans=0.8)
        shot("", "SmartFleet Copilot: GBM forecast, AI briefing, event scout and chat for 49 NYC zones",
             fit([0, 0, VW, top[1] + top[3]], 0), hold=2.2, trans=1.0)
        b.close()


# ---------------------------------------------------------------- rendering
def ease(t):
    return t * t * (3 - 2 * t)


def crop(img, cam):
    x, y, w, h = (v * DPR for v in cam)
    return img.crop((round(x), round(y), round(x + w), round(y + h))).resize((OUT_W, OUT_H), Image.LANCZOS)


def spotlight(frame, cam, spot, strength):
    """Dim everything outside `spot` (CSS px rect) and outline it; strength 0..1 fades the effect in."""
    if not spot or strength <= 0:
        return frame
    sx, sy = OUT_W / cam[2], OUT_H / cam[3]
    r = [(spot[0] - cam[0]) * sx, (spot[1] - cam[1]) * sy, (spot[0] + spot[2] - cam[0]) * sx,
         (spot[1] + spot[3] - cam[1]) * sy]
    dim = ImageEnhance.Brightness(frame).enhance(1 - 0.38 * strength)
    mask = Image.new("L", frame.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(r, radius=10, fill=255)
    out = Image.composite(frame, dim, mask)
    if strength > 0.5:
        ImageDraw.Draw(out).rounded_rectangle(r, radius=10, outline=GOLD, width=3)
    return out


def caption_bar(frame, step, text):
    canvas = Image.new("RGB", (OUT_W, OUT_H + BAR), GREEN)
    canvas.paste(frame, (0, 0))
    d = ImageDraw.Draw(canvas)
    f, fb = F, FB
    while d.textlength(step, font=fb) + 12 + d.textlength(text, font=f) > OUT_W - 40 and f.size > 15:
        f, fb = f.font_variant(size=f.size - 1), fb.font_variant(size=fb.size - 1)  # shrink to fit one line
    x, y = 20, OUT_H + (BAR - f.size) // 2 - 2
    if step:
        d.text((x, y), step, font=fb, fill="white")
        x += d.textlength(step, font=fb) + 12
    d.text((x, y), text, font=f, fill="white")
    return canvas


def render(tmp: Path) -> int:
    n, prev, prev_img = 0, None, None

    def emit(img, count):
        nonlocal n
        for _ in range(max(1, count)):
            img.save(tmp / f"f{n:05d}.png")
            n += 1

    for s in shots:
        img = Image.open(io.BytesIO(s["png"])).convert("RGB")
        steps = round(s["trans"] * FPS) if prev else 0
        for i in range(1, steps + 1):  # ease the camera from the previous view and cross-fade the screenshots
            t = ease(i / steps)
            cam = [a + (b - a) * t for a, b in zip(prev["cam"], s["cam"])]
            f = Image.blend(crop(prev_img, cam), crop(img, cam), t)
            emit(caption_bar(f, s["step"], s["caption"]), 1)
        fade = max(1, round(0.3 * FPS))
        for i in range(1, fade + 1):  # spotlight fades in
            emit(caption_bar(spotlight(crop(img, s["cam"]), s["cam"], s["spot"], i / fade), s["step"], s["caption"]), 1)
        emit(caption_bar(spotlight(crop(img, s["cam"]), s["cam"], s["spot"], 1), s["step"], s["caption"]),
             round(s["hold"] * FPS) - fade)
        prev, prev_img = s, img
    return n


def main():
    record()
    tmp = Path(tempfile.mkdtemp())
    n = render(tmp)
    pal = tmp / "palette.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(tmp / "f%05d.png"),
                    "-vf", f"scale={GIF_W}:-1:flags=lanczos,palettegen=stats_mode=diff:max_colors=96", str(pal)], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(tmp / "f%05d.png"),
                    "-i", str(pal), "-lavfi", f"scale={GIF_W}:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
                    "-loop", "0", str(OUT)], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(tmp / "f%05d.png"),
                    "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "22", "-movflags", "+faststart",
                    str(OUT.with_suffix(".mp4"))], check=True)
    shutil.rmtree(tmp)
    print(f"{n} frames, {n / FPS:.1f} s -> {OUT} ({OUT.stat().st_size / 1e6:.1f} MB), "
          f"{OUT.with_suffix('.mp4')} ({OUT.with_suffix('.mp4').stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
