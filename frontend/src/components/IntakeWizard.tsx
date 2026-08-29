"use client";

import { useEffect, useId, useMemo, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  User,
  FileBadge,
  UploadCloud,
  ShieldCheck,
  ArrowLeft,
  ArrowRight,
  Loader2,
  AlertCircle,
  CheckCircle2,
  X,
} from "lucide-react";
import type { IntakeForm } from "../lib/api";
import { fetchReference } from "../lib/api";

// ---------------------------------------------------------------------------
// Validation helpers (strict client-side regex)
// ---------------------------------------------------------------------------

const PINCODE_RE = /^[1-9][0-9]{5}$/;
const NAME_RE = /^[A-Za-z][A-Za-z .'-]{1,98}$/;
const REG_NO_RE = /^[A-Z]{2}[0-9]{2}[A-Z]{1,2}[0-9]{4}$/;

interface VState {
  valid: boolean;
  errors: Record<string, string>;
}

const validate = (data: StepData): VState => {
  const errors: Record<string, string> = {};
  if (!NAME_RE.test(data.full_name.trim()))
    errors.full_name = "Enter a valid full name (letters only, min 2 chars).";
  if (!(data.age >= 18 && data.age <= 100))
    errors.age = "Age must be an integer between 18 and 100.";
  if (!data.pincode || !PINCODE_RE.test(data.pincode))
    errors.pincode = "Pincode must be a valid 6-digit Indian pincode (e.g. 560001).";
  return {
    valid: Object.keys(errors).length === 0,
    errors,
  };
};

// ---------------------------------------------------------------------------
// Data model for the wizard (a superset of what gets POSTed)
// ---------------------------------------------------------------------------

interface StepData extends IntakeForm {
  vehicle_make?: string;
  vehicle_model?: string;
  vehicle_type?: string;
  vehicle_year?: number;
  registration_number?: string;
  component_hints?: string;
  repair_estimate?: number;
  vehicle_photo?: File;
  bills: {
    [k: string]: number;
  };
}

const EMPTY: StepData = {
  full_name: "",
  age: 0,
  pincode: "",
  category: "Health",
  insurer_name: "",
  sum_insured: 0,
  annual_premium_paid: 0,
  policy_age_months: 0,
  claim_amount_requested: 0,
  diagnosis: "",
  admission_type: "planned",
  room_rent_per_day: 0,
  icu_rent_per_day: 0,
  days_admitted: 1,
  surgeon_fees: 0,
  ot_charges: 0,
  nursing_charges: 0,
  anesthesia_charges: 0,
  pharmacy_charges: 0,
  implant_charges: 0,
  consumables_charges: 0,
  diagnostic_charges: 0,
  other_charges: 0,
  policy_file: null,
  vehicle_make: "",
  vehicle_model: "",
  vehicle_year: new Date().getFullYear(),
  registration_number: "",
  component_hints: "",
  bills: {},
};

const STEPS = ["Profile", "Policy & Claim", "Documents"];

export default function IntakeWizard({
  onRun,
  loading,
  onCancel,
}: {
  onRun: (data: StepData) => void;
  loading: boolean;
  onCancel: () => void;
}) {
  const [step, setStep] = useState(0);
  const [data, setData] = useState<StepData>(EMPTY);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [reference, setReference] = useState<{
    insurers: string[];
    categories: string[];
  }>({ insurers: [], categories: [] });

  useEffect(() => {
    fetchReference()
      .then((r) =>
        setReference({ insurers: r.insurers, categories: r.categories })
      )
      .catch(() => {});
  }, []);

  const isInvalid = (name: string) => !!(touched[name] && errors[name]);
  const clearErr = (name: string) =>
    setErrors((er) => (er[name] ? { ...er, [name]: "" } : er));

  const set = (patch: Partial<StepData>) =>
    setData((d) => ({ ...d, ...patch }));
  const setBill = (k: string, v: number) =>
    setData((d) => ({
      ...d,
      [k]: Number.isFinite(v) ? v : 0,
    }));

  const step1Valid = useMemo(
    () => validate({ ...data } as StepData).valid,
    [data.full_name, data.age, data.pincode]
  );
  const step2Valid = useMemo(() => {
    const ok =
      data.insurer_name.trim() &&
      Number(data.sum_insured) > 0 &&
      Number(data.claim_amount_requested) > 0 &&
      Number(data.policy_age_months) >= 0;
    return !!ok;
  }, [data.insurer_name, data.sum_insured, data.claim_amount_requested, data.policy_age_months]);

  const step2Errors = () => {
    const e: Record<string, string> = {};
    if (!data.insurer_name.trim())
      e.insurer_name = "Please enter or select an insurer.";
    if (!(Number(data.sum_insured) > 0))
      e.sum_insured = "Sum insured must be greater than 0.";
    if (!(Number(data.claim_amount_requested) > 0))
      e.claim_amount_requested = "Claim amount must be greater than 0.";
    if (!(Number(data.policy_age_months) >= 0))
      e.policy_age_months = "Policy age must be 0 or more months.";
    return e;
  };

  const canNext = step === 0 ? step1Valid : step === 1 ? step2Valid : true;

  const next = () => {
    if (step === 0) {
      const v = validate({ ...data } as StepData);
      setErrors(v.errors);
      setTouched({ full_name: true, age: true, pincode: true });
      if (!v.valid) return;
    }
    if (step === 1) {
      const e = step2Errors();
      setErrors(e);
      setTouched({
        insurer_name: true,
        sum_insured: true,
        claim_amount_requested: true,
        policy_age_months: true,
      });
      if (Object.keys(e).length) return;
    }
    setErrors({});
    setStep((s) => Math.min(s + 1, STEPS.length - 1));
  };
  const back = () => setStep((s) => Math.max(0, s - 1));

  const onFile = (f: File | null) => set({ policy_file: f });

  return (
    <div className="w-full max-w-3xl mx-auto">
      {/* Stepper */}
      <div className="mb-8 flex items-center justify-center gap-2">
        {STEPS.map((label, i) => (
          <div key={label} className="flex items-center gap-2">
            <div
              className={`flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
                i === step
                  ? "bg-royal-light text-white"
                  : i < step
                  ? "bg-forest/15 text-forest-deep"
                  : "bg-slate-100 text-slate-400"
              }`}
            >
              <span className="grid h-5 w-5 place-items-center rounded-full bg-white/25 text-[10px]">
                {i < step ? <CheckCircle2 size={12} /> : i + 1}
              </span>
              {label}
            </div>
            {i < STEPS.length - 1 && (
              <div className="h-px w-6 bg-slate-200" />
            )}
          </div>
        ))}
      </div>

      <AnimatePresence mode="wait">
        <motion.div
          key={step}
          initial={{ opacity: 0, x: 20 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: -20 }}
          transition={{ duration: 0.25 }}
          className="card"
        >
          {/* STEP 1 — Profile */}
          {step === 0 && (
            <div>
              <div className="mb-5 flex items-center gap-2 text-royal">
                <User size={18} />
                <h3 className="text-lg font-bold text-slate-800">
                  Your Profile
                </h3>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="sm:col-span-2">
                  <label className="label">Full Name *</label>
                  <input
                    className={`input ${isInvalid("full_name") ? "input-error" : ""}`}
                    value={data.full_name}
                    onChange={(e) => {
                      set({ full_name: e.target.value });
                      clearErr("full_name");
                    }}
                    placeholder="e.g. Rahul Sharma"
                  />
                  {errors.full_name && <FieldError msg={errors.full_name} />}
                </div>
                <div>
                  <label className="label">Age *</label>
                  <input
                    className={`input ${isInvalid("age") ? "input-error" : ""}`}
                    type="number"
                    value={data.age || ""}
                    onChange={(e) => {
                      set({ age: Number(e.target.value) });
                      clearErr("age");
                    }}
                    placeholder="35"
                  />
                  {errors.age && <FieldError msg={errors.age} />}
                </div>
                <div>
                  <label className="label">Pincode / Region *</label>
                  <input
                    className={`input ${isInvalid("pincode") ? "input-error" : ""}`}
                    value={data.pincode}
                    onChange={(e) => {
                      set({ pincode: e.target.value.replace(/[^0-9]/g, "") });
                      clearErr("pincode");
                    }}
                    placeholder="560001"
                    maxLength={6}
                  />
                  {errors.pincode && <FieldError msg={errors.pincode} />}
                </div>
              </div>
            </div>
          )}

          {/* STEP 2 — Policy & claim */}
          {step === 1 && (
            <div>
              <div className="mb-5 flex items-center gap-2 text-royal">
                <FileBadge size={18} />
                <h3 className="text-lg font-bold text-slate-800">
                  Policy & Claim Particulars
                </h3>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="label">Insurance Category *</label>
                  <select
                    className="input"
                    value={data.category}
                    onChange={(e) => set({ category: e.target.value })}
                  >
                    {(reference.categories.length
                      ? reference.categories
                      : ["Health", "Motor", "Life", "Commercial"]
                    ).map((c) => (
                      <option key={c}>{c}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="label">Insurer Name *</label>
                  <input
                    className={`input ${isInvalid("insurer_name") ? "input-error" : ""}`}
                    list="insurer-list"
                    value={data.insurer_name}
                    onChange={(e) => {
                      set({ insurer_name: e.target.value });
                      clearErr("insurer_name");
                    }}
                    placeholder="Type or select insurer…"
                  />
                  <datalist id="insurer-list">
                    {(reference.insurers.length
                      ? reference.insurers
                      : [
                          "HDFC ERGO",
                          "Star Health",
                          "Care Health",
                          "ICICI Lombard",
                          "Niva Bupa",
                          "Bajaj Allianz",
                          "New India Assurance",
                          "Oriental Insurance",
                          "Tata AIG",
                          "Digit Insurance",
                          "Acko General",
                          "SBI General",
                          "Others",
                        ]
                    ).map((i) => (
                      <option key={i} value={i} />
                    ))}
                  </datalist>
                  <p className="mt-1 text-[11px] text-slate-400">
                    Pick from the list or type your own insurer.
                  </p>
                  {errors.insurer_name && <FieldError msg={errors.insurer_name} />}
                </div>
                <div>
                  <label className="label">Sum Insured (₹) *</label>
                  <input
                    className={`input ${isInvalid("sum_insured") ? "input-error" : ""}`}
                    type="number"
                    value={data.sum_insured || ""}
                    onChange={(e) => {
                      set({ sum_insured: Number(e.target.value) });
                      clearErr("sum_insured");
                    }}
                    placeholder="500000"
                  />
                  {errors.sum_insured && <FieldError msg={errors.sum_insured} />}
                </div>
                <div>
                  <label className="label">Annual Premium Paid (₹)</label>
                  <input
                    className="input"
                    type="number"
                    value={data.annual_premium_paid || ""}
                    onChange={(e) =>
                      set({ annual_premium_paid: Number(e.target.value) })
                    }
                    placeholder="12000"
                  />
                </div>
                <div>
                  <label className="label">Policy Age / Continuous Coverage (months) *</label>
                  <input
                    className={`input ${isInvalid("policy_age_months") ? "input-error" : ""}`}
                    type="number"
                    value={data.policy_age_months || ""}
                    onChange={(e) => {
                      set({ policy_age_months: Number(e.target.value) });
                      clearErr("policy_age_months");
                    }}
                    placeholder="e.g. 24"
                  />
                  <p className="mt-1 text-[11px] text-slate-400">
                    IRDAI: 36-month PED cap, 60-month moratorium apps here.
                  </p>
                  {errors.policy_age_months && <FieldError msg={errors.policy_age_months} />}
                </div>
                <div>
                  <label className="label">Claim Amount Requested (₹) *</label>
                  <input
                    className={`input ${isInvalid("claim_amount_requested") ? "input-error" : ""}`}
                    type="number"
                    value={data.claim_amount_requested || ""}
                    onChange={(e) => {
                      set({ claim_amount_requested: Number(e.target.value) });
                      clearErr("claim_amount_requested");
                    }}
                    placeholder="250000"
                  />
                  {errors.claim_amount_requested && <FieldError msg={errors.claim_amount_requested} />}
                </div>
              </div>
            </div>
          )}

          {/* STEP 3 — Documents */}
          {step === 2 && (
            <div>
              <div className="mb-5 flex items-center gap-2 text-royal">
                <UploadCloud size={18} />
                <h3 className="text-lg font-bold text-slate-800">
                  Document Ingestion
                </h3>
              </div>

              {/* Hospital bill breakdown (always for health/life) */}
              {(data.category === "Health" || data.category === "Life") && (
                <div className="mb-5 rounded-xl border border-slate-100 bg-slate-soft p-4">
                  <h4 className="mb-3 text-sm font-semibold text-slate-700">
                    Hospital Bill Breakdown (₹)
                  </h4>
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                    <BillInput label="Room Rent / day" value={data.room_rent_per_day} onChange={(v) => setBill("room_rent_per_day", v)} />
                    <BillInput label="ICU Rent / day" value={data.icu_rent_per_day} onChange={(v) => setBill("icu_rent_per_day", v)} />
                    <BillInput label="Days Admitted" value={data.days_admitted} onChange={(v) => setBill("days_admitted", v)} />
                    <BillInput label="Surgeon Fees" value={data.surgeon_fees} onChange={(v) => setBill("surgeon_fees", v)} />
                    <BillInput label="OT Charges" value={data.ot_charges} onChange={(v) => setBill("ot_charges", v)} />
                    <BillInput label="Nursing" value={data.nursing_charges} onChange={(v) => setBill("nursing_charges", v)} />
                    <BillInput label="Anesthesia" value={data.anesthesia_charges} onChange={(v) => setBill("anesthesia_charges", v)} />
                    <BillInput label="Pharmacy" value={data.pharmacy_charges} onChange={(v) => setBill("pharmacy_charges", v)} />
                    <BillInput label="Diagnostics" value={data.diagnostic_charges} onChange={(v) => setBill("diagnostic_charges", v)} />
                    <BillInput label="Implants" value={data.implant_charges} onChange={(v) => setBill("implant_charges", v)} />
                    <BillInput label="Consumables" value={data.consumables_charges} onChange={(v) => setBill("consumables_charges", v)} />
                    <BillInput label="Others" value={data.other_charges} onChange={(v) => setBill("other_charges", v)} />
                  </div>
                  <div className="mt-3">
                    <label className="label">Diagnosis / Reason for Admission</label>
                    <input
                      className="input"
                      value={data.diagnosis}
                      onChange={(e) => set({ diagnosis: e.target.value })}
                      placeholder="e.g. Coronary artery disease"
                    />
                    <label className="label mt-3">Admission Type</label>
                    <select
                      className="input"
                      value={data.admission_type}
                      onChange={(e) => set({ admission_type: e.target.value })}
                    >
                      <option value="planned">Planned</option>
                      <option value="emergency">Emergency</option>
                      <option value="daycare">Daycare</option>
                    </select>
                  </div>
                </div>
              )}

              {/* Motor fields */}
              {data.category === "Motor" && (
                <div className="mb-5 rounded-xl border border-slate-100 bg-slate-soft p-5">
                  <h4 className="mb-3 text-sm font-semibold text-slate-700">
                    Vehicle & Damage Details
                  </h4>

                  {/* Vehicle type selector */}
                  <label className="label">Vehicle Type *</label>
                  <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {["2-Wheeler / Bike", "Car", "Truck / Lorry", "Bus / Heavy Commercial"].map(
                      (t) => (
                        <button
                          key={t}
                          type="button"
                          onClick={() => set({ vehicle_type: t })}
                          className={`rounded-xl border px-3 py-3 text-center text-xs font-semibold transition ${
                            data.vehicle_type === t
                              ? "border-royal-light bg-royal-light text-white shadow-sm"
                              : "border-slate-200 bg-white text-slate-600 hover:border-royal-light/40"
                          }`}
                        >
                          {t}
                        </button>
                      )
                    )}
                  </div>

                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <div>
                      <label className="label">Make</label>
                      <input className="input" placeholder="Maruti" value={data.vehicle_make} onChange={(e) => set({ vehicle_make: e.target.value })} />
                    </div>
                    <div>
                      <label className="label">Model</label>
                      <input className="input" placeholder="WagonR"
                        value={data.vehicle_model}
                        onChange={(e) => set({ vehicle_model: e.target.value })}
                      />
                    </div>
                    <div>
                      <label className="label">Year</label>
                      <input
                        className="input"
                        type="number"
                        value={data.vehicle_year || ""}
                        onChange={(e) => set({ vehicle_year: Number(e.target.value) })}
                      />
                    </div>
                    <div>
                      <label className="label">Reg No</label>
                      <input
                        className="input"
                        placeholder="KA01AB1234"
                        value={data.registration_number}
                        onChange={(e) => set({ registration_number: e.target.value.toUpperCase() })}
                      />
                    </div>
                  </div>
                  {data.registration_number &&
                    !REG_NO_RE.test(data.registration_number) && (
                      <p className="mt-2 flex items-center gap-1 text-xs text-crimson-alert">
                        <AlertCircle size={12} /> Invalid registration number format.
                      </p>
                    )}

                  <div className="mt-4">
                    <label className="label">Damaged Components (comma separated)</label>
                    <input
                      className="input"
                      placeholder="e.g. Front Bumper, Windshield, Door"
                      value={data.component_hints}
                      onChange={(e) => set({ component_hints: e.target.value })}
                    />
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {["Front Bumper", "Rear Bumper", "Windshield", "Door", "Bonnet", "Headlight", "Side Mirror"].map(
                        (comp) => (
                          <button
                            key={comp}
                            type="button"
                            onClick={() => {
                              const list = (data.component_hints || "")
                                .split(",")
                                .map((s) => s.trim())
                                .filter(Boolean);
                              if (list.includes(comp)) {
                                set({
                                  component_hints: list
                                    .filter((c) => c !== comp)
                                    .join(", "),
                                });
                              } else {
                                set({
                                  component_hints: [...list, comp].join(", "),
                                });
                              }
                            }}
                            className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                              (data.component_hints || "")
                                .split(",")
                                .map((s) => s.trim())
                                .includes(comp)
                                ? "border-forest bg-forest/10 text-forest-deep"
                                : "border-slate-200 bg-white text-slate-500 hover:border-forest"
                            }`}
                          >
                            {comp}
                          </button>
                        )
                      )}
                    </div>
                  </div>

                  <div className="mt-4">
                    <label className="label">Estimated Repair Cost (₹)</label>
                    <input
                      className="input"
                      type="number"
                      value={data.repair_estimate || ""}
                      onChange={(e) =>
                        set({ repair_estimate: Number(e.target.value) })
                      }
                      placeholder="e.g. 60000"
                    />
                  </div>

                  <div className="mt-4">
                    <Dropzone
                      label="Upload Vehicle Damage Photo"
                      onFile={(f) => set({ vehicle_photo: f as File })}
                      file={data.vehicle_photo as File | undefined}
                      accept="image/*"
                    />
                  </div>
                </div>
              )}

              {/* Policy PDF */}
              <div>
                <label className="label">Policy Document PDF *</label>
                <Dropzone
                  label="Upload your insurance policy PDF (required)"
                  onFile={onFile}
                  file={data.policy_file}
                  accept="application/pdf"
                />
                <p className="mt-2 text-[11px] text-slate-400">
                  The engine parses its clauses, sub-limits, waiting periods &amp;
                  exclusions — not a summary, the actual contract.
                </p>
              </div>
            </div>
          )}

          {loading && (
            <div className="mt-6 rounded-xl border border-royal/15 bg-royal/5 p-4 text-sm text-royal">
              <Loader2 size={16} className="mr-2 inline animate-spin" />
              Running the deterministic audit — parsing policy, computing clause
              math… this never guesses.
            </div>
          )}

          {/* Nav */}
          <div className="mt-6 border-t border-slate-100 pt-5">
            {step < STEPS.length - 1 ? (
              <>
                <button
                  className="btn-primary w-full bg-royal text-base !py-3"
                  onClick={next}
                >
                  Next: {STEPS[step + 1]} <ArrowRight size={18} />
                </button>
                {!canNext && (
                  <p className="mt-2 flex items-center justify-center gap-1 text-center text-xs text-crimson-alert">
                    <AlertCircle size={13} />
                    {step === 0
                      ? "Please fix the highlighted problems above to continue."
                      : "Complete the required fields (insurer, sum insured, claim amount)."}
                  </p>
                )}
              </>
            ) : (
              <>
                <button
                  className="btn-primary w-full bg-forest text-base !py-3 hover:bg-forest-deep"
                  onClick={() => onRun(data)}
                >
                  {loading ? (
                    <>
                      <Loader2 size={18} className="animate-spin" /> Running Deterministic Audit…
                    </>
                  ) : (
                    <>
                      <ShieldCheck size={18} /> Run Audit — Compute True Payout
                    </>
                  )}
                </button>
                {!data.policy_file && (
                  <p className="mt-2 flex items-center justify-center gap-1 text-center text-xs text-crimson-alert">
                    <AlertCircle size={13} /> Upload your policy PDF to run the audit.
                  </p>
                )}
              </>
            )}
            <button
              className="btn-ghost mt-3 w-full"
              onClick={step === 0 ? onCancel : back}
              disabled={loading}
            >
              <ArrowLeft size={16} /> {step === 0 ? "Cancel" : "Back"}
            </button>
          </div>
        </motion.div>
      </AnimatePresence>
    </div>
  );
}

function FieldError({ msg }: { msg: string }) {
  return (
    <p className="mt-1 flex items-center gap-1 text-xs text-crimson-alert">
      <AlertCircle size={12} /> {msg}
    </p>
  );
}

function BillInput({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
}) {
  return (
    <div>
      <label className="text-[10px] font-medium text-slate-400">{label}</label>
      <input
        className="input mt-0.5"
        type="number"
        value={value || ""}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </div>
  );
}

function Dropzone({
  label,
  onFile,
  file,
  accept,
}: {
  label: string;
  onFile: (f: File | null) => void;
  file?: File | null;
  accept?: string;
}) {
  const [drag, setDrag] = useState(false);
  const fileId = useId();
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        const f = e.dataTransfer.files?.[0];
        if (f) onFile(f);
      }}
      className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed p-6 text-center transition ${
        drag
          ? "border-royal-light bg-royal/5"
          : "border-slate-200 bg-slate-soft"
      }`}
    >
      {file ? (
        <div className="flex flex-col items-center gap-2">
          <CheckCircle2 size={28} className="text-forest" />
          <p className="max-w-full truncate text-sm font-medium text-slate-700">
            {file.name}
          </p>
          <p className="text-xs text-slate-400">
            {(file.size / 1024).toFixed(0)} KB
          </p>
          <button
            className="mt-1 flex items-center gap-1 text-xs font-semibold text-crimson-alert"
            onClick={() => onFile(null)}
          >
            <X size={12} /> Remove
          </button>
        </div>
      ) : (
        <label
          htmlFor={fileId}
          className="flex w-full cursor-pointer flex-col items-center gap-2"
        >
          <UploadCloud size={30} className="text-royal-light" />
          <span className="text-sm font-medium text-slate-700">{label}</span>
          <span className="text-xs text-slate-400">
            or drag &amp; drop here
          </span>
          <span className="rounded-lg bg-royal-light px-4 py-2 text-xs font-semibold text-white transition hover:bg-royal">
            Browse file
          </span>
        </label>
      )}
      <input
        id={fileId}
        type="file"
        accept={accept}
        className="sr-only"
        onChange={(e) => onFile(e.target.files?.[0] ?? null)}
      />
    </div>
  );
}
