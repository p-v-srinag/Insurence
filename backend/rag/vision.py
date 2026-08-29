"""
vision.py — Motor damage photo classification + statutory depreciation
=======================================================================

Stage: routes damage photos to a vision LLM (Gemini) to classify damaged
components into statutory classes (Bumper→plastic, Metal Panel→metal,
Windshield→glass, Fibre Part→fibre, etc.). The classification is then fed to the
DETERMINISTIC depreciation scales in rules_engine (never computed by the LLM).

Graceful fallback: if no vision provider is configured, we accept a user-typed
component list and still run the deterministic depreciation math — the app never
fabricates.

Returns a normalized list of {"component","class","repair_cost","estimate"}.
"""

from __future__ import annotations

import base64
import os
from typing import List

try:
    import httpx
except Exception:  # noqa: BLE001
    httpx = None

GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")

# normalized mapping: keyword in user/what classifier returns => statutory class
CLASS_KEYWORDS = {
    "bumper": "plastic",
    "plastic": "plastic",
    "polymer": "plastic",
    "rubber": "rubber",
    "tyre": "rubber",
    "windshield": "glass",
    "glass": "glass",
    "headlight": "glass",
    "taillight": "glass",
    "fibre": "fibre",
    "frp": "fibre",
    "metal panel": "metal",
    "door": "metal",
    "fender": "metal",
    "bonnet": "metal",
    "hood": "metal",
    "bumper bar": "metal",
    "radiator": "metal",
    "metal": "metal",
}


def map_component_to_class(component: str) -> str:
    c = component.lower()
    for kw, cls in sorted(CLASS_KEYWORDS.items(), key=lambda x: -len(x[0])):
        if kw in c:
            return cls
    return "metal"


def classify_via_gemini_images(
    image_bytes_list: List[bytes],
    component_hints: List[str],
) -> List[dict]:
    """
    Uses Gemini to identify damaged components in the photos. Falls back to
    component_hints (typed by the user) if the API/key is unavailable.
    Returns list of {"component","class"} (without costs — those stay with the user).
    """
    if not GEMINI_KEY or not httpx:
        # deterministic fallback: map user hints through the class table
        out = []
        for h in component_hints or []:
            out.append({"component": h, "class": map_component_to_class(h)})
        return out

    parts = []
    for b in image_bytes_list:
        b64 = base64.b64encode(b).decode()
        parts.append(
            {
                "inline_data": {
                    "mime_type": _mime(b),
                    "data": b64,
                }
            }
        )
    parts.append(
        {
            "text": (
                "List the vehicle's damaged components exactly. Return JSON array "
                'like [{"component":"Front Bumper","class":"bumper or plastic"},'
                '{"component":"Door","class":"metal panel"}]. '
                "Choose class from: bumper/plastic, metal panel, glass, fibre part, rubber. "
                "Only list components visibly damaged. No commentary."
            )
        }
    )
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent"
    payload = {"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0.0}}
    try:
        resp = httpx.post(url, params={"key": GEMINI_KEY}, json=payload, timeout=120)
        resp.raise_for_status()
        data = resp.json()
        text = "".join(p.get("text", "") for p in (data["candidates"][0]["content"]["parts"]))
        import json, re as _re
        start = text.find("[")
        end = text.rfind("]")
        arr = json.loads(text[start : end + 1]) if start != -1 and end != -1 else []
        return [
            {"component": str(x.get("component", "Unknown")), "class": map_component_to_class(str(x.get("class", "metal")))}
            for x in arr
        ]
    except Exception:  # noqa: BLE001 — fallback to hints
        out = []
        for h in component_hints or []:
            out.append({"component": h, "class": map_component_to_class(h)})
        return out


def _mime(data: bytes) -> str:
    if data[:4] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:2] == b"BM":
        return "image/bmp"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"
