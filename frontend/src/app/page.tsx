"use client";

import { useEffect, useRef, useMemo, useState } from "react";
import { motion } from "framer-motion";
import {
  ShieldCheck,
  ShieldAlert,
  FileSearch,
  Scale,
  Sparkles,
  Lock,
  BadgeCheck,
  Zap,
  ChevronRight,
} from "lucide-react";
import IntakeWizard from "../components/IntakeWizard";
import AuditDashboard from "../components/AuditDashboard";
import type { AuditReport } from "../lib/types";
import { submitAudit } from "../lib/api";

interface WizardData {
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

export default function Page() {
  const [started, setStarted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState<AuditReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const intakeRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to the intake wizard when the user clicks a CTA.
  useEffect(() => {
    if (started && intakeRef.current) {
      intakeRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [started]);

  const runAudit = async (data: WizardData) => {
    setLoading(true);
    setError(null);
    try {
      const r = await submitAudit(data);
      setReport(r);
    } catch (e: any) {
      const msg = e?.message ?? "";
      setError(
        /Failed to fetch|fetch failed|NetworkError|Network Error/i.test(msg)
          ? "Could not reach the audit engine at localhost:8000. Make sure the backend is running (python3 -m uvicorn main:app --port 8000 in backend/) and that no firewall/adblocker is blocking it."
          : msg || "Audit failed. Please try again."
      );
      setLoading(false);
    }
  };

  const reset = () => {
    setReport(null);
    setStarted(false);
    setError(null);
    setLoading(false);
  };

  // Landing + pricing (pre-start)
  const body = useMemo(() => {
    if (report) return <AuditDashboard report={report} onReset={reset} />;
    return (
      <div className="mx-auto w-full max-w-4xl">
        <Hero onStart={() => setStarted(true)} />
        {!started ? (
          <Pricing onStart={() => setStarted(true)} />
        ) : (
          <motion.div
            ref={intakeRef}
            className="scroll-mt-24"
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
          >
            <div className="mb-6 text-center">
              <h2 className="text-2xl font-bold text-slate-900">
                Enter your claim details
              </h2>
              <p className="mx-auto mt-2 max-w-xl text-sm text-slate-500">
                We take <em>every</em> input the insurer checks — age, region,
                sum insured, policy age, diagnosis, and the exact hospital bill
                breakdown — then run the deterministic IRDAI math. Nothing is
                assumed.
              </p>
            </div>
            {error && (
              <div className="mx-auto mb-4 max-w-3xl rounded-xl border border-crimson-alert/30 bg-crimson-alert/5 p-4 text-sm text-crimson-alert">
                {error}
              </div>
            )}
            <IntakeWizard
              onRun={runAudit}
              loading={loading}
              onCancel={() => setStarted(false)}
            />
          </motion.div>
        )}
      </div>
    );
  }, [report, started, loading, error]);

  return (
    <main className="min-h-screen">
      {/* Top bar */}
      <header className="sticky top-0 z-20 border-b border-slate-100 bg-white/80 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
          <button onClick={reset} className="flex items-center gap-2">
            <span className="grid h-9 w-9 place-items-center rounded-lg bg-royal-light text-white">
              <ShieldCheck size={20} />
            </span>
            <span className="text-lg font-bold text-slate-900">
              The Policy{" "}
              <span className="text-royal-light">Truthteller</span>
            </span>
          </button>
          <div className="hidden items-center gap-2 text-xs font-medium text-slate-500 sm:flex">
            <Lock size={13} className="text-forest" />
            Zero-hallucination audit · Deterministic IRDAI math
          </div>
        </div>
      </header>

      <div className="px-4 py-10">{body}</div>

      <footer className="border-t border-slate-100 py-8 text-center text-xs text-slate-400">
        The Policy Truthteller — auditing insurance contracts, not reversing
        transactions. For decision support only.
      </footer>
    </main>
  );
}

function Hero({ onStart }: { onStart: () => void }) {
  return (
    <motion.section
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="py-10 text-center"
    >
      <div className="mx-auto mb-4 flex w-fit items-center gap-1.5 rounded-full bg-forest/10 px-4 py-1.5 text-xs font-semibold text-forest-deep">
        <Sparkles size={13} /> IRDAI-compliant · 36-mo PED cap · 5-yr moratorium
      </div>
      <h1 className="mx-auto max-w-3xl text-4xl font-extrabold leading-tight text-slate-900 sm:text-5xl">
        Your policy was written with{" "}
        <span className="text-royal-light">3–4 hidden ways</span> to say no.
      </h1>
      <p className="mx-auto mt-4 max-w-2xl text-lg text-slate-600">
        Upload your policy PDF. We extract its clauses and run a{" "}
        <span className="font-semibold text-slate-800">
          deterministic, hallucination-proof engine
        </span>{" "}
        that shows you the exact traps, your true payout, and drafts the
        Ombudsman appeal that legally belongs to you.
      </p>
      <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
        <button onClick={onStart} className="btn-primary bg-royal text-base px-7 py-3">
          Audit My Policy <ChevronRight size={18} />
        </button>
        <button onClick={onStart} className="btn-ghost text-base px-6 py-3">
          Appeal a Denied Claim
        </button>
      </div>

      {/* Feature highlights */}
      <div className="mx-auto mt-12 grid max-w-4xl gap-4 sm:grid-cols-3">
        <Feature icon={<FileSearch />} title="Truth Table" text="The exact clauses that can deny your specific family — quoted, not summarized." />
        <Feature icon={<Scale />} title="Ombudsman Appeal" text="A clause-cited, math-backed appeal to your Grievance Officer and the Ombudsman." />
        <Feature icon={<BadgeCheck />} title="Optimal Strategy" text="The billing split and room category that removes proportionate deductions." />
      </div>
    </motion.section>
  );
}

function Feature({ icon, title, text }: { icon: React.ReactNode; title: string; text: string }) {
  return (
    <div className="card text-left">
      <div className="mb-2 text-royal-light">{icon}</div>
      <h3 className="text-sm font-bold text-slate-800">{title}</h3>
      <p className="mt-1 text-xs leading-relaxed text-slate-500">{text}</p>
    </div>
  );
}

function Pricing({ onStart }: { onStart: () => void }) {
  return (
    <motion.section
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1 }}
      transition={{ delay: 0.15 }}
      className="py-10"
    >
      <h2 className="mb-6 text-center text-2xl font-bold text-slate-900">
        Simple, honest pricing
      </h2>
      <div className="mx-auto grid max-w-3xl gap-4 sm:grid-cols-2">
        <div className="card flex flex-col border-royal/20">
          <div className="flex items-center gap-1 text-xs font-semibold uppercase text-royal">
            <Zap size={13} /> Per Audit
          </div>
          <div className="mt-2 text-3xl font-extrabold text-slate-900">
            ₹299
            <span className="text-sm font-medium text-slate-400"> / claim crisis</span>
          </div>
          <p className="mt-2 flex-1 text-sm text-slate-500">
            Full truth table + optimal claim strategy for a single policy.
          </p>
          <button onClick={onStart} className="btn-primary mt-4">Start Audit</button>
        </div>
        <div className="card flex flex-col border-forest/30 bg-forest/5">
          <div className="flex items-center gap-1 text-xs font-semibold uppercase text-forest-deep">
            <ShieldAlert size={13} /> Claim Crisis + Appeal
          </div>
          <div className="mt-2 text-3xl font-extrabold text-slate-900">
            ₹499
            <span className="text-sm font-medium text-slate-400"> / appeal</span>
          </div>
          <p className="mt-2 flex-1 text-sm text-slate-500">
            Everything in ₹299, plus the clause-cited Ombudsman appeal drafter
            with the math that wins.
          </p>
          <button onClick={onStart} className="btn-primary mt-4 bg-forest hover:bg-forest-deep">
            Audit + Appeal
          </button>
        </div>
      </div>
    </motion.section>
  );
}
