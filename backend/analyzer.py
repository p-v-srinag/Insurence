"""
analyzer.py — Orchestrates the deterministic rules engine into a full AuditReport
=================================================================================

This is the glue between the Pydantic schemas and the pure-math functions in
rules_engine.py. It takes validated inputs (policy rules + user + bill) and
produces the deterministic AuditReport used by the dashboard and the appeal
drafter. It also produces the claim probability score, optimal strategy, truth
table, and failure analysis — all computed from hard numbers, never hallucinated.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Dict, List, Optional

from schemas import (
    PolicyRulesSchema,
    UserProfile,
    ClaimParticulars,
    HospitalBillBreakdown,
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


def _bill_total(bill: HospitalBillBreakdown) -> float:
    return (
        bill.room_rent_charged_per_day * bill.number_of_days_admitted
        + bill.icu_rent_charged_per_day * bill.number_of_days_admitted
        + bill.surgeon_fees + bill.ot_charges + bill.nursing_charges
        + bill.anesthesia_charges + bill.pharmacy_charges + bill.implant_charges
        + bill.consumables_charges + bill.diagnostic_charges + bill.other_charges
    )


def build_health_audit(
    rules: PolicyRulesSchema,
    user: UserProfile,
    particulars: ClaimParticulars,
    bill: HospitalBillBreakdown,
    provenance: Optional[dict] = None,
    retrieved_clauses: Optional[list] = None,
) -> AuditReport:
    total_billed = re.money(_bill_total(bill))

    # --- 1. Proportionate deduction (room rent breach) ---
    prop_analysis, prop_deduction = re.compute_proportionate_deduction(rules, bill)

    # --- 2. Consumables split ---
    consumables_charge, consumables_deduction = re.compute_consumables(bill, rules.consumables_covered)

    # --- 3. Waiting period gating ---
    # A diagnosis is "specific-ailment" ONLY if the diagnosis text actually matches
    # a specific-ailment category AND the policy maintains a specific-ailment wait.
    # (We do NOT treat every diagnosis as specific-ailment just because a policy
    # happens to list a specific-ailment period — that would wrongly reject claims.)
    specific_keywords = ("neoplasm", "tumor", "cancer", "malignant", "diabetes",
                         "hypertension", "kidney", "cardiac", "coronary", "cerebro",
                         "arthritis", "peptic ulcer", "gall stone", "kidney stone",
                         "prostate", "cataract", "bph", "hernia", "hydrocele",
                         "tonsils", "sinusitis", "piles", "fistula")
    diag = (bill.diagnosis or "").lower()
    diagnosis_is_specific = any(k in diag for k in specific_keywords)
    is_specific_ailment = (
        diagnosis_is_specific
        and rules.specific_ailment_waiting_period_months > 0
    )
    wait = re.compute_waiting_period(rules, particulars, is_specific_ailment)
    wait_penalty = re.money(total_billed) if (not wait["ped_compliant"] or not wait["specific_ailment_compliant"]) else Decimal("0")

    # --- 4. Exclusions ---
    excl_matches, excl_blocked = re.compute_exclusions(rules, bill)

    # --- 5. Copay on the eligible base ---
    eligible_before_copay = max(total_billed - prop_deduction - consumables_deduction - excl_blocked - wait_penalty, Decimal("0"))
    copay = re.compute_copay(eligible_before_copay, rules.copay_percentage)

    payouts = max(eligible_before_copay - copay, Decimal("0"))
    payout_capped = min(payouts, re.money(particulars.sum_insured))
    total_deductions = prop_deduction + consumables_deduction + excl_blocked + wait_penalty + copay + (payouts - payout_capped)
    final_payout = payout_capped
    out_of_pocket = total_billed - final_payout

    # --- Probability score (deterministic, 0-100) ---
    score = _probability_score(rules, wait, excl_matches, prop_analysis, particulars, bill)
    status = _status_from_score(score)

    # --- Optimal strategy: recompute with a compliant room category ---
    strategy = _optimal_strategy(rules, bill, total_billed, prop_analysis, copay, consumables_deduction, excl_blocked, wait_penalty)

    # --- Truth table (traps) ---
    truth = _truth_table(rules, prop_analysis, consumables_deduction, wait, copay)

    # --- Failure analysis ---
    failures = _failure_analysis(rules, wait, excl_matches, prop_analysis, particulars)

    # --- Ombudsman appeal (deterministic content + math) ---
    appeal = _draft_appeal(rules, user, particulars, bill, final_payout, total_billed,
                           total_deductions, out_of_pocket, truth, failures)

    # Format the report
    sub_breaches: List[SubLimitBreach] = []

    return AuditReport(
        claim_probability=ClaimProbabilityScore(
            overall_score=score,
            status=status,
            waiting_period_score=_pct_compliant(wait["ped_compliant"], wait["specific_ailment_compliant"]),
            exclusion_score=100.0 if excl_blocked == 0 else max(0.0, 100.0 - float(excl_blocked) / float(total_billed or 1) * 100),
            sublimit_score=100.0,
            disclosure_score=100.0 if wait["moratorium_applies"] else 70.0,
            breakdown={
                "total_billed": float(total_billed),
                "proportionate_deduction": float(prop_deduction),
                "consumables_deduction": float(consumables_deduction),
                "exclusion_blocked": float(excl_blocked),
                "copay": float(copay),
                "waiting_period_blocked": float(wait_penalty),
                "final_payout": float(final_payout),
                "rules_provenance": (provenance or {}),
                "retrieved_clauses": (retrieved_clauses or []),
            },
        ),
        proportionate_deduction=ProportionateDeductionResult(
            applies=bool(prop_analysis["applies"]),
            allowed_room_rent=prop_analysis["allowed_limit_per_day"],
            actual_room_rent=prop_analysis["actual_rent_per_day"],
            deduction_percentage=(1 - float(prop_analysis.get("ratio_eligible", 1))) * 100 if prop_analysis["applies"] else 0,
            associated_expenses_billed=prop_analysis["associated_expenses_billed"],
            eligible_associated_expenses=prop_analysis["eligible_associated_expenses"],
            deduction_amount=prop_analysis["deduction_amount"],
            formula_used=prop_analysis["formula_used"],
        ),
        waiting_period_analysis=WaitingPeriodAnalysis(
            ped_compliant=bool(wait["ped_compliant"]),
            specific_ailment_compliant=bool(wait["specific_ailment_compliant"]),
            initial_waiting_compliant=True,
            moratorium_applies=bool(wait["moratorium_applies"]),
            ped_effective_cap_months=int(wait["ped_effective_cap_months"]),
            policy_tenure_months=int(wait["policy_tenure_months"]),
            details=wait["details"],
        ),
        exclusion_matches=[ExclusionMatch(**e) for e in excl_matches],
        sublimit_breaches=sub_breaches,
        optimal_strategy=strategy,
        truth_table=truth,
        failure_analysis=failures,
        ombudsman_appeal=appeal,
        total_eligible_amount=float(total_billed),
        total_deductions=float(total_deductions),
        final_payout=float(final_payout),
        out_of_pocket_total=float(out_of_pocket),
    )


def _pct_compliant(*flags) -> float:
    if not flags:
        return 100.0
    return round(100.0 * sum(1 for f in flags if f) / len(flags), 1)


def _status_from_score(score: float) -> str:
    if score >= 75:
        return "high_approval"
    if score >= 50:
        return "subject_to_deductions"
    return "high_rejection_risk"


def _probability_score(rules, wait, excl_matches, prop, particulars, bill) -> float:
    score = 100.0
    # waiting
    if not wait["ped_compliant"]:
        score -= 35
    if not wait["specific_ailment_compliant"]:
        score -= 20
    # exclusions
    if any(e["severity"] == "critical" for e in excl_matches):
        score -= 45
    elif excl_matches:
        score -= 15
    # proportionate / room rent breach
    if prop["applies"]:
        score -= (1 - float(prop.get("ratio_eligible", 1))) * 30
    # sum insured cap
    total = float(_bill_total(bill))
    if total > particulars.sum_insured:
        score -= 5
    # copay heavy
    if rules.copay_percentage > 20:
        score -= 5
    return round(max(0.0, min(100.0, score)), 1)


def _optimal_strategy(rules, bill, total_billed, prop, copay, consumables, excl_blocked, wait_penalty) -> OptimalClaimStrategy:
    # Without the breach, associated expenses would be paid fully.
    current_payout = float(total_billed) - float(prop["deduction_amount"]) - float(consumables) - float(copay) - float(excl_blocked) - float(wait_penalty)
    current_out_of_pocket = float(total_billed) - current_payout

    baseline_out_of_pocket = float(consumables) + float(copay) + float(excl_blocked) + float(wait_penalty)

    # recommended compliant category = nearest allowed category to billed actual
    allowed = prop["allowed_limit_per_day"]
    recommended = "Standard" if (bill.room_rent_charged_per_day or bill.icu_rent_charged_per_day) <= allowed else "Budget/Compliant Room"
    recommended_rr = float(allowed) if allowed is not None else float(bill.room_rent_charged_per_day or 0)

    savings = float(prop["deduction_amount"])

    notes = []
    if prop["applies"]:
        notes.append(
            f"Your billed {'ICU' if prop['room_type']=='icu' else 'room'} rent (₹{float(prop['actual_rent_per_day']):,.2f}/day) exceeds the policy cap (₹{float(prop['allowed_limit_per_day']):,.2f}/day). "
            f"Choosing a {recommended} room at ≤ ₹{recommended_rr:,.2f}/day removes the proportional deduction and saves ~₹{savings:,.2f}."
        )
    if consumables > 0:
        notes.append(f"Consumables not covered — ~₹{float(consumables):,.2f} is non-payable. Add a consumables rider or pre-negotiate itemised bill split.")
    if copay > 0:
        notes.append(f"A {rules.copay_percentage:g}% co-pay applies, adding ₹{float(copay):,.2f} to your out-of-pocket.")
    if not notes:
        notes.append("No major traps detected on the billed structure. Maintain an itemised bill and receipts.")

    return OptimalClaimStrategy(
        recommended_room_category=recommended,
        recommended_room_rent_per_day=recommended_rr,
        expected_payout=round(max(0, current_payout), 2),
        out_of_pocket=round(max(0, baseline_out_of_pocket), 2),
        savings_vs_current=round(max(0, savings), 2),
        proportionate_deduction_avoided=bool(prop["applies"]),
        strategy_notes=notes,
    )


def _truth_table(rules, prop, consumables, wait, copay) -> List[TruthTableRow]:
    rows = []
    if prop["applies"]:
        rows.append(TruthTableRow(
            trap_name="Room/ICU Rent Capping + Proportionate Deduction",
            policy_reference=f"Room Rent Clause ({prop['room_type']})",
            financial_impact=float(prop["deduction_amount"]),
            severity="critical",
        ))
    elif prop["allowed_limit_per_day"] is not None:
        rows.append(TruthTableRow(
            trap_name="Room/ICU Rent Sub-Limit (capped)",
            policy_reference="Room Rent Schedule",
            financial_impact=0.0,
            severity="warning",
        ))
    if consumables > 0:
        rows.append(TruthTableRow(
            trap_name="Standard Non-Payable Consumables (no rider)",
            policy_reference="Consumables Exclusion / Pharmacy Schedule",
            financial_impact=float(consumables),
            severity="warning",
        ))
    if rules.copay_percentage > 0:
        rows.append(TruthTableRow(
            trap_name=f"Co-pay of {rules.copay_percentage:g}%",
            policy_reference="Co-payment Clause",
            financial_impact=0.0,
            severity="warning",
        ))
    if rules.ped_waiting_period_months > 0:
        rows.append(TruthTableRow(
            trap_name=f"Pre-existing Disease Waiting ({min(rules.ped_waiting_period_months, re.PED_CAP_MONTHS)} months, IRDAI-capped)",
            policy_reference="PED Waiting Period Clause",
            financial_impact=0.0,
            severity="warning" if wait["ped_compliant"] else "critical",
        ))
    return rows


def _failure_analysis(rules, wait, excl_matches, prop, particulars) -> List[FailureAnalysisItem]:
    failures = []
    if not wait["ped_compliant"]:
        failures.append(FailureAnalysisItem(
            failure_reason="Claim likely rejected under the Pre-existing Disease waiting period.",
            clause_triggered="PED Waiting Period Clause",
            irDAI_reference="IRDAI 36-month PED cap (Health Insurance Regulations 2024)",
            probability_of_rejection=85,
            preemptive_action=f"Wait until {wait['ped_effective_cap_months']} months of continuous coverage, or disclose the condition and obtain the insurer's written waiting-waiver confirmation before admission.",
        ))
    if not wait["specific_ailment_compliant"]:
        failures.append(FailureAnalysisItem(
            failure_reason="Specific ailment waiting period not yet completed.",
            clause_triggered="Specific Ailment Waiting Period Clause",
            irDAI_reference="IRDAI Health Insurance Regulations 2024",
            probability_of_rejection=80,
            preemptive_action="Verify the specific ailment waiting period and delay elective admission until it lapses; obtain pre-authorisation for emergency cases.",
        ))
    for e in excl_matches:
        if e["severity"] == "critical":
            failures.append(FailureAnalysisItem(
                failure_reason=f"Diagnosis matches the policy's {e['exclusion_name']}.",
                clause_triggered=e["clause_reference"],
                irDAI_reference=None,
                probability_of_rejection=95,
                preemptive_action="This is a hard exclusion under your policy. Do not submit a claim on excluded grounds; seek a second clinical opinion to re-verify the dominant diagnosis coding.",
            ))
    if prop["applies"]:
        failures.append(FailureAnalysisItem(
            failure_reason="Proportionate deduction applied for room-rent cap breach — partial payout, not full rejection.",
            clause_triggered=f"Room Rent / Proportionate Deduction Clause ({prop['room_type']})",
            irDAI_reference=None,
            probability_of_rejection=20,
            preemptive_action="Choose a compliant room category on admission to avoid the proportional scaling of surgeon/OT/nursing/anesthesia fees.",
        ))
    if not failures:
        failures.append(FailureAnalysisItem(
            failure_reason="No critical rejection triggers detected on the current inputs.",
            clause_triggered="—",
            irDAI_reference=None,
            probability_of_rejection=10,
            preemptive_action="Proceed with a fully itemised, pre-authorised claim; keep all receipts and the treatment summary.",
        ))
    return failures


def _draft_appeal(rules, user, particulars, bill, final_payout, total_billed,
                  total_deductions, out_of_pocket, truth, failures) -> OmbudsmanAppeal:
    # Determine if there is a legitimate dispute (deduction or rejection trigger)
    disputed = total_deductions > 0 or any(t.severity == "critical" for t in truth)

    subject = (
        "Appeal against Claim Repudiation / Short-settlement"
        if disputed
        else "Request for Reconsideration of Claim Settlement"
    )

    math_section = (
        f"Total billed amount: ₹{float(total_billed):,.2f}\n"
        f"Total deduction: ₹{float(total_deductions):,.2f}\n"
        f"Amount payable by insurer: ₹{float(final_payout):,.2f}\n"
        f"Out-of-pocket borne: ₹{float(out_of_pocket):,.2f}\n"
    )

    grounds = []
    for f in failures:
        if f.clause_triggered != "—":
            grounds.append(f"- {f.failure_reason} ({f.clause_triggered})")
    truth_list = "\n".join(f"- {t.trap_name}: ₹{t.financial_impact:,.2f}" for t in truth if t.financial_impact > 0)
    grounds_txt = "\n".join(grounds) or "- No material dispute on current inputs."

    body = (
        f"Dear Sir/Madam,\n\n"
        f"I, {user.full_name} (Age {user.age}, Policy holder), had a claim event under my "
        f"health insurance policy ({rules.policy_name}, {particulars.insurer_name}). "
        f"The policy has been in continuous force for {particulars.policy_age_months} months.\n\n"
        f"Claim Details:\n"
        f"- Policy Sum Insured: ₹{particulars.sum_insured:,.2f}\n"
        f"- Claimed Amount: ₹{particulars.claim_amount_requested:,.2f}\n"
        f"- Reason for admission: {bill.diagnosis}\n\n"
        f"Grounds of appeal:\n{grounds_txt}\n\n"
        f"Contractual / statutory points in favour of the insured:\n"
    )
    legal_points = []
    if particulars.policy_age_months >= re.MORATORIUM_MONTHS:
        legal_points.append(
            f"The policy has completed {re.MORATORIUM_MONTHS} months of continuous coverage. Under the IRDAI 5-year moratorium, "
            f"the claim cannot be repudiated on grounds of non-disclosure except in cases of established fraud."
        )
    if rules.ped_waiting_period_months > re.PED_CAP_MONTHS:
        legal_points.append(
            f"The policy states a PED waiting period of {rules.ped_waiting_period_months} months, but IRDAI caps it at "
            f"{re.PED_CAP_MONTHS} months. Any rejection relying on the excess is ultra vires."
        )
    if all(t.trap_name != "Pre-existing Disease Waiting" for t in truth):
        legal_points.append(
            f"The pre-existing disease waiting period is satisfied (continuous coverage of {particulars.policy_age_months} months)."
        )
    body += "\n".join(f"- {p}" for p in legal_points)
    body += f"\n\nMathematical computation relied upon:\n{math_section}\n"
    body += (
        f"I request you to reconsider and settle the claim in accordance with the policy and IRDAI regulations. "
        f"Kindly treat this as a grievance under the IRDAI Integrated Grievance Management System (IGMS). If not "
        f"resolved favourably within the statutory period, I reserve the right to escalate to the Insurance Ombudsman.\n\n"
        f"Thanking you,\n{user.full_name}\nPolicy No.: {rules.policy_name}"
    )

    return OmbudsmanAppeal(
        to_gro="Grievance Redressal Officer, " + particulars.insurer_name,
        to_ombudsman="Office of the Insurance Ombudsman (Competent Region)",
        subject=subject,
        body=body,
        clause_citations=[t.policy_reference for t in truth],
        irDAI_circulars=["IRDAI 5-year moratorium", "IRDAI 36-month PED cap"],
        mathematical_calculations=math_section,
        annexures=["Policy document", "Hospital bills & discharge summary", "Claim denial letter (if any)", "ID proof"],
    )
