"""
llm_client.py — Fail-safe, multi-provider hosted-LLM client
===========================================================

Routing policy (deterministic, no placeholders):
  1. If GEMINI_API_KEY is set → try Gemini first.
  2. On any GEMINI error (rate limit, quota, network, 5xx) → fall back to
     HUGGINGFACE_API_KEY inference.
  3. If NEITHER key is present → raise LLMUnavailable, so callers can fall
     back to the deterministic/offline path (no hallucination, no guessing).

Each call is a simple HTTP POST so we do not require heavy SDK packages, which
keeps the runtime installable on Python 3.14 / 3.11. Structured JSON extraction
is driven by strict system prompts + the Pydantic schema in the caller.
"""

from __future__ import annotations

import json
import os
import uuid
from typing import Any, Dict, List, Optional

import httpx

# Load backend/.env so keys are available even if this module is imported
# directly without going through main.py's loader.
try:
    import env  # noqa: F401
    env.load_dotenv()
except Exception:  # noqa: BLE001
    pass

GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
HUGGINGFACE_KEY = os.environ.get("HUGGINGFACE_API_KEY", "")
HUGGINGFACE_MODEL = os.environ.get("HUGGINGFACE_MODEL", "meta-llama/Meta-Llama-3-8B-Instruct")


class LLMUnavailable(Exception):
    """Raised when no inference provider is configured/usable."""


def _gemini_chat(system: str, user: str, timeout: float = 90.0) -> str:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-2.0-flash:generateContent"
    )
    payload = {
        "contents": [
            {"role": "user", "parts": [{"text": system + "\n\n" + user}]}
        ],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 4096},
    }
    resp = httpx.post(
        url,
        params={"key": GEMINI_KEY},
        json=payload,
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise LLMUnavailable("Gemini returned no candidates.")
    parts = candidates[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts)


def _huggingface_chat(system: str, user: str, timeout: float = 120.0) -> str:
    url = f"https://api-inference.huggingface.co/models/{HUGGINGFACE_MODEL}"
    headers = {"Authorization": f"Bearer {HUGGINGFACE_KEY}"}
    payload = {
        "inputs": f"{system}\n\n{user}",
        "parameters": {"max_new_tokens": 4096, "temperature": 0.0},
    }
    resp = httpx.post(url, headers=headers, json=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, list) and data:
        return data[0].get("generated_text", "")
    if isinstance(data, dict) and data.get("generated_text"):
        return data["generated_text"]
    raise LLMUnavailable("HuggingFace returned no text.")


def chat(system: str, user: str, timeout: float = 120.0) -> Dict[str, Any]:
    """
    Deterministic multi-provider chat. Returns
    {"text": ..., "provider": ..., "model": ...}.
    Raises LLMUnavailable if no key is usable anywhere.
    """
    errors: List[str] = []
    if GEMINI_KEY:
        try:
            text = _gemini_chat(system, user, timeout=timeout)
            return {"text": text, "provider": "gemini", "model": "gemini-2.0-flash"}
        except Exception as e:  # noqa: BLE001 — deliberate fail-safe
            errors.append(f"GEMINI: {e}")
            # continue to fallback
    if HUGGINGFACE_KEY:
        try:
            text = _huggingface_chat(system, user, timeout=timeout)
            return {"text": text, "provider": "huggingface", "model": HUGGINGFACE_MODEL}
        except Exception as e:  # noqa: BLE001
            errors.append(f"HUGGINGFACE: {e}")

    raise LLMUnavailable(" | ".join(errors) if errors else "No GEMINI_API_KEY or HUGGINGFACE_API_KEY configured.")


def chat_json(schema_instruction: str, user: str, return_meta: bool = False):
    """
    Ask the LLM to return strict JSON for the given schema_instruction. The
    caller is expected to validate the result through Pydantic afterwards.
    If return_meta=True, returns (parsed_dict, provider, model).
    """
    system = (
        "You are an exact data-extraction engine. Return ONLY a single valid JSON "
        "object with no markdown fences, no commentary, no explanation. "
        "Never fabricate values: if a value is not present in the source, use the "
        "safe defaults described. Output must conform exactly to:\n"
        + schema_instruction
    )
    result = chat(system, user)
    text = result["text"]
    # strip fences defensively
    text = text.strip()
    if text.startswith("```"):
        text = "\n".join(line for line in text.splitlines() if not line.strip().startswith("```"))
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1:
            raise LLMUnavailable("LLM output contained no JSON object.")
        parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise LLMUnavailable("LLM JSON was not an object.")
    if return_meta:
        return parsed, result.get("provider"), result.get("model")
    return parsed
