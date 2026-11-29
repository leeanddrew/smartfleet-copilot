"""Build docs/project2_plan.pdf (the 2-page Project 2 plan) with reportlab.

    ../ai-edge-nyc-taxi-demand/.venv/bin/python docs/build_plan.py

Uses the annotated app screenshots in docs/img/ (captured from the running app, storm day 25 Jan 2026).
"""
import math
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

HERE = Path(__file__).parent
OUT = HERE / "project2_plan.pdf"
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
pdfmetrics.registerFont(TTFont("DV", FONT_DIR / "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DVB", FONT_DIR / "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFontFamily("DV", normal="DV", bold="DVB", italic="DV", boldItalic="DVB")

GREEN = colors.HexColor("#1d7a4f")
GREEN_BG = colors.HexColor("#e7f2ec")
INK = colors.HexColor("#1f2933")
MUTED = colors.HexColor("#5b6670")
RULE = colors.HexColor("#d5dae0")
HEAD_BG = colors.HexColor("#eef1f5")
BLUE, BLUE_BG = colors.HexColor("#257de0"), colors.HexColor("#e9f2fd")
RED, RED_BG = colors.HexColor("#c0392b"), colors.HexColor("#fbeaea")

body = ParagraphStyle("body", fontName="DV", fontSize=8.6, leading=11.4, textColor=INK)
small = ParagraphStyle("small", parent=body, fontSize=7.4, leading=9.4, textColor=MUTED)
cell = ParagraphStyle("cell", parent=body, fontSize=8, leading=10.2)
cellb = ParagraphStyle("cellb", parent=cell, fontName="DVB")
legend = ParagraphStyle("legend", parent=body, fontSize=8.4, leading=11, spaceAfter=5)
h1 = ParagraphStyle("h1", parent=body, fontName="DVB", fontSize=20, leading=23)
sub = ParagraphStyle("sub", parent=body, fontSize=11, leading=14, textColor=MUTED)
h2 = ParagraphStyle("h2", parent=body, fontName="DVB", fontSize=11.5, leading=14, textColor=GREEN, spaceBefore=7,
                    spaceAfter=4, keepWithNext=1)
bullet = ParagraphStyle("bullet", parent=body, leftIndent=9, bulletIndent=0, spaceAfter=1.5)

W = letter[0] - 2 * 0.6 * inch


def P(text, style=body):
    return Paragraph(text, style)


def bullets(items):
    return [Paragraph(t, bullet, bulletText="•") for t in items]


def boxed(flowables, bg, stripe):
    t = Table([[flowables]], colWidths=[W])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("LINEBEFORE", (0, 0), (0, -1), 3, stripe),
                           ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                           ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t


def table(rows, widths, head_bg=HEAD_BG):
    data = [[P(c, cellb) for c in rows[0]]] + [[P(c, cell) for c in r] for r in rows[1:]]
    t = Table(data, colWidths=[w * W for w in widths])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), head_bg), ("LINEBELOW", (0, 0), (-1, 0), 0.8, MUTED),
                           ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("TOPPADDING", (0, 0), (-1, -1), 2.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6),
                           ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]))
    return t


def num(n):
    return f"<font name='DVB' color='#ffffff' backColor='#1d7a4f'>&nbsp;{n}&nbsp;</font>&nbsp;"


def tour(img_path, img_w, items):
    """Screenshot on the left, numbered plain-language legend on the right."""
    from PIL import Image as PILImage
    w_px, h_px = PILImage.open(img_path).size
    img = Image(str(img_path), width=img_w, height=img_w * h_px / w_px)
    leg = [P(f"{num(n)}<b>{title}</b> {text}", legend) for n, title, text in items]
    t = Table([[img, leg]], colWidths=[img_w + 10, W - img_w - 10])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("LEFTPADDING", (1, 0), (1, 0), 10),
                           ("BOX", (0, 0), (0, 0), 0.6, RULE)]))
    return t


