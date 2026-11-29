"""E1: briefing accuracy. Every number in a briefing must appear in the facts it was given.

    .venv/bin/python eval/check_briefings.py [--model claude-haiku-5-5]

Writes eval/results/briefings_<model>.csv (one row per day, with the briefing text) and prints a summary.
Briefings are cached on disk (data/llm_cache), so rerunning costs nothing.
Also checks the weather caution: present on days with an NWS alert, snow or >= 10 mm of rain, absent otherwise.
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from smartfleet import llm  # noqa: E402
from smartfleet.briefing import write_briefing  # noqa: E402

# ~30 days: both 2026 storms and their shoulders, other alerts, holidays and big events, plus ordinary days
DAYS = {
    "2026-01-25": "winter storm", "2026-01-26": "storm recovery", "2026-02-22": "blizzard (day 1)",
    "2026-02-23": "blizzard (day 2)", "2025-12-26": "winter storm", "2026-02-07": "extreme cold",
    "2025-11-05": "high wind watch", "2025-10-12": "coastal flood watch", "2026-07-03": "extreme heat",
    "2026-07-05": "flood watch", "2026-08-20": "flood watch; P1 worst unexplained day",
    "2025-09-01": "Labor Day", "2025-11-27": "Thanksgiving", "2025-12-25": "Christmas", "2026-01-01": "New Year",
    "2026-05-25": "Memorial Day", "2026-07-04": "Independence Day", "2025-11-02": "NYC Marathon",
    "2025-09-23": "UN General Assembly", "2026-06-14": "Puerto Rican Day Parade", "2025-12-31": "New Year's Eve",
    "2025-10-15": "ordinary Wed", "2025-11-18": "ordinary Tue", "2026-03-12": "ordinary Thu",
    "2026-03-28": "ordinary Sat", "2026-04-19": "ordinary Sun", "2026-05-14": "ordinary Thu",
    "2026-06-05": "ordinary Fri", "2026-08-11": "ordinary Tue", "2025-09-15": "ordinary Mon",
}
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
CAUTION = re.compile(r"(does not|doesn't|cannot|can't|without)\b[^.]{0,60}\bweather", re.I)


def numbers(text: str) -> list[float]:
    return [float(m.replace(",", "")) for m in NUM.findall(text)]


def weather_signal(facts: dict) -> bool:
    """Independent re-derivation of the caution rule (alert, snow, or >= 10 mm), not read from the facts flag."""
    w = facts["weather_forecast_midtown"]
    return facts["nws_alerts_in_force"] != "none" or w["likely_snow_hours"] != "none" or w["precip_mm_total"] >= 10


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=llm.model())
    args = ap.parse_args()
    if not llm.configured():
        sys.exit("No ANTHROPIC_API_KEY in .env")

    rows = []
    for d, label in DAYS.items():
        b = write_briefing(date.fromisoformat(d), model=args.model)
        facts = json.loads(b["facts"])
        allowed = {abs(x) for x in numbers(b["facts"])}
        found = numbers(b["text"])
        bad = [x for x in found if abs(x) not in allowed]
        signal, caution = weather_signal(facts), bool(CAUTION.search(b["text"]))
        rows.append({"day": d, "label": label, "numbers": len(found), "ungrounded": len(bad),
                     "ungrounded_values": " ".join(f"{x:g}" for x in bad), "weather_signal": signal,
                     "caution": caution, "caution_ok": signal == caution, "words": len(b["text"].split()),
                     "briefing": b["text"]})
        print(f"{d} {label:38s} numbers {len(found):3d}  ungrounded {len(bad)}  caution "
              f"{'ok' if signal == caution else 'WRONG'}{'  ' + rows[-1]['ungrounded_values'] if bad else ''}")

    r = pd.DataFrame(rows)
    out = Path(__file__).with_name("results")
    out.mkdir(exist_ok=True)
    r.to_csv(out / f"briefings_{args.model}.csv", index=False)
    n = r.numbers.sum()
    print(f"\n{args.model}: {n - r.ungrounded.sum()}/{n} numbers grounded ({1 - r.ungrounded.sum() / n:.1%}); "
          f"days with an ungrounded number: {(r.ungrounded > 0).sum()}/{len(r)}; "
          f"weather caution correct on {r.caution_ok.sum()}/{len(r)} days; median {r.words.median():.0f} words")


if __name__ == "__main__":
    main()
