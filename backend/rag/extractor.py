"""
extractor.py — Structured Pydantic extraction of policy rules (Instructor-style)
================================================================================

STAGE 1 of the anti-hallucination architecture. The LLM is confined to SEMANTIC
READING ONLY — it reads the policy text and fills a strict schema. It does NOT
compute anything. All arithmetic happens later in rules_engine.py.

Two paths:
  * LLM path: uses the fail-safe llm_client (GEMINI→HUGGINGFACE) with a strict
    JSON system prompt, then validates through the PolicyRulesSchema Pydantic model.
  * Deterministic fallback: if no LLM is available, extract what is computable
    from the raw text via regex (sum insured, room rent caps, waiting periods,
    copay, clauses) with conservative defaults. This guarantees the demo always
    produces a real, non-hallucinated rules object.
"""

from __future__ import annotations

import json
import os
import re
from typing import List

from pydantic import ValidationError

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schemas import PolicyRulesSchema, RoomRentType  # noqa: E402


def parse_rules(text: str):
    """Extract policy rules from full policy plain-text.

    Returns (PolicyRulesSchema, provenance) where provenance describes how the
    rules were produced (llm:gemini | llm:huggingface | offline_regex), the
    model/provider actually used, and a confidence label. Never fabricates.
    """
    # try LLM first
    try:
        rules, provider, model = _extract_via_llm(text)
        return rules, {
            "path": "llm",
            "provider": provider,
            "model": model,
            "confidence": "high" if provider else "low",
            "msg": f"Extracted via {provider} LLM ({model}).",
        }
    except Exception as e:  # noqa: BLE001
        # deterministic fallback — never fabricate
        rules = _extract_deterministic(text)
        return rules, {
            "path": "offline_regex",
            "provider": None,
            "model": "regex/heuristic",
            "confidence": "low",
            "msg": "LLM unavailable; used conservative regex/heuristic extraction. Fields not found in the text default to neutral values.",
            "reason": str(e)[:200],
        }


# ---------------------------------------------------------------------------
# LLM path
# ---------------------------------------------------------------------------

_SCHEMA_INSTRUCTION = """{
  "policy_name": "string",
  "sum_insured": 0.0,
  "room_rent_type": "no_capping | absolute_limit | percentage_sum_insured",
  "room_rent_limit_per_day": 0.0,
  "icu_rent_limit_per_day": 0.0 or null,
  "proportionate_deduction_clause": true/false,
  "ped_waiting_period_months": 0,
  "specific_ailment_waiting_period_months": 0,
  "initial_waiting_period_days": 0,
  "copay_percentage": 0.0,
  "consumables_covered": true/false,
  "mandatory_exclusions": ["string"],
  "clause_citations": {"clause_name": "page/section"},
  "ayush_covered": true/false,
  "domiciliary_hospitalization_limit": 0.0 or null,
  "daycare_procedures_covered": true,
  "no_claim_bonus_percentage": 0.0,
  "restore_sum_insured": true/false,
  "daily_cash_benefit": 0.0 or null,
  "organ_donor_expenses_covered": true/false,
  "modern_treatment_methods_covered": true/false
}"""


