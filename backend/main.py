"""
main.py — FastAPI backend for The Policy Truthteller
====================================================

Zero-hallucination three-stage pipeline:

  Stage 1 (Extraction): upload policy PDF → parse → hybrid-retrieval → LLM
                        extracts PolicyRulesSchema (validated Pydantic).
  Stage 2 (Deterministic): rules JSON + user inputs → rules_engine.py computes
                        every deduction, payout, probability, and appeal math.
  Stage 3 (Drafting): the computed truth is returned (appeal body is assembled
                        deterministically using the math + clause citations; no
                        independent arithmetic is perfomed by any LLM).

Endpoints:
  GET  /health
  POST /api/insurance/list            -> insurers + categories (static, safe)
  POST /api/extract                   -> upload policy PDF -> PolicyRulesSchema
  POST /api/audit                     -> whole intake (rules or pdf + inputs) -> AuditReport
  POST /api/audit/motor               -> motor damage -> AuditReport
  POST /api/appeal/export             -> return appeal text for download
"""

from __future__ import annotations

import io
import os
import sys
from typing import List, Optional

# Load backend/.env FIRST so API/embedding keys reach llm_client and the
# hybrid retriever before anything reads them at import/init time.
import env  # noqa: E402
env.load_dotenv()

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from schemas import (  # noqa: E402
    PolicyRulesSchema,
    UserProfile,
    ClaimParticulars,
    HospitalBillBreakdown,
    MotorClaimDetails,
    IntakeRequest,
    AuditReport,
    InsuranceCategory,
)
import rules_engine  # noqa: E402
from analyzer import build_health_audit  # noqa: E402
from motor_analyzer import build_motor_audit  # noqa: E402
from rag.parser import chunk_policy, extract_plain_text  # noqa: E402
from rag.extractor import parse_rules  # noqa: E402
from rag.hybrid_retriever import HybridRetriever  # noqa: E402

app = FastAPI(title="The Policy Truthteller API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Static reference data (kept server-side so the UI is single-source of truth)
# ---------------------------------------------------------------------------

INSURERS = [
    "HDFC ERGO", "Star Health", "Care Health (Religare)", "ICICI Lombard",
    "Niva Bupa (Max Bupa)", "Bajaj Allianz", "New India Assurance",
    "Oriental Insurance", "National Insurance", "United India", "Aditya Birla Health",
    "Tata AIG", "Future Generali", "SBI General", "Digit Insurance", "Acko General",
    "ManipalCigna", "Others",
]

CATEGORIES = [c.value for c in InsuranceCategory]

IRDAI_RULES = {
    "ped_cap_months": rules_engine.PED_CAP_MONTHS,
    "moratorium_months": rules_engine.MORATORIUM_MONTHS,
    "consumables_pct": str(rules_engine.STANDARD_CONSUMABLES_PCT),
}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "gemini_configured": bool(os.environ.get("GEMINI_API_KEY")),
        "huggingface_configured": bool(os.environ.get("HUGGINGFACE_API_KEY")),
        "irdai": IRDAI_RULES,
    }


class ReferenceData(BaseModel):
    insurers: List[str]
    categories: List[str]
    irdai: dict


@app.get("/api/insurance/list", response_model=ReferenceData)
def insurance_list():
    return ReferenceData(insurers=INSURERS, categories=CATEGORIES, irdai=IRDAI_RULES)


# ---------------------------------------------------------------------------
# Stage 1 — Extract PolicyRulesSchema from PDF
# ---------------------------------------------------------------------------


@app.post("/api/extract")
async def extract_policy(file: UploadFile = File(...)):
    pdf_bytes = await file.read()
    text = extract_plain_text(pdf_bytes)
    rules, provenance = parse_rules(text)
    return {
        "rules": rules,
        "provenance": provenance,
    }


class ContextResponse(BaseModel):
    retrieved_clauses: list
    rules: PolicyRulesSchema
    provenance: dict


@app.post("/api/extract/context", response_model=ContextResponse)
async def extract_with_context(file: UploadFile = File(...), query: str = Form("room rent cap, waiting period, exclusions")):
    pdf_bytes = await file.read()
    chunks = chunk_policy(pdf_bytes)
    text = extract_plain_text(pdf_bytes)
    rules, provenance = parse_rules(text)
    retriever = HybridRetriever(chunks)
    hits = retriever.search(query)
    retrieved = [
        {
            "page": h.chunk.page_number,
            "section": h.chunk.section,
            "text": h.text,
            "score": h.score,
            "source": h.source,
        }
        for h in hits
    ]
    return ContextResponse(retrieved_clauses=retrieved, rules=rules, provenance=provenance)


# ---------------------------------------------------------------------------
# Stage 2 + 3 — Full audit
# ---------------------------------------------------------------------------