# ---------------------------------------------------------------- data-flow diagram
def flow_diagram():
    w, h = W, 205
    d = Drawing(w, h)

    def box(x, y, bw, bh, title, lines, fill, stroke, title_color=INK, fs=7.0):
        d.add(Rect(x, y, bw, bh, rx=5, ry=5, fillColor=fill, strokeColor=stroke, strokeWidth=0.9))
        d.add(String(x + 7, y + bh - 13, title, fontName="DVB", fontSize=8.2, fillColor=title_color))
        for i, ln in enumerate(lines):
            d.add(String(x + 7, y + bh - 25 - 9.4 * i, ln, fontName="DV", fontSize=fs, fillColor=INK))

    def arrow(x1, y1, x2, y2, color=MUTED):
        d.add(Line(x1, y1, x2, y2, strokeColor=color, strokeWidth=1.1))
        a, s = math.atan2(y2 - y1, x2 - x1), 5
        d.add(Polygon([x2, y2, x2 - s * math.cos(a) + s * .55 * math.sin(a), y2 - s * math.sin(a) - s * .55 * math.cos(a),
                       x2 - s * math.cos(a) - s * .55 * math.sin(a), y2 - s * math.sin(a) + s * .55 * math.cos(a)],
                      fillColor=color, strokeColor=color, strokeWidth=0.1))

    def label(x, text):
        d.add(String(x, h - 9, text, fontName="DVB", fontSize=7.4, fillColor=GREEN))

    c0, c1, c2 = 0, 190, 362
    w0, w1, w2 = 166, 150, w - 362
    label(c0, "WHAT GOES IN (all committed in the repo)")
    label(c1, "CODE COMPUTES")
    label(c2, "WHAT THE MANAGER GETS")

    top, bh, gap = h - 16, 41, 5
    inputs = [("Demand forecasts (Project 1)", ["GBM and the usual four-week average", "for 49 zones x 24 hours, every day"],
               BLUE_BG, BLUE),
              ("Weather forecast", ["Open-Meteo, hourly for Midtown: temp,", "rain/snow, wind (as forecast that night)"],
               colors.white, MUTED),
              ("NWS weather alerts", ["Watches, warnings, advisories for", "Manhattan, JFK, LGA, with issue times"],
               RED_BG, RED),
              ("Cost model (Project 1)", ["$ value of a missed ride by zone-hour;", "$18.68 per idle cab-hour"],
               colors.white, MUTED)]
    ys = []
    for i, (t, lines, fill, stroke) in enumerate(inputs):
        y = top - (i + 1) * bh - i * gap
        ys.append(y)
        box(c0, y, w0, bh, t, lines, fill, stroke)
    bottom = ys[-1]

    box(c1, bottom, w1, top - bottom, "Python, no AI", [
        "rides -> cabs (÷ 2.5 rides per cab-hour)", "GBM minus usual rule, per zone-hour",
        "rank zones, totals, peaks", "time-of-day summaries", "weather caution needed? (yes/no)",
        "$ cost of each plan's errors", "", "Night-before guard: actual",
        "pickups stay hidden until the", "manager clicks Reveal; the", "LLM never sees them."],
        HEAD_BG, MUTED, fs=7.0)
    for y in ys:
        arrow(c0 + w0, y + bh / 2, c1, y + bh / 2)

    hh = (top - bottom - 8) / 2
    yd, yl = bottom + hh + 8, bottom
    box(c2, yd, w2, hh, "Dashboard", ["map: more / fewer cabs than usual,", "by hour; zone charts; tomorrow panel",
                                      "(weather + alerts); Reveal backtest"], colors.white, MUTED)
    box(c2, yl, w2, hh, "LLM: explains, never computes", ["Claude Haiku via MIT Parley", "A. writes tomorrow's briefing",
                                                          "B. answers questions through 3", "    read-only lookups"],
        GREEN_BG, GREEN, GREEN)
    arrow(c1 + w1, yd + hh / 2, c2, yd + hh / 2)
    arrow(c1 + w1, yl + hh / 2, c2, yl + hh / 2)
    return d


# ---------------------------------------------------------------- content
img_top, img_bottom = HERE / "img/plan_tour_top.jpg", HERE / "img/plan_tour_bottom.jpg"