def _extract_via_llm(text: str):
    """Returns (PolicyRulesSchema, provider, model). Raises on failure so
    parse_rules can fall back to the deterministic/regex path."""
    from llm_client import chat_json, LLMUnavailable

    prompt = (
        "Extract the insurance policy rules from the following policy text.\n"
        "IMPORTANT SAFETY RULES:\n"
        "- Only fill a field if the policy explicitly states it; otherwise use 0/false/null defaults.\n"
        "- room_rent_type: choose 'no_capping' if no room-rent cap is mentioned; "
        "'absolute_limit' if a fixed rupee amount/day is given; "
        "'percentage_sum_insured' if a % of sum insured is given.\n"
        "- mandatory_exclusions: list only EXCLUDED conditions/treatments explicitly written.\n"
        "- clause_citations: map clause names to the page/section numbers where they appear.\n"
        "- Do NOT compute, infer, or guess figures that are not in the text.\n\n"
        "POLICY TEXT (truncated):\n" + text[:24000]
    )
    try:
        data, provider, model = chat_json(_SCHEMA_INSTRUCTION, prompt, return_meta=True)
    except TypeError:
        # older call signature without meta
        data = chat_json(_SCHEMA_INSTRUCTION, prompt)
        provider, model = "unknown", None
    # coerce enum-safe fields before validation
    rt = data.get("room_rent_type")
    if rt == "no_capping":
        data["room_rent_type"] = RoomRentType.NO_CAPPING
    elif rt == "absolute_limit":
        data["room_rent_type"] = RoomRentType.ABSOLUTE_LIMIT
    elif rt == "percentage_sum_insured":
        data["room_rent_type"] = RoomRentType.PERCENTAGE_SUM_INSURED
    else:
        data["room_rent_type"] = RoomRentType.NO_CAPPING
    return PolicyRulesSchema(**data), provider, model


# ---------------------------------------------------------------------------
# Deterministic fallback (regex) — conservative, no fabrication
# ---------------------------------------------------------------------------


def _extract_deterministic(text: str) -> PolicyRulesSchema:
    low = text.lower()

    def _num(pattern: str) -> float:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return _to_float(m.group(1))
        return 0.0

    def _to_float(s: str) -> float:
        s = s.replace(",", "").replace("₹", "").replace("Rs", "").replace("rs", "").strip()
        try:
            return float(s)
        except ValueError:
            return 0.0

    sum_insured = _num(r"(?:sum[- ]?insured|sum assured)[^\d]*([\d,]+)")
    room_rent_type = RoomRentType.NO_CAPPING
    room_limit = 0.0
    if "no capping" in low or "no cap" in low:
        room_rent_type = RoomRentType.NO_CAPPING
    elif re.search(r"room rent.*%", low) or re.search(r"% of (?:sum insured|sa)", low):
        room_rent_type = RoomRentType.PERCENTAGE_SUM_INSURED
        m = re.search(r"([\d.]+)\s*%", low)
        room_limit = float(m.group(1)) if m else 0.0
    else:
        m = re.search(r"room rent[^\d]{0,20}([\d,]+)", text, re.IGNORECASE)
        if m:
            room_rent_type = RoomRentType.ABSOLUTE_LIMIT
            room_limit = _to_float(m.group(1))

    icu_limit = None
    m = re.search(r"icu[^\d]{0,20}([\d,]+)", text, re.IGNORECASE)
    if m:
        icu_limit = _to_float(m.group(1))

    ped_months = _num(r"(?:pre[- ]?existing|ped)[^\d]{0,30}(\d{1,3})\s*months?")
    specific_months = _num(r"(?:specific ailment|disease specific)[^\d]{0,30}(\d{1,3})\s*months?")
    initial_days = _num(r"(?:initial waiting|cooling[ -]off|first year)[^\d]{0,30}(\d{1,3})\s*days?")
    copay = _num(r"(?:co[- ]?pay(?:ment)?)[^\d]{0,20}([\d.]+)\s*%")

    mandatory_exclusions = _extract_exclusions(text)

    clause_citations = {}
    for head in ("waiting period", "room rent", "sub-limit", "co-pay", "exclusions", "consumables", "schedule of benefits"):
        m = re.search(r"(?im)^\s*" + re.escape(head) + r"\b[:\s]*", text)
        if m:
            clause_citations[head.title()] = f"Section (search: '{head}')"

    return PolicyRulesSchema(
        policy_name=_first_line(text) or "Policy Document",
        sum_insured=sum_insured,
        room_rent_type=room_rent_type,
        room_rent_limit_per_day=room_limit,
        icu_rent_limit_per_day=icu_limit,
        proportionate_deduction_clause=bool(
            (room_limit and room_rent_type in (RoomRentType.ABSOLUTE_LIMIT, RoomRentType.PERCENTAGE_SUM_INSURED))
            or "proportionate" in low
        ),
        ped_waiting_period_months=int(ped_months),
        specific_ailment_waiting_period_months=int(specific_months),
        initial_waiting_period_days=int(initial_days),
        copay_percentage=copay,
        consumables_covered=_consumables_covered(low),
        mandatory_exclusions=mandatory_exclusions,
        clause_citations=clause_citations,
        ayush_covered="ayush" in low and "excluded" not in low,
        daycare_procedures_covered="daycare" in low,
        no_claim_bonus_percentage=_num(r"no[- ]?claim bonus[^\d]{0,15}([\d.]+)\s*%"),
        restore_sum_insured="restore" in low,
        daily_cash_benefit=float(_num(r"daily cash[^\d]{0,15}([\d,]+)")),
        organ_donor_expenses_covered="organ donor" in low,
        modern_treatment_methods_covered="modern treatment" in low or "robotic" in low,
    )