@app.post("/api/audit", response_model=AuditReport)
async def audit(
    full_name: str = Form(...),
    age: int = Form(...),
    pincode: str = Form(...),
    category: str = Form(...),
    insurer_name: str = Form(...),
    sum_insured: float = Form(...),
    annual_premium_paid: float = Form(0),
    policy_age_months: int = Form(...),
    claim_amount_requested: float = Form(...),
    diagnosis: Optional[str] = Form(None),
    # optional: a pre-extracted rules JSON, else a policy pdf
    policy_pdf: Optional[UploadFile] = File(None),
    rules_json: Optional[str] = Form(None),
    # hospital bill fields
    room_rent_per_day: float = Form(0),
    icu_rent_per_day: float = Form(0),
    days_admitted: int = Form(1),
    surgeon_fees: float = Form(0),
    ot_charges: float = Form(0),
    nursing_charges: float = Form(0),
    anesthesia_charges: float = Form(0),
    pharmacy_charges: float = Form(0),
    implant_charges: float = Form(0),
    consumables_charges: float = Form(0),
    diagnostic_charges: float = Form(0),
    other_charges: float = Form(0),
    admission_type: str = Form("planned"),
):
    # 1) Obtain policy rules (from provided JSON or PDF)
    rules: PolicyRulesSchema
    provenance: Optional[dict] = None
    retrieval: list = []
    if policy_pdf is not None:
        pdf_bytes = await policy_pdf.read()
        text = extract_plain_text(pdf_bytes)
        rules, provenance = parse_rules(text)
        # dense+BM25 clause retrieval for "where each rule came from"
        try:
            chunks = chunk_policy(pdf_bytes)
            retriever = HybridRetriever(chunks)
            hits = retriever.search("room rent cap, waiting period, exclusions, sub limit, co-pay", k=5)
            retrieval = [
                {"section": h.chunk.section, "page": h.chunk.page_number, "text": h.text[:220], "source": h.source}
                for h in hits
            ]
        except Exception:  # noqa: BLE001 — retrieval is best-effort
            retrieval = []
    elif rules_json:
        import json as _json
        rules = PolicyRulesSchema(**_strict_room_type(_json.loads(rules_json)))
        provenance = {"path": "manual_json", "provider": None, "model": None,
                      "confidence": "user-provided", "msg": "Rules were supplied directly as JSON."}
    else:
        raise ValueError("Provide either policy_pdf or rules_json.")

    user = UserProfile(full_name=full_name, age=age, pincode=pincode)
    particulars = ClaimParticulars(
        category=InsuranceCategory(category),
        insurer_name=insurer_name,
        sum_insured=sum_insured,
        annual_premium_paid=annual_premium_paid,
        policy_age_months=policy_age_months,
        claim_amount_requested=claim_amount_requested,
    )
    bill = HospitalBillBreakdown(
        room_rent_charged_per_day=room_rent_per_day,
        icu_rent_charged_per_day=icu_rent_per_day,
        number_of_days_admitted=max(1, days_admitted),
        surgeon_fees=surgeon_fees,
        ot_charges=ot_charges,
        nursing_charges=nursing_charges,
        anesthesia_charges=anesthesia_charges,
        pharmacy_charges=pharmacy_charges,
        implant_charges=implant_charges,
        consumables_charges=consumables_charges,
        diagnostic_charges=diagnostic_charges,
        other_charges=other_charges,
        admission_type=admission_type,
        diagnosis=diagnosis or "General medical condition",
    )
    return build_health_audit(rules, user, particulars, bill, provenance=provenance, retrieved_clauses=retrieval)


def _strict_room_type(data: dict) -> dict:
    rt = data.get("room_rent_type")
    if isinstance(rt, str):
        mapping = {
            "no_capping": "no_capping",
            "absolute_limit": "absolute_limit",
            "percentage_sum_insured": "percentage_sum_insured",
        }
        data["room_rent_type"] = mapping.get(rt, "no_capping")
    return data


class MotorAuditRequest(BaseModel):
    vehicle_type: str = "Car"
    vehicle_make: str
    vehicle_model: str
    vehicle_year: int
    registration_number: str
    insurer_name: str
    sum_insured: float
    policy_age_months: int
    claim_amount_requested: float
    policy_name: str = "Motor Own-Damage Policy"
    damaged_components: List[dict] = []  # [{"component","class","repair_cost"}]


@app.post("/api/audit/motor", response_model=AuditReport)
async def audit_motor(req: MotorAuditRequest):
    motor = MotorClaimDetails(
        vehicle_type=req.vehicle_type,
        vehicle_make=req.vehicle_make,
        vehicle_model=req.vehicle_model,
        vehicle_year=req.vehicle_year,
        registration_number=req.registration_number,
        estimated_repair_cost=sum(float(c["repair_cost"]) for c in req.damaged_components),
        damaged_components=[c["component"] for c in req.damaged_components],
    )
    return build_motor_audit(
        motor=motor,
        policy_name=req.policy_name,
        insurer=req.insurer_name,
        claim_amount=req.claim_amount_requested,
        sum_insured=req.sum_insured,
        policy_age_months=req.policy_age_months,
        damaged_components=req.damaged_components,
    )


@app.post("/api/appeal/export")
async def export_appeal(report: AuditReport):
    a = report.ombudsman_appeal
    text = (
        f"TO: {a.to_gro}\n"
        f"CC: {a.to_ombudsman}\n"
        f"SUBJECT: {a.subject}\n\n"
        f"{a.body}\n\n"
        f"--- ANNEXURES ---\n" + "\n".join(f"- {x}" for x in a.annexures)
    )
    return {"file_name": "ombudsman_appeal.txt", "content": text}
