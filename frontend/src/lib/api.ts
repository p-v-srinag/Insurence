// Client-side API helpers for the Policy Truthteller backend.

import type { AuditReport } from "./types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export interface IntakeForm {
  full_name: string;
  age: number;
  pincode: string;
  category: string;
  insurer_name: string;
  sum_insured: number;
  annual_premium_paid: number;
  policy_age_months: number;
  claim_amount_requested: number;

  diagnosis: string;
  admission_type: string;

  room_rent_per_day: number;
  icu_rent_per_day: number;
  days_admitted: number;
  surgeon_fees: number;
  ot_charges: number;
  nursing_charges: number;
  anesthesia_charges: number;
  pharmacy_charges: number;
  implant_charges: number;
  consumables_charges: number;
  diagnostic_charges: number;
  other_charges: number;

  policy_file: File | null;
}

// Optional fields used only for Motor claims.
export interface MotorAuditExtra {
  vehicle_make?: string;
  vehicle_model?: string;
  vehicle_type?: string;
  vehicle_year?: number;
  registration_number?: string;
  component_hints?: string;
  repair_estimate?: number;
  vehicle_photo?: File | null;
}

export type FullIntake = IntakeForm & MotorAuditExtra;

export async function fetchReference(): Promise<{
  insurers: string[];
  categories: string[];
  irdai: { ped_cap_months: number; moratorium_months: number; consumables_pct: string };
}> {
  const res = await fetch(`${API_BASE}/api/insurance/list`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Reference fetch failed (${res.status})`);
  return res.json();
}

/**
 * Submits the full intake. Health/Life → /api/audit (multipart with PDF);
 * Motor → /api/audit/motor (JSON). Returns the deterministic AuditReport.
 */
export async function submitAudit(form: FullIntake): Promise<AuditReport> {
  if (form.category === "Motor") {
    return submitMotorAudit(form);
  }
  const fd = new FormData();
  fd.append("full_name", form.full_name);
  fd.append("age", String(form.age));
  fd.append("pincode", form.pincode);
  fd.append("category", form.category);
  fd.append("insurer_name", form.insurer_name);
  fd.append("sum_insured", String(form.sum_insured));
  fd.append("annual_premium_paid", String(form.annual_premium_paid));
  fd.append("policy_age_months", String(form.policy_age_months));
  fd.append("claim_amount_requested", String(form.claim_amount_requested));
  fd.append("diagnosis", form.diagnosis);
  fd.append("admission_type", form.admission_type);
  fd.append("room_rent_per_day", String(form.room_rent_per_day));
  fd.append("icu_rent_per_day", String(form.icu_rent_per_day));
  fd.append("days_admitted", String(form.days_admitted));
  fd.append("surgeon_fees", String(form.surgeon_fees));
  fd.append("ot_charges", String(form.ot_charges));
  fd.append("nursing_charges", String(form.nursing_charges));
  fd.append("anesthesia_charges", String(form.anesthesia_charges));
  fd.append("pharmacy_charges", String(form.pharmacy_charges));
  fd.append("implant_charges", String(form.implant_charges));
  fd.append("consumables_charges", String(form.consumables_charges));
  fd.append("diagnostic_charges", String(form.diagnostic_charges));
  fd.append("other_charges", String(form.other_charges));
  if (form.policy_file) fd.append("policy_pdf", form.policy_file);

  const res = await fetch(`${API_BASE}/api/audit`, { method: "POST", body: fd });
  const json = await res.json();
  if (!res.ok) {
    const detail =
      typeof json.detail === "string"
        ? json.detail
        : JSON.stringify(json.detail ?? json);
    throw new Error(`Audit failed: ${detail}`);
  }
  return json as AuditReport;
}

async function submitMotorAudit(form: FullIntake): Promise<AuditReport> {
  const hints = (form.component_hints || "").split(",").map((s) => s.trim()).filter(Boolean);
  const components = hints.map((c, i) => ({
    component: c,
    class: inferComponentClass(c),
    repair_cost: form.repair_estimate
      ? Math.round(
          (form.repair_estimate ?? 0) / Math.max(hints.length, 1)
        )
      : 0,
  }));
  const body = {
    vehicle_make: form.vehicle_make || "Vehicle",
    vehicle_model: form.vehicle_model || "",
    vehicle_type: form.vehicle_type || "Car",
    vehicle_year: form.vehicle_year || new Date().getFullYear(),
    registration_number: form.registration_number || "KA01AB0000",
    insurer_name: form.insurer_name,
    sum_insured: form.sum_insured,
    policy_age_months: form.policy_age_months,
    claim_amount_requested: form.claim_amount_requested,
    policy_name: `${form.vehicle_type || "Vehicle"} Motor Policy`,
    damaged_components: components,
  };
  const res = await fetch(`${API_BASE}/api/audit/motor`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  if (!res.ok) {
    const detail =
      typeof json.detail === "string"
        ? json.detail
        : JSON.stringify(json.detail ?? json);
    throw new Error(`Motor audit failed: ${detail}`);
  }
  return json as AuditReport;
}

// Deterministic keyword → statutory component class (mirrors backend vision.py)
function inferComponentClass(component: string): string {
  const c = component.toLowerCase();
  const map: Array<[string, string]> = [
    ["bumper", "plastic"],
    ["plastic", "plastic"],
    ["polymer", "plastic"],
    ["rubber", "rubber"],
    ["tyre", "rubber"],
    ["tyre", "rubber"],
    ["windshield", "glass"],
    ["glass", "glass"],
    ["headlight", "glass"],
    ["taillight", "glass"],
    ["fibre", "fibre"],
    ["frp", "fibre"],
    ["metal", "metal"],
    ["door", "metal"],
    ["fender", "metal"],
    ["bonnet", "metal"],
    ["hood", "metal"],
    ["radiator", "metal"],
  ];
  for (const [kw, cls] of map) {
    if (c.includes(kw)) return cls;
  }
  return "metal";
}

export const formatINR = (n: number | null | undefined): string => {
  if (n == null || Number.isNaN(n)) return "₹0";
  return "₹" + n.toLocaleString("en-IN", { maximumFractionDigits: 0 });
};
