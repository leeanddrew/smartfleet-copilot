"""LLM feature A: one call per day turns the computed facts into a short dispatcher note."""
import json
from datetime import date

from smartfleet import llm
from smartfleet.lookups import day_facts

SYSTEM = """You write the night-before dispatch briefing for the operations manager of a New York City yellow-cab \
fleet. Our planning system has already computed tomorrow's numbers; you receive them as JSON. Your job is only to \
turn them into a note a dispatcher can act on in thirty seconds.

What to cover, in this order, as 4 to 6 short bullet points:
1. What kind of day it is: weekday, holiday if any, the weather forecast, and any NWS alerts in force.
2. The overall plan: GBM total cab-hours against the usual rule, and the percentage difference.
3. When the difference is concentrated (use the time-of-day blocks).
4. Where: the zones where GBM adds the most and cuts the most, and the airports.
5. Only if "weather_caution" starts with "yes": a caution, giving its reason, that the GBM forecast does not \
use weather, that on past storm days far fewer rides came than it forecast, and that the manager should be ready \
to cut further. If it is "no", do not mention this at all.

Rules:
- Use only numbers that appear in the JSON, exactly as written (you may add thousands separators, e.g. 34,222). \
Do not add, subtract, round or convert numbers, and do not compute new totals or percentages. You may say \
"fewer" instead of writing a minus sign.
- Times and dates must also come from the JSON.
- Do not guess at causes the JSON does not state.
- Plain bullet points, no headings, under 130 words in total."""


def facts_json(day: date) -> str:
    return json.dumps(day_facts(day), indent=1)


def write_briefing(day: date, model: str | None = None) -> dict:
    """Returns {'text', 'facts', 'response'}; cached on disk per (model, prompt, facts)."""
    facts = facts_json(day)
    resp = llm.create(
        "briefing", model=model or llm.model(), max_tokens=4000, system=SYSTEM,
        messages=[{"role": "user", "content": f"Tomorrow's facts:\n{facts}\n\nWrite the briefing."}])
    if resp["stop_reason"] == "refusal":
        text = "The model declined to write a briefing for this day."
    else:
        text = llm.text_of(resp)
    return {"text": text, "facts": facts, "response": resp}
