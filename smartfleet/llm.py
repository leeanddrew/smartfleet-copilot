"""Thin wrapper around the Anthropic SDK (pointed at MIT Parley via .env) with a disk cache.

Every request is keyed by a hash of its full parameters; a repeated request is answered from
data/llm_cache/ for free. Token usage of real calls is appended to data/llm_cache/usage.jsonl
so spend against the ~$30 budget can be tracked.
"""
import hashlib
import json
import os
import time
from functools import lru_cache
from pathlib import Path

import anthropic
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "llm_cache"
load_dotenv(ROOT / ".env")  # ANTHROPIC_BASE_URL, ANTHROPIC_API_KEY, LLM_MODEL

DEFAULT_MODEL = "claude-haiku-5-5"


def model() -> str:
    return os.environ.get("LLM_MODEL") or DEFAULT_MODEL


def configured() -> bool:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    return bool(key) and not key.endswith("...")  # the .env.example placeholder counts as not configured


@lru_cache
def client() -> anthropic.Anthropic:
    return anthropic.Anthropic(max_retries=3, timeout=120.0)  # reads ANTHROPIC_BASE_URL / ANTHROPIC_API_KEY


def _clean(block: dict) -> dict:
    """Keep only the fields the API accepts back in an assistant turn."""
    keep = {"text": ("type", "text"), "tool_use": ("type", "id", "name", "input"),
            "thinking": ("type", "thinking", "signature"), "redacted_thinking": ("type", "data")}
    return {k: block[k] for k in keep.get(block["type"], block.keys()) if k in block}


def create(purpose: str, **params) -> dict:
    """messages.create with a disk cache. Returns the response as a plain dict (content blocks cleaned)."""
    key = hashlib.sha256(json.dumps(params, sort_keys=True, default=str).encode()).hexdigest()[:32]
    path = CACHE / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text())
    t0 = time.time()
    msg = client().messages.create(**params)
    out = {"id": msg.id, "model": msg.model, "stop_reason": msg.stop_reason,
           "content": [_clean(b.to_dict()) for b in msg.content],
           "usage": {"input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens,
                     "cache_read_input_tokens": msg.usage.cache_read_input_tokens or 0,
                     "cache_creation_input_tokens": msg.usage.cache_creation_input_tokens or 0}}
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out))
    with open(CACHE / "usage.jsonl", "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "purpose": purpose, "model": msg.model,
                            **out["usage"], "seconds": round(time.time() - t0, 1)}) + "\n")
    return out


def text_of(response: dict) -> str:
    return "\n".join(b["text"] for b in response["content"] if b["type"] == "text").strip()
