"""
rules_engine.py — Deterministic IRDAI Health & Motor Claim Math Engine
=====================================================================

THE ANTI-HALLUCINATION CORE. This module is 100% hardcoded Python. It never calls
an LLM. It receives the *already-extracted, validated* policy rules (from the
extraction stage) plus the user's claim/bill inputs, and computes every number
that appears anywhere in the output dashboard and appeal letter.

The numbers produced here are the single source of ground truth. The drafting
LLM is handed these figures verbatim and is explicitly forbidden from recalculating.

Statutory sources encoded (IRDAI):
  - PED waiting period maximum 36 months (health insurance regulations 2024).
  - 5-year (60 month) moratorium: after continuous coverage of 60 months a claim
    cannot be repudiated on grounds of non-disclosure except in cases of fraud.
  - Proportionate deduction formula on room-rent breach:
        Eligible Associated Expenses = Billed Associated Expenses * (Allowed / Actual)
    where associated expenses = surgeon fees + OT + nursing + anesthesia
    (pharmacy & implants are EXCLUDED from the proportionate scaling).
  - Standard Non-Payable (consumables) list apportionment ~10-12% of hospital bill
    when a consumable rider is absent.
  - Motor: statutory depreciation scales by component class, metal age-based scale.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP, ROUND_DOWN
from typing import Dict, List, Optional, Tuple

from schemas import (
    PolicyRulesSchema,
    ClaimParticulars,
    HospitalBillBreakdown,
    RoomRentType,
)

# ---------------------------------------------------------------------------
# Monetary precision helpers (avoid FP drift on currency totals)
# ---------------------------------------------------------------------------


def money(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def money_down(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_DOWN)


# ---------------------------------------------------------------------------
# Statutory constants (IRDAI 2024)
# ---------------------------------------------------------------------------

PED_CAP_MONTHS = 36
MORATORIUM_MONTHS = 60
MORATORIUM_YEARS = 5
STANDARD_CONSUMABLES_PCT = Decimal("0.12")

# Motor statutory depreciation scales (component class -> % of value deducted)
MOTOR_DEPRECIATION: Dict[str, Optional[Decimal]] = {
    "plastic": Decimal("0.50"),
    "rubber": Decimal("0.50"),
    "glass": Decimal("0.00"),
    "fibre": Decimal("0.30"),
    "metal": None,  # age-based, resolved dynamically
}


def motor_metal_depreciation(vehicle_age_years: int) -> Decimal:
    scale = {
        0: Decimal("0.00"),
        1: Decimal("0.10"),
        2: Decimal("0.15"),
        3: Decimal("0.20"),
        4: Decimal("0.25"),
        5: Decimal("0.30"),
        6: Decimal("0.35"),
        7: Decimal("0.40"),
        8: Decimal("0.45"),
    }
    return scale.get(vehicle_age_years, Decimal("0.50"))


# ---------------------------------------------------------------------------
# Accessors
# ---------------------------------------------------------------------------


def allowed_room_rent_per_day(rules: PolicyRulesSchema) -> float:
    if rules.room_rent_type == RoomRentType.PERCENTAGE_SUM_INSURED:
        pct = rules.room_rent_limit_per_day / 100.0
        return rules.sum_insured * pct
    if rules.room_rent_type == RoomRentType.ABSOLUTE_LIMIT:
        return rules.room_rent_limit_per_day
    return float("inf")  # no_capping


def allowed_icu_rent_per_day(rules: PolicyRulesSchema) -> float:
    if rules.icu_rent_limit_per_day is not None:
        return rules.icu_rent_limit_per_day
    rr = allowed_room_rent_per_day(rules)
    return rr * 2 if rr != float("inf") else float("inf")


# ---------------------------------------------------------------------------
# 1. Proportionate Deduction (Room / ICU rent breach)
# ---------------------------------------------------------------------------


def compute_proportionate_deduction(
    rules: PolicyRulesSchema,
    bill: HospitalBillBreakdown,
) -> Tuple[Dict, Decimal]:
    is_icu_admission = bill.admission_type in ("emergency", "planned") and bill.icu_rent_charged_per_day > 0
    limit_per_day = allowed_icu_rent_per_day(rules) if is_icu_admission else allowed_room_rent_per_day(rules)
    rent_billed_per_day = bill.icu_rent_charged_per_day if is_icu_admission else bill.room_rent_charged_per_day

    associated = (
        bill.surgeon_fees + bill.ot_charges + bill.nursing_charges + bill.anesthesia_charges
    )
    associated_d = money(associated)

    base = {
        "applies": False,
        "room_type": "icu" if is_icu_admission else "room",
        "allowed_limit_per_day": money_down(limit_per_day) if limit_per_day != float("inf") else None,
        "actual_rent_per_day": money(rent_billed_per_day),
        "associated_expenses_billed": float(associated_d),
        "eligible_associated_expenses": float(associated_d),
        "deduction_amount": 0.0,
        "formula_used": "no_breach_or_no_clause",
    }

    if (
        limit_per_day == float("inf")
        or rent_billed_per_day <= 0
        or rent_billed_per_day <= limit_per_day
        or not rules.proportionate_deduction_clause
    ):
        return base, Decimal("0")

    ratio = money_down(limit_per_day) / money(rent_billed_per_day)
    eligible_associated = money_down(float(associated_d * ratio))
    deduction = money_down(float(associated_d * (Decimal("1") - ratio)))

    analysis = {
        "applies": True,
        "room_type": "icu" if is_icu_admission else "room",
        "allowed_limit_per_day": money_down(limit_per_day),
        "actual_rent_per_day": money(rent_billed_per_day),
        "associated_expenses_billed": float(associated_d),
        "eligible_associated_expenses": float(eligible_associated),
        "deduction_amount": float(deduction),
        "ratio_eligible": float(ratio),
        "formula_used": "proportionate_deduction",
        "formula": (
            f"Eligible Associated = {float(associated_d):,.2f} × "
            f"({float(money_down(limit_per_day)):,.2f} / {float(money(rent_billed_per_day)):,.2f})"
        ),
    }
    return analysis, deduction


# ---------------------------------------------------------------------------
# 2. Consumables split (Standard Non-Payable list)
# ---------------------------------------------------------------------------


def compute_consumables(bill: HospitalBillBreakdown, covered: bool) -> Tuple[Decimal, Decimal]:
    """Returns (estimated_consumables_charge, consumables_deduction)."""
    if covered:
        return money(bill.consumables_charges), Decimal("0")
    if bill.consumables_charges > 0:
        charge = money(bill.consumables_charges)
    else:
        base = Decimal(str(bill.pharmacy_charges + bill.other_charges))
        charge = money_down(float(base * STANDARD_CONSUMABLES_PCT))
    return charge, charge


# ---------------------------------------------------------------------------
# 3. Waiting-period gating (IRDAI 36-month PED cap; 60-month moratorium)
# ---------------------------------------------------------------------------


def compute_waiting_period(
    rules: PolicyRulesSchema,
    particulars: ClaimParticulars,
    diagnosis_specific_ailment: bool,
) -> Dict:
    tenure = particulars.policy_age_months
    ped_effective = min(rules.ped_waiting_period_months or 0, PED_CAP_MONTHS)
    ped_breach = diagnosis_specific_ailment and tenure < ped_effective
    specific = rules.specific_ailment_waiting_period_months or 0
    specific_breach = diagnosis_specific_ailment and tenure < specific
    moratorium_applies = tenure >= MORATORIUM_MONTHS

    return {
        "ped_effective_cap_months": ped_effective,
        "policy_tenure_months": tenure,
        "ped_compliant": not ped_breach,
        "specific_ailment_compliant": not specific_breach,
        "moratorium_applies": moratorium_applies,
        "moratorium_months_required": MORATORIUM_MONTHS,
        "moratorium_years": MORATORIUM_YEARS,
        "details": (
            f"Continuous policy tenure: {tenure} months. "
            f"Effective PED waiting period: {ped_effective} months (IRDAI caps at {PED_CAP_MONTHS}). "
            f"5-year moratorium {'applies (non-disclosure cannot repudiate)' if moratorium_applies else f'not yet reached (needs {MORATORIUM_MONTHS} months continuous coverage)'}."
        ),
    }


# ---------------------------------------------------------------------------
# 4. Exclusion matching (claim-side, keyword-driven, conservative)
# ---------------------------------------------------------------------------


def compute_exclusions(
    rules: PolicyRulesSchema,
    bill: HospitalBillBreakdown,
) -> Tuple[List[Dict], Decimal]:
    matches: List[Dict] = []
    blocked = Decimal("0")

    text = (bill.diagnosis or "").lower()
    policy_excl = {x.lower() for x in rules.mandatory_exclusions}

    known = {
        "cosmetic": ("critical", "Cosmetic Surgery Exclusion", 1.0),
        "fertility": ("critical", "Infertility/Fertility Exclusion", 1.0),
        "ivf": ("critical", "Infertility/Fertility Exclusion", 1.0),
        "hiv": ("critical", "HIV/AIDS Exclusion", 1.0),
        "aids": ("critical", "HIV/AIDS Exclusion", 1.0),
        "suicide": ("critical", "Deliberate Self-Harm Exclusion", 1.0),
        "drug abuse": ("critical", "Substance Abuse Exclusion", 1.0),
        "war": ("critical", "War/Nuclear Exclusion", 1.0),
        "pregnancy": ("warning", "Childbirth/Maternity Exclusion", 0.0),
        "maternity": ("warning", "Maternity Exclusion", 0.0),
    }

    total_billed = float(
        bill.room_rent_charged_per_day * bill.number_of_days_admitted
        + bill.icu_rent_charged_per_day * bill.number_of_days_admitted
        + bill.surgeon_fees + bill.ot_charges + bill.nursing_charges
        + bill.anesthesia_charges + bill.pharmacy_charges + bill.implant_charges
        + bill.consumables_charges + bill.diagnostic_charges + bill.other_charges
    )

    for kw, (severity, clause, impact) in known.items():
        # policy lists it OR it's a statutory blanket exclusion
        if kw in text and (kw in policy_excl or kw in ("suicide", "war")):
            amount = money(float(total_billed) * impact)
            matches.append(
                {
                    "exclusion_name": clause,
                    "clause_reference": "Exclusions Section (Schedule)",
                    "matches_claim": True,
                    "severity": severity,
                    "financial_impact": float(amount),
                }
            )
            if severity == "critical":
                blocked += amount

    return matches, blocked


# ---------------------------------------------------------------------------
# 5. Copay
# ---------------------------------------------------------------------------


def compute_copay(eligible: Decimal, copay_pct: float) -> Decimal:
    if copay_pct <= 0 or eligible <= 0:
        return Decimal("0")
    return money_down(float(eligible * (Decimal(str(copay_pct)) / Decimal("100"))))
