"""Build docs/project2_plan.pdf (the 2-page Project 2 plan) with reportlab.

    ../ai-edge-nyc-taxi-demand/.venv/bin/python docs/build_plan.py
"""
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).with_name("project2_plan.pdf")
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
pdfmetrics.registerFont(TTFont("DV", FONT_DIR / "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DVB", FONT_DIR / "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("DVM", FONT_DIR / "DejaVuSansMono.ttf"))
pdfmetrics.registerFontFamily("DV", normal="DV", bold="DVB", italic="DV", boldItalic="DVB")

GREEN = colors.HexColor("#1d7a4f")
INK = colors.HexColor("#1f2933")
MUTED = colors.HexColor("#5b6670")
RULE = colors.HexColor("#d5dae0")
HEAD_BG = colors.HexColor("#eef1f5")
PITCH_BG = colors.HexColor("#e7f2ec")
CODE_BG = colors.HexColor("#eef1f5")
LLM_BG = colors.HexColor("#e7f2ec")
HUMAN_BG = colors.HexColor("#fff3d6")

body = ParagraphStyle("body", fontName="DV", fontSize=8.5, leading=11.0, textColor=INK, alignment=TA_LEFT)
small = ParagraphStyle("small", parent=body, fontSize=7.4, leading=9.4, textColor=MUTED)
cell = ParagraphStyle("cell", parent=body, fontSize=7.8, leading=9.8)
cellb = ParagraphStyle("cellb", parent=cell, fontName="DVB")
h1 = ParagraphStyle("h1", parent=body, fontName="DVB", fontSize=19, leading=22)
sub = ParagraphStyle("sub", parent=body, fontSize=10.5, leading=13, textColor=MUTED)
h2 = ParagraphStyle("h2", parent=body, fontName="DVB", fontSize=11, leading=13, textColor=GREEN,
                    spaceBefore=5, spaceAfter=2, keepWithNext=1)
bullet = ParagraphStyle("bullet", parent=body, leftIndent=9, bulletIndent=0, spaceAfter=1)

W = letter[0] - 2 * 0.6 * inch  # text width


def P(text, style=body):
    return Paragraph(text, style)


def bullets(items):
    return [Paragraph(t, bullet, bulletText="•") for t in items]


def table(rows, widths, note=None):
    data = [[P(c, cellb) for c in rows[0]]] + [[P(c, cell) for c in r] for r in rows[1:]]
    t = Table(data, colWidths=[w * W for w in widths], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, MUTED),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]))
    return [t] + ([P(note, small)] if note else [])