def _consumables_covered(low: str) -> bool:
    """Conservatively assume consumables are NOT covered unless the policy
    explicitly states they are covered / payable. Check negative first so that
    'consumables are not covered' does not trigger the positive rule."""
    if re.search(r"(consumables?|non[- ]?payable)[^\n]{0,40}(not covered|not payable|excluded|not paid)", low):
        return False
    if re.search(r"consumables?[^\n]{0,40}(covered|payable|paid|included)", low):
        return True
    # no explicit statement -> default to not covered (conservative)
    return False


def _extract_exclusions(text: str) -> List[str]:
    """Conservative, heading-bound exclusion extraction. Searches for the
    'Exclusions' heading and captures its bulleted/mixed list, stopping at the
    next likely section heading. Never guesses — returns [] if unclear."""
    low = text.lower()
    m = re.search(r"(?i)exclusions?\s*:?\s*\n*\s*", text)
    if not m:
        return []
    blob = text[m.end():]
    # stop at the next heading-like line. A heading is: a non-bulleted line of
    # Title-Case words (Section-style), optionally ending ': value', OR a
    # numbered clause/schedule line. We intentionally require Title-Case so a
    # lowercase/phrase exclusion bullet is not mistaken for a heading.
    heading = re.compile(
        r"(?im)^\s*(?:\d+(?:\.\d+)*[.)]\s*|\b(?:section|clause|schedule)\b\s+[\w.]+\s*[.:]?\s*)?"
        r"(?:[A-Z][a-z]+)(?:\s+[A-Z][a-z]+){1,6}(?:\s*:\s*[^:\n]{0,60})?\s*$"
    )
    mh = heading.search(blob)
    if mh and mh.start() > 0:
        blob = blob[: mh.start()]
    blob = blob.strip()
    if not blob:
        return []
    parts = []
    for chunk in re.split(r"[;,\n•·\-]", blob):
        seg = " ".join(chunk.split())
        # drop lines that are just boilerplate (long prose, boilerplate fanout)
        if len(seg) > 2 and not re.match(r"(?i)^(i understand|please note|in case|subject to|however|provided)", seg):
            parts.append(seg[:120])
    return parts[:12]


def _first_line(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line and len(line) < 120:
            return line
    return ""


# convenience for tests / CLI
if __name__ == "__main__":
    sample = """
    Policy Name: Aarogya Shield
    Sum Insured: 5,00,000
    Room Rent shall not exceed 1% of Sum Insured per day.
    ICU Rent: 6000 per day.
    Pre-existing waiting period: 48 months.
    Specific Ailment waiting: 24 months.
    Initial waiting: 30 days.
    Co-pay: 20%.
    Consumables are not covered.
    Exclusions: Cosmetic surgery, Infertility, War.
    """
    r, provenance = parse_rules(sample)
    print(json.dumps(r.model_dump(), indent=2, default=str))
    print("PROVENANCE:", json.dumps(provenance, indent=2))