story = [
    P("SmartFleet Copilot", h1),
    P("Tomorrow's dispatch, explained: a night-before planning app for a New York City cab fleet", sub),
    Spacer(1, 2),
    P("15.071 The AI Edge · Project 2 (Generative &amp; agentic AI) · Revised 29 Nov 2026 · Due 8 Dec, Demo Day 9 Dec · "
      "Code: github.com/leeanddrew/smartfleet-copilot", small),
    Spacer(1, 7),
    boxed([P("<b>The night-before question.</b> Every evening a fleet operations manager decides how many cabs to send to "
             "each part of Manhattan and the two airports tomorrow. Today that is a rule of thumb: <i>same as the last "
             "four weeks</i>. Our Project 1 forecast (gradient boosting, <b>GBM</b>) would cut the cost of staffing mistakes "
             "from <b>$129.2M to $97.3M a year</b>, but only if dispatchers trust it and use it. <b>SmartFleet Copilot</b> "
             "puts that forecast on a map, shows where it differs from the usual rule and whether tomorrow looks unusual, "
             "and uses an LLM to explain the plan in plain words. <b>Code computes every number; the LLM only explains "
             "them.</b>")], GREEN_BG, GREEN),

    P("1. What the manager sees (a real winter-storm night, 25 Jan 2026)", h2),
    tour(img_top, 4.85 * inch, [
        (1, "Pick a night.", "Any day from Sep 2025 to Aug 2026, shown as it looked at 6 pm the evening before. "
                             "(Taxi data is published months late, so the app replays past nights.)"),
        (2, "The map.", "49 zones colored by how many more (red) or fewer (blue) cabs the forecast wants than the "
                        "usual rule. Click a zone for its hour-by-hour plan."),
        (3, "Hour.", "Slide through tomorrow; or show either plan's cab counts instead of the difference."),
        (4, "Tomorrow.", "The weather forecast and official NWS alerts known that evening, here a Winter Storm "
                         "Warning."),
        (5, "AI briefing.", "A five-bullet note the LLM writes from the numbers on the page, ending with a weather "
                            "caution because code flagged a storm."),
    ]),
    Spacer(1, 6),
    tour(img_bottom, 4.85 * inch, [
        (6, "Ask the map.", "Questions in plain English, e.g. <i>How many cabs at JFK between 5 and 8 pm?</i> Answers "
                            "come only from data lookups, listed under each answer. It declines what it cannot know "
                            "(Brooklyn, other dates, what actually happened)."),
        (7, "Reveal what happened.", "Backtest only: actual pickups and what each plan's mistakes cost. On this night "
                                     "35,365 rides came against 85,554 forecast; the GBM plan still cost $111,561 less "
                                     "than the usual rule."),
    ]),

    PageBreak(),
    P("2. What goes in, and who does what", h2),
    flow_diagram(),
    Spacer(1, 2),
    P("Cabs = forecast rides ÷ 2.5 rides per cab-hour. GBM is Project 1's day-ahead model (no observed weather, test "
      "error 13.6 rides per zone-hour); the usual rule is the same-hour average of the last four weeks.", small),

    P("3. What the LLM does, and what it does not do", h2),
    table([["The LLM does", "The LLM does not"],
           ["<b>Write the nightly briefing</b>: one call per day, from a short list of facts the code computed "
            "(totals, busiest changes, airports, weather, alerts).",
            "<b>Forecast demand or change the plan.</b> The Project 1 model is used unchanged; the manager decides."],
           ["<b>Answer plain-English questions</b> by calling three read-only lookups: one zone's hourly plan, a "
            "ranking of zones, and tomorrow's conditions.",
            "<b>Invent or recompute numbers.</b> Every number must come from the facts or a lookup; an automated "
            "check verifies this."],
           ["<b>Say what it included</b> (\"Midtown\" = 4 zones, \"the airport\" = JFK + LaGuardia) and "
            "<b>decline</b> other boroughs, other dates and requests for actual pickups.",
            "<b>Decide whether to warn about weather</b> (code decides: an alert, snow or 10+ mm of rain), "
            "<b>see actual pickups</b>, or <b>explain the model's reasoning</b> (it can only point to context)."]],
          [0.5, 0.5], head_bg=GREEN_BG),

    P("4. How we check it", h2),
    table([["Check", "What it tests", "Result (Claude Haiku 5.5)"],
           ["E1 · Briefing accuracy", "Briefings for 30 nights (both storms, holidays, the Marathon, ordinary days): "
            "every number must appear in the facts; the weather caution must appear exactly when needed.",
            "924 / 924 numbers correct; caution right on 30 / 30 nights (first version: 951 / 952 and 29 / 30)"],
           ["E2 · Ask-the-map questions", "26 test questions graded by code: lookups, rankings, ambiguous names, "
            "\"why\" questions, 5 that must be declined (incl. a prompt-injection attempt), a follow-up.",
            "26 / 26 passed"],
           ["E3 · Failure gallery", "Annotated successes and failures, each with the fix it led to.",
            "8 cases in eval/gallery.md"]],
          [0.21, 0.52, 0.27]),
    P("One run per check on a low-cost model: a smoke test, not a guarantee. Total LLM cost so far: under $0.10 at list prices.", small),

    P("5. Why it matters, limits, and what is left", h2),
    *bullets([
        "<b>Value:</b> the forecast saves an estimated $31.9M a year over the usual rule (49 zones, simulated with the "
        "Project 1 cost model). A map and a short note make it usable in a 2-minute nightly review, with the usual "
        "plan still on screen for comparison.",
        "<b>Limits:</b> replay only (a real deployment needs same-day trip data); the forecast does not see weather or "
        "events, so on storm nights the app can warn but cannot size the cut; explanations are context, not the "
        "model's reasoning.",
        "<b>Rollout:</b> 4 weeks in shadow mode, then a pilot on part of the fleet; track nightly use, revenue per "
        "cab-hour and how often the manager departs from the plan.",
        "<b>Status:</b> app, LLM features and evaluations are built and on GitHub. Remaining: 5–10 slides for the "
        "operations manager and the 2-minute video (the storm-night walkthrough above), 7–8 Dec; Demo Day 9 Dec.",
    ]),
]


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("DV", 7)
    canvas.setFillColor(MUTED)
    canvas.drawString(0.6 * inch, 0.4 * inch, "SmartFleet Copilot · Project 2 plan")
    canvas.drawRightString(letter[0] - 0.6 * inch, 0.4 * inch, str(doc.page))
    canvas.restoreState()


doc = SimpleDocTemplate(str(OUT), pagesize=letter, leftMargin=0.6 * inch, rightMargin=0.6 * inch,
                        topMargin=0.5 * inch, bottomMargin=0.6 * inch,
                        title="SmartFleet Copilot: Project 2 plan", author="SmartFleet Copilot team")
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print(f"wrote {OUT} ({doc.page} pages)")