def pitch_box(text):
    t = Table([[P(text)]], colWidths=[W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PITCH_BG),
        ("LINEBEFORE", (0, 0), (0, -1), 3, GREEN),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


# ---------------------------------------------------------------- architecture diagram
def diagram():
    w, h = W, 128
    d = Drawing(w, h)

    def box(x, y, bw, bh, title, lines, fill=colors.white, stroke=MUTED):
        d.add(Rect(x, y, bw, bh, rx=4, ry=4, fillColor=fill, strokeColor=stroke, strokeWidth=0.7))
        d.add(String(x + 5, y + bh - 11, title, fontName="DVB", fontSize=7.6, fillColor=INK))
        for i, ln in enumerate(lines):
            d.add(String(x + 5, y + bh - 21 - 8.6 * i, ln, fontName="DV", fontSize=6.5, fillColor=MUTED))

    def arrow(x1, y1, x2, y2):
        d.add(Line(x1, y1, x2, y2, strokeColor=MUTED, strokeWidth=0.8))
        import math
        a = math.atan2(y2 - y1, x2 - x1)
        s = 4
        d.add(Polygon([x2, y2,
                       x2 - s * math.cos(a) + s * 0.55 * math.sin(a), y2 - s * math.sin(a) - s * 0.55 * math.cos(a),
                       x2 - s * math.cos(a) - s * 0.55 * math.sin(a), y2 - s * math.sin(a) + s * 0.55 * math.cos(a)],
                      fillColor=MUTED, strokeColor=MUTED, strokeWidth=0.1))

    def label(x, text):
        d.add(String(x, h - 7, text, fontName="DVB", fontSize=6.8, fillColor=GREEN))

    top = h - 14
    c0, c1, c2, c3 = 0, 132, 250, 418
    w0, w1, w2, w3 = 118, 102, 152, w - 418
    label(c0, "DATA (committed, data/p1/)")
    label(c1, "DATA LAYER")
    label(c2, "COMPUTED BY CODE / WORDED BY LLM")
    label(c3, "OUTPUT")

    bh, gap = 34, 3
    ys = [top - bh, top - 2 * bh - gap, top - 3 * bh - 2 * gap]
    box(c0, ys[0], w0, bh, "P1 forecasts", ["GBM day-ahead + 4-week avg,", "49 zones x 24 h, test year"])
    box(c0, ys[1], w0, bh, "Zone shapes + weather", ["simplified GeoJSON; archived", "Open-Meteo forecasts, NWS flags"])
    box(c0, ys[2], w0, bh, "P1 cost model", ["ride value per zone-hour,", "$18.68 per idle cab-hour"])
    bottom = ys[2]
    box(c1, bottom, w1, top - bottom, "As-of guard", ["view = 6 pm the night", "before the chosen date", "",
                                                       "actual pickups only on", "\"Reveal\", never", "sent to the LLM"])
    for y in ys:
        arrow(c0 + w0, y + bh / 2, c1, y + bh / 2)

    hh = (top - bottom - 8) / 2
    yc, yl = bottom + hh + 8, bottom
    box(c2, yc, w2, hh, "Dashboard views (code)", ["map: cabs (GBM or naive) or difference",
                                                   "zone chart: naive vs GBM by hour",
                                                   "tomorrow panel: weather + alerts",
                                                   "reveal: actuals + $ cost per model"], fill=CODE_BG)
    box(c2, yl, w2, hh, "LLM features (MIT Parley)", ["A. AI briefing: 1 call/day on computed",
                                                       "    facts; cached to disk",
                                                       "B. Ask-the-map chat: 3 read-only",
                                                       "    lookup tools; refuses out of scope"], fill=LLM_BG)
    arrow(c1 + w1, yc + hh / 2, c2, yc + hh / 2)
    arrow(c1 + w1, yl + hh / 2, c2, yl + hh / 2)
    arrow(c2 + w2 / 2, yc, c2 + w2 / 2, yl + hh)
    d.add(String(c2 + w2 / 2 + 4, yc - 6.5, "facts in, words out", fontName="DV", fontSize=6, fillColor=MUTED))

    box(c3, bottom, w3, top - bottom, "Streamlit app", ["replay date picker", "map, chart, panel,", "briefing, chat", "",
                                                         "Ops manager decides", "how many cabs to stage", "(no auto-overrides)"],
        fill=HUMAN_BG, stroke=colors.HexColor("#c98a1a"))
    arrow(c2 + w2, yc + hh / 2, c3, yc + hh / 2)
    arrow(c2 + w2, yl + hh / 2, c3, yl + hh / 2)
    return d


# ---------------------------------------------------------------- content
story = [
    P("SmartFleet Copilot", h1),
    P("Project 2 plan: a night-before dispatch dashboard that puts the Project 1 forecast to work", sub),
    Spacer(1, 2),
    P("15.071 The AI Edge · Project 2 (Generative &amp; agentic AI) · Revised 29 Nov 2026 · Due 8 Dec, Demo Day 9 Dec. "
      "Replaces the earlier 8-page draft. Dropped: the analog-day retrieval library, the 2017–2022 storm download, "
      "event-permit processing and the six-way override backtest. Kept: replay mode, the exported P1 data, the dollar "
      "model, and honesty about limits.", small),
    Spacer(1, 6),
    pitch_box(
        "<b>Pitch.</b> Every night a fleet operations manager decides how many cabs to stage in each Manhattan zone and "
        "at the airports tomorrow. Our Project 1 gradient-boosting forecast would cut the cost of staffing errors from "
        "<b>$129.2M to $97.3M a year</b> against the four-week-average rule fleets use today, but only if dispatchers "
        "trust and use it. <b>SmartFleet Copilot</b> puts the forecast on a map, shows where it disagrees with the usual "
        "rule and whether tomorrow looks unusual, and uses an LLM for two narrow jobs: a short written briefing and "
        "plain-English questions about the plan. Code computes every number; the LLM only puts them into words."),

    P("1. Problem and stakeholder", h2),
    P("<b>Stakeholder:</b> the night operations manager at a yellow-cab fleet (fictional client, real TLC data). "
      "<b>Current process:</b> stage cabs from a same-hour four-week average and adjust by gut feel after checking the "
      "weather. <b>Gap:</b> the better forecast is 1,176 numbers a day (49 zones × 24 hours) in a notebook; nobody "
      "dispatches from that. The manager needs to see <i>what changes versus the usual plan, where, and when</i>, and "
      "whether tomorrow is unusual. The model also has a known blind spot the manager must cover: on the 25 Jan and "
      "23 Feb 2026 winter storms it forecast 2.4× and 3.8× the rides that came. The app puts weather and NWS alerts "
      "next to the numbers so a human can make that call."),

    P("2. What the app does", h2),
    *table([
        ["Feature", "What the manager sees", "How"],
        ["Replay date picker", "Any date from Sep 2025 to Aug 2026, viewed as of 6 pm the night before",
         "As-of data layer"],
        ["Zone map", "49 zones (47 Manhattan + JFK + LGA) colored by cabs needed (toggle GBM or naive) or by "
         "<b>GBM minus naive</b>; hour slider", "Cabs = forecast ÷ 2.5 rides per cab-hour; Plotly or pydeck"],
        ["Zone drill-down", "Click a zone: tomorrow's hourly cabs, naive vs GBM", "Code"],
        ["Tomorrow panel", "Weather forecast (temperature, rain, snow, wind), NWS alert flags, total cabs at peak "
         "(GBM vs naive)", "Archived Open-Meteo forecasts, not observations"],
        ["A. AI briefing", "5–8 line dispatcher note: biggest changes vs usual, totals, weather and alert caveats",
         "LLM, one call per day"],
        ["B. Ask the map", "\"How many cabs at JFK 5–7 pm?\" \"Where does the model add the most cabs?\"",
         "LLM + 3 lookup tools"],
        ["Reveal what actually happened", "Clearly labeled backtest: actual pickups and the $ each model's errors "
         "cost that day; the \"does it matter?\" moment", "P1 cost model"],
        ["Stretch: C, D", "C. \"Parade on 5th Ave Sunday afternoon\" becomes a proposed change (Midtown +15%, "
         "12–5 pm) the manager confirms. D. Explain a zone vs last week from the Poisson GLM multipliers",
         "LLM, structured output"],
    ], [0.17, 0.53, 0.30]),

    P("3. System architecture", h2),
    diagram(),
    Spacer(1, 3),
    P("<b>Division of labor.</b> The P1 model is used unchanged (no retraining). Python computes cabs, differences, "
      "rankings and dollars. The <b>briefing</b> is one fixed LLM call per day whose input is a compact JSON of those "
      "computed facts; the prompt allows no other numbers. The <b>chat</b> is a small tool-use loop over three read-only "
      "lookups: <font name='DVM'>zone_plan(zone, hours)</font>, <font name='DVM'>top_changes(hours, n)</font> and "
      "<font name='DVM'>tomorrow_conditions()</font>. It refuses questions outside the data (Brooklyn, other dates, "
      "actual pickups). The manager makes every staffing decision."),

    P("4. Data", h2),
    *table([
        ["Source", "Used for", "Status"],
        ["P1 forecasts per zone-hour: day-ahead GBM (MAE 13.64), four-week average, actuals",
         "Everything; actuals only on reveal", "Exported, validated"],
        ["P1 cost model: missed ride $14–$81 by zone-hour; idle cab-hour $18.68", "Reveal: $ per model",
         "Exported"],
        ["Zone shapes (taxi_zones.zip → simplified GeoJSON, 49 zones)", "Map", "To export"],
        ["Hourly weather forecasts, test year (archived Open-Meteo GFS)", "Tomorrow panel, briefing", "To export"],
        ["NWS alert flags (IEM): winter, heat, cold, wind, flood", "Tomorrow panel, briefing", "Exported"],
    ], [0.57, 0.28, 0.15]),

    P("5. LLM choices", h2),
    *bullets([
        "<b>Access and cost:</b> MIT Parley API, ~$30 budget (endpoint format and model names to be confirmed). About a "
        "cent per briefing or answer; we develop on a cheap model and cache every response to disk, so reruns cost "
        "nothing.",
        "<b>Prompts:</b> a stable system prompt with the role, a glossary (cabs, naive, GBM) and rules: use only numbers "
        "from the input or tool results, round as given, say \"I don't have that\" rather than guess.",
        "<b>Why no RAG or agent:</b> the data is small and structured, so direct lookups beat retrieval, and a one-call "
        "briefing is reproducible and testable. Out of scope on purpose: analog-day RAG, autonomous forecast "
        "overrides, live data feeds, and retraining the P1 model.",
    ]),

    P("6. Replay mode and leakage", h2),
    P("TLC trip data is published months late, so the prototype cannot forecast the real tomorrow. Instead the manager "
      "picks a test-year date and sees exactly what was known the night before: forecasts, archived weather "
      "<i>forecasts</i> and alerts. Actual pickups appear only after \"Reveal what actually happened\" and never reach the LLM. "
      "Production would need a same-day trip feed, such as the fleet's own dispatch data."),

    P("7. Evaluation", h2),
    *bullets([
        "<b>E1. Briefing accuracy:</b> ~30 days including both storms, holidays, the NYC Marathon and ordinary days. An "
        "automated check extracts every number in each briefing and matches it to the input facts (allowing for "
        "rounding). We report the share of grounded numbers and read each briefing for usefulness.",
        "<b>E2. Chat golden set (~25 questions):</b> exact lookups, rankings, explanations, ambiguity (\"the airport\") and "
        "questions it must refuse: Brooklyn zones, dates outside the replay day, \"what actually happened tomorrow?\". "
        "Graded by code where the answer is a number, by hand otherwise.",
        "<b>E3. Failure gallery:</b> a handful of annotated successes and failures (e.g. a storm day where the briefing "
        "must warn that the forecast is too high) for the README and slides.",
    ]),

    P("8. Impact, adoption and risks", h2),
    *bullets([
        "<b>Value:</b> the $31.9M a year P1 saving versus the four-week average (simulated, 49 zones) only happens if the "
        "forecast is used ($29.8M in the P1 README is the observed-weather GBM). The dashboard turns 1,176 numbers into one map and a short note in a 2-minute nightly review.",
        "<b>Adoption:</b> the naive plan stays on screen next to the GBM plan, so the manager sees the change from "
        "today's practice rather than a black box. Rollout: 4 weeks in shadow mode, then a pilot on part of the fleet. "
        "KPIs: nightly usage, revenue per cab-hour, how often the manager departs from the plan.",
    ]),
    *table([
        ["Risk", "Mitigation"],
        ["LLM states a wrong or invented number", "Facts-only input, read-only tools, automated number check (E1)"],
        ["Model blind to storms and events", "Alerts shown next to the map; briefing flags them; manager decides"],
        ["Data latency (TLC is months behind)", "Replay mode for the prototype; stated plainly in the README"],
        ["API cost or Parley limits", "Cheap development model, disk cache, one briefing call per day"],
    ], [0.40, 0.60]),

    P("9. Timeline", h2),
    *table([
        ["Dates", "Milestone"],
        ["Sun 30 Nov", "Export zone shapes and weather; app without LLM: picker, map, zone chart, tomorrow panel, reveal"],
        ["Mon 1 – Tue 2 Dec", "Confirm Parley endpoint; AI briefing with disk cache; E1 number check"],
        ["Wed 3 – Thu 4 Dec", "Ask-the-map chat with lookup tools; write the golden questions"],
        ["Fri 5 – Sat 6 Dec", "Run E1 and E2, pick the failure gallery, polish the app"],
        ["Sun 7 – Tue 9 Dec", "README, 5–10 slides, 2-minute video (25 Jan storm walkthrough); submit 8 Dec; "
                              "Demo Day 9 Dec"],
    ], [0.20, 0.80], note="Cut line if we fall behind: reduce the chat to a few canned questions; the map, briefing "
                          "and backtest carry the demo."),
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
