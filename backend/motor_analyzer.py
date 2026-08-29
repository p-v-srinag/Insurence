"""
motor_analyzer.py — Deterministic Motor claim audit (depreciation + IDV math)
============================================================================

Pure Python. Uses the same AuditReport schemas for the dashboard. Applies the
IRDAI statutory depreciation scales per damaged component (from vision.py
classification) and computes the payable repair amount vs out-of-pocket.
"""

from __future__ import annotations

from decimal import Decimal
from typing import List

from schemas import (
    MotorClaimDetails,
    AuditReport,
    ClaimProbabilityScore,
    ProportionateDeductionResult,
    WaitingPeriodAnalysis,
    ExclusionMatch,
    SubLimitBreach,
    OptimalClaimStrategy,
    TruthTableRow,
    FailureAnalysisItem,
    OmbudsmanAppeal,
)
import rules_engine as re


def build_motor_audit(
    motor: MotorClaimDetails,
    policy_name: str,
    insurer: str,
    claim_amount: float,
    sum_insured: float,
    policy_age_months: int,
    damaged_components: List[dict],   # [{"component","class","repair_cost"}]
) -> AuditReport:
    vehicle_age_years = _vehicle_age(motor.vehicle_year)
    vehicle_type = (motor.vehicle_type or "Car").strip()

    total_repair = sum(float(c["repair_cost"]) for c in damaged_components)
    depreciation_total = Decimal("0")
    for c in damaged_components:
        cls = c["class"]
        cost = Decimal(str(c["repair_cost"]))
        if cls == "metal":
            depr = re.motor_metal_depreciation(vehicle_age_years)
        else:
            depr = re.MOTOR_DEPRECIATION.get(cls, Decimal("0.50"))
        c["depreciation_rate"] = float(depr)
        c["depreciation_amount"] = float(re.money_down(float(cost * depr)))
        c["approved_cost"] = float(re.money_down(float(cost * (Decimal("1") - depr))))
        depreciation_total += re.money_down(float(cost * depr))

    approve_total = re.money(float(
        sum(c["approved_cost"] for c in damaged_components)
    ))
    depreciation_d = re.money(float(depreciation_total))
    out_of_pocket = re.money(float(total_repair)) - approve_total

    # probability — motor claims usually settle minus depreciation & excess
    score = max(0.0, min(100.0, 100.0 - float(depreciation_d) / max(float(re.money(float(total_repair)) or 1), 1) * 100 - (5 if vehicle_age_years >= 5 else 0)))
    if claim_amount > sum_insured:
        score -= 5
    score = round(max(0.0, score), 1)
    status = "high_approval" if score >= 75 else ("subject_to_deductions" if score >= 50 else "high_rejection_risk")

    rows: List[TruthTableRow] = [
        TruthTableRow(
            trap_name="Statutory Depreciation on Replacement Parts",
            policy_reference="Motor Claim Depreciation Schedule",
            financial_impact=float(depreciation_d),
            severity="warning",
        )
    ]
    for c in damaged_components:
        if c["depreciation_amount"] > 0:
            rows.append(TruthTableRow(
                trap_name=f"{c['component']} ({c['class']}) — {c['depreciation_rate']*100:g}% depreciation",
                policy_reference="Component-wise Depreciation Scale",
                financial_impact=float(c["depreciation_amount"]),
                severity="warning" if c["class"] in ("glass",) else "warning",
            ))

    failures: List[FailureAnalysisItem] = []
    for c in damaged_components:
        if c["class"] == "metal" and c["depreciation_rate"] > 0:
            failures.append(FailureAnalysisItem(
                failure_reason=f"Metal component '{c['component']}' attracts {c['depreciation_rate']*100:g}% age-based depreciation.",
                clause_triggered="Component Depreciation Clause",
                irDAI_reference="IRDAI Motor Vehicle Depreciation Circular",
                probability_of_rejection=c["depreciation_rate"] * 100,
                preemptive_action="Claim for repairable vs replacement; obtain a spare-part valuation certificate to minimise depreciated deduction.",
            ))
    for c in damaged_components:
        if c["class"] in ("plastic", "fibre", "rubber"):
            failures.append(FailureAnalysisItem(
                failure_reason=f"{c['component']} ({c['class']}) depreciated at {c['depreciation_rate']*100:g}%.",
                clause_triggered="Component Depreciation Clause",
                irDAI_reference="IRDAI Motor Vehicle Depreciation Circular",
                probability_of_rejection=c["depreciation_rate"] * 100,
                preemptive_action="Insist on repairability; if replacement is unavoidable, request the insurer's part-cost sheet.",
            ))

    appeal = OmbudsmanAppeal(
        to_gro=f"Grievance Redressal Officer, {insurer}",
        to_ombudsman="Office of the Insurance Ombudsman (Motor)",
        subject="Appeal against Motor Claim Depreciation Deduction",
        body=(
            f"Dear Sir/Madam,\n\nI am appealing the depreciation applied to my motor claim under {policy_name} ({insurer}) for my {vehicle_type.lower() if vehicle_type else 'vehicle'}. "
            "I submit that the claimed parts are genuine and the depreciation scale applied requires statutory justification. "
            f"Total repair estimate ₹{float(re.money(float(total_repair))):,.2f}; approved ₹{float(approve_total):,.2f}; "
            f"deducted ₹{float(depreciation_d):,.2f}. I request reconsideration and full settlement in line with IRDAI guidelines on component depreciation.\n\n"
            "Thanking you,\nPolicy Holder"
        ),
        clause_citations=["Component Depreciation Clause"],
        irDAI_circulars=["IRDAI Motor Vehicle Depreciation Circular"],
        mathematical_calculations=(
            f"Repair cost: ₹{float(re.money(float(total_repair))):,.2f}\n"
            f"Depreciation: ₹{float(depreciation_d):,.2f}\n"
            f"Approved payable: ₹{float(approve_total):,.2f}\n"
        ),
        annexures=["Vehicle damage photos", "Repair estimate/quotation", "DV copy", "Policy document"],
    )

    return AuditReport(
        claim_probability=ClaimProbabilityScore(
            overall_score=score,
            status=status,
            waiting_period_score=100.0,
            exclusion_score=100.0,
            sublimit_score=100.0,
            disclosure_score=100.0,
            breakdown={
                "repair_cost": float(re.money(float(total_repair))),
                "depreciation": float(depreciation_d),
                "approved": float(approve_total),
                "vehicle_age_years": vehicle_age_years,
                "vehicle_type": vehicle_type,
            },
        ),
        proportionate_deduction=ProportionateDeductionResult(
            applies=False, allowed_room_rent=0, actual_room_rent=0,
            deduction_percentage=float(depreciation_d) / max(float(re.money(float(total_repair)) or 1), 1) * 100,
            associated_expenses_billed=float(re.money(float(total_repair))),
            eligible_associated_expenses=float(approve_total),
            deduction_amount=float(depreciation_d),
            formula_used="motor_statutory_depreciation",
        ),
        waiting_period_analysis=WaitingPeriodAnalysis(
            ped_compliant=True, specific_ailment_compliant=True, initial_waiting_compliant=True,
            moratorium_applies=policy_age_months >= re.MORATORIUM_MONTHS,
            ped_effective_cap_months=0, policy_tenure_months=policy_age_months,
            details=f"Motor policy tenure {policy_age_months} months; N/A for health waiting periods.",
        ),
        exclusion_matches=[],
        sublimit_breaches=[],
        optimal_strategy=OptimalClaimStrategy(
            recommended_room_category="Repairable over replacement",
            recommended_room_rent_per_day=0,
            expected_payout=float(approve_total),
            out_of_pocket=float(out_of_pocket),
            savings_vs_current=max(0.0, float(depreciation_d) - float(out_of_pocket - depreciation_d)),
            proportionate_deduction_avoided=True,
            strategy_notes=[
                f"Depreciation of ₹{float(depreciation_d):,.2f} applies. Negotiate repairability and obtain part-cost certificates to reduce this.",
                "If age ≥ 5 years, consider requesting salvage/IDV revaluation if relevance.",
                f"Vehicle class '{vehicle_type}': commercial/heavy vehicles may attract separate IDV & depreciation terms; verify the policy schedule.",
            ],
        ),
        truth_table=rows,
        failure_analysis=failures,
        ombudsman_appeal=appeal,
        total_eligible_amount=float(re.money(float(total_repair))),
        total_deductions=float(depreciation_d),
        final_payout=float(approve_total),
        out_of_pocket_total=float(out_of_pocket),
    )


def _vehicle_age(year: int) -> int:
    from datetime import date
    return max(0, date.today().year - year)
