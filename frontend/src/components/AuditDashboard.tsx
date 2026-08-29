"use client";

import { useMemo, useState } from "react";
import { motion } from "framer-motion";
import {
  Gauge,
  AlertTriangle,
  ShieldAlert,
  Shuffle,
  FileText,
  Scale,
  Copy,
  Check,
  Download,
  TrendingDown,
  TrendingUp,
  BadgeIndianRupee,
  Lock,
  Info,
} from "lucide-react";
import type { AuditReport } from "../lib/types";
import { formatINR } from "../lib/api";

const STATUS_META: Record<
  AuditReport["claim_probability"]["status"],
  { label: string; color: string; bg: string; ring: string }
> = {
  high_approval: {
    label: "High Approval Likelihood",
    color: "#059669",
    bg: "#ecfdf5",
    ring: "#10B981",
  },
  subject_to_deductions: {
    label: "Subject to Severe Deductions",
    color: "#b45309",
    bg: "#fffbeb",
    ring: "#F59E0B",
  },
  high_rejection_risk: {
    label: "High Rejection Risk",
    color: "#b91c1c",
    bg: "#fef2f2",
    ring: "#EF4444",
  },
};

export default function AuditDashboard({
  report,
  onReset,
}: {
  report: AuditReport;
  onReset: () => void;
}) {
  const meta = STATUS_META[report.claim_probability.status];
  const [copied, setCopied] = useState(false);

  const copyAppeal = async () => {
    await navigator.clipboard.writeText(
      `${report.ombudsman_appeal.to_gro}\n\n${report.ombudsman_appeal.body}`
    );
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const downloadAppeal = () => {
    const text = `TO: ${report.ombudsman_appeal.to_gro}\nCC: ${report.ombudsman_appeal.to_ombudsman}\nSUBJECT: ${report.ombudsman_appeal.subject}\n\n${report.ombudsman_appeal.body}\n\n--- MATHEMATICAL COMPUTATION ---\n${report.ombudsman_appeal.mathematical_calculations}\n\n--- CLAUSE CITATIONS ---\n${report.ombudsman_appeal.clause_citations.join("\n")}\n\n--- IRDAI REFERENCES ---\n${report.ombudsman_appeal.irDAI_circulars.join("\n")}\n\n--- ANNEXURES ---\n${report.ombudsman_appeal.annexures.join("\n")}`;
    const blob = new Blob([text], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "ombudsman_appeal.txt";
    a.click();
    URL.revokeObjectURL(url);
  };

  const truthCritical = report.truth_table.filter(
    (t) => t.severity === "critical"
  ).length;

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="w-full max-w-6xl mx-auto space-y-6"
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Claim Audit Report</h2>
          <p className="flex items-center gap-1.5 text-xs text-slate-500">
            <Lock size={12} className="text-forest" />
            Every figure below is computed deterministically by a hardcoded IRDAI
            rules engine — zero hallucination.
          </p>
        </div>
        <button className="btn-ghost" onClick={onReset}>
          New Claim Input
        </button>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* LEFT: Probability gauge + metrics */}
        <div className="card flex flex-col items-center">
          <h3 className="mb-2 flex items-center gap-2 self-start text-sm font-semibold text-slate-700">
            <Gauge size={16} className="text-royal-light" /> Claim Probability
          </h3>
          <ProbabilityGauge
            score={report.claim_probability.overall_score}
            ring={meta.ring}
          />
          <div
            className="mt-3 rounded-full px-4 py-1.5 text-sm font-bold"
            style={{ background: meta.bg, color: meta.color }}
          >
            {meta.label}
          </div>

          <div className="mt-5 grid w-full grid-cols-2 gap-3">
            <Metric
              label="Eligible Amount"
              value={formatINR(report.total_eligible_amount)}
              icon={<BadgeIndianRupee size={14} className="text-royal-light" />}
            />
            <Metric
              label="Final Payout"
              value={formatINR(report.final_payout)}
              icon={<TrendingUp size={14} className="text-forest" />}
            />
            <Metric
              label="Total Deductions"
              value={formatINR(report.total_deductions)}
              icon={<TrendingDown size={14} className="text-crimson-alert" />}
            />
            <Metric
              label="Your Out-of-Pocket"
              value={formatINR(report.out_of_pocket_total)}
              icon={<AlertTriangle size={14} className="text-amber-warn" />}
            />
          </div>

          {/* score breakdown bars */}
          <div className="mt-5 w-full space-y-2">
            <ScoreBar label="Waiting Period" value={report.claim_probability.waiting_period_score} />
            <ScoreBar label="Exclusions" value={report.claim_probability.exclusion_score} />
            <ScoreBar label="Sub-limits" value={report.claim_probability.sublimit_score} />
            <ScoreBar label="Disclosure / Moratorium" value={report.claim_probability.disclosure_score} />
          </div>
        </div>

        {/* RIGHT 2/3: optimal strategy + waiting period */}
        <div className="lg:col-span-2 space-y-6">
          {/* Optimal strategy */}
          <div className="card border-forest/20">
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-forest-deep">
              <Shuffle size={16} /> Optimal Claim Strategy & Math Breakdown
            </h3>
            {(report.optimal_strategy.strategy_notes ?? []).map((n, i) => (
              <p
                key={i}
                className="mb-2 flex items-start gap-2 text-sm text-slate-700"
              >
                <span className="mt-0.5 text-forest">•</span> {n}
              </p>
            ))}
            <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <MiniStat label="Recommended Room" value={report.optimal_strategy.recommended_room_category} />
              <MiniStat label="Room Rent / day" value={formatINR(report.optimal_strategy.recommended_room_rent_per_day)} />
              <MiniStat label="You Save" value={formatINR(report.optimal_strategy.savings_vs_current)} />
              <MiniStat label="Proportional Avoided" value={report.optimal_strategy.proportionate_deduction_avoided ? "Yes" : "No"} />
            </div>
            {report.proportionate_deduction.applies && (
              <div className="mt-4 rounded-lg bg-slate-soft p-3 font-mono text-xs text-slate-600">
                <p className="mb-1 font-semibold text-slate-700">
                  Proportionate Deduction Formula (IRDAI-standard):
                </p>
                <p>
                  Eligible = Billed Associated × (Allowed / Actual) ={" "}
                  {formatINR(report.proportionate_deduction.associated_expenses_billed)} × (
                  {formatINR(report.proportionate_deduction.allowed_room_rent)} /{" "}
                  {formatINR(report.proportionate_deduction.actual_room_rent)}) ={" "}
                  {formatINR(report.proportionate_deduction.eligible_associated_expenses)}
                </p>
                <p className="mt-1 text-crimson-alert">
                  Deduction: {formatINR(report.proportionate_deduction.deduction_amount)}
                </p>
              </div>
            )}
          </div>

          {/* Waiting period + IRDAI */}
          <div className="card">
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-royal">
              <Scale size={16} /> Waiting Period & Statutory Compliance
            </h3>
            <p className="text-sm text-slate-600">
              {report.waiting_period_analysis.details}
            </p>
            <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Pill
                green={report.waiting_period_analysis.ped_compliant}
                label="PED Waiting"
              />
              <Pill
                green={report.waiting_period_analysis.specific_ailment_compliant}
                label="Specific Ailment"
              />
              <Pill
                green={report.waiting_period_analysis.moratorium_applies}
                label="5-Yr Moratorium"
              />
              <Pill
                green={report.waiting_period_analysis.initial_waiting_compliant}
                label="Initial Waiting"
              />
            </div>
            <p className="mt-3 text-[11px] text-slate-400">
              IRDAI mandates: PED capped at 36 months regardless of policy text;
              60-month moratorium bars repudiation on non-disclosure (except fraud).
            </p>
          </div>
        </div>
      </div>

      {/* Truth table */}
      <div className="card">
        <h3 className="mb-1 flex items-center gap-2 text-sm font-semibold text-slate-800">
          <ShieldAlert size={16} className="text-amber-warn" /> The Truth Table —
          Contractual Traps in YOUR Policy
          {truthCritical > 0 && (
            <span className="rounded-full bg-crimson-alert/10 px-2 py-0.5 text-[10px] font-bold text-crimson-alert">
              {truthCritical} critical
            </span>
          )}
        </h3>
        <p className="mb-4 text-xs text-slate-500">
          The hidden restrictions discovered in your specific policy.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-left text-sm">
            <thead>
              <tr className="border-b border-slate-100 text-xs uppercase tracking-wide text-slate-400">
                <th className="py-2 pr-3">Clause / Trap</th>
                <th className="py-2 pr-3">Policy Reference</th>
                <th className="py-2 pr-3">Financial Impact</th>
                <th className="py-2">Severity</th>
              </tr>
            </thead>
            <tbody>
              {report.truth_table.length === 0 && (
                <tr>
                  <td colSpan={4} className="py-4 text-center text-slate-400">
                    No major traps detected on current inputs.
                  </td>
                </tr>
              )}
              {report.truth_table.map((t, i) => (
                <tr key={i} className="border-b border-slate-50">
                  <td className="py-3 pr-3 font-medium text-slate-700">
                    {t.trap_name}
                  </td>
                  <td className="py-3 pr-3 font-mono text-xs text-royal-light">
                    {t.policy_reference}
                  </td>
                  <td className="py-3 pr-3">
                    <span
                      className={
                        t.financial_impact > 0
                          ? "font-semibold text-crimson-alert"
                          : "text-slate-400"
                      }
                    >
                      {t.financial_impact > 0
                        ? `- ${formatINR(t.financial_impact)}`
                        : "—"}
                    </span>
                  </td>
                  <td className="py-3">
                    <SeverityChip severity={t.severity} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Failure analysis */}
      <div className="card border-crimson-alert/20">
        <h3 className="mb-1 flex items-center gap-2 text-sm font-semibold text-crimson-alert">
          <AlertTriangle size={16} /> Failure Analysis — Why This Claim Could Fail
        </h3>
        <p className="mb-4 text-xs text-slate-500">
          Mapped from your exact situation to the exact clause that triggers it,
          with pre-emptive steps before formal submission.
        </p>
        <div className="space-y-3">
          {report.failure_analysis.map((f, i) => (
            <div
              key={i}
              className="flex flex-col gap-2 rounded-xl border border-slate-100 bg-slate-soft p-4 sm:flex-row sm:items-start"
            >
              <div className="flex-1">
                <p className="text-sm font-semibold text-slate-800">
                  {f.failure_reason}
                </p>
                <p className="mt-1 font-mono text-xs text-royal-light">
                  Trigger: {f.clause_triggered}
                </p>
                {f.irDAI_reference && (
                  <p className="mt-0.5 text-xs text-slate-500">
                    IRDAI: {f.irDAI_reference}
                  </p>
                )}
                <p className="mt-1.5 text-sm text-slate-600">
                  <span className="font-semibold text-forest-deep">Act now: </span>
                  {f.preemptive_action}
                </p>
              </div>
              <div className="shrink-0 text-center">
                <div
                  className="text-2xl font-bold"
                  style={{ color: f.probability_of_rejection >= 70 ? "#EF4444" : f.probability_of_rejection >= 40 ? "#F59E0B" : "#10B981" }}
                >
                  {Math.round(f.probability_of_rejection)}%
                </div>
                <div className="text-[10px] uppercase text-slate-400">
                  rejection risk
                </div>
              </div>
            </div>
          ))}
          {report.exclusion_matches.length > 0 && (
            <div className="rounded-xl border border-amber-warn/30 bg-amber-warn/5 p-4 text-sm text-slate-700">
              <p className="font-semibold text-amber-warn">
                Exclusion match detected on diagnosis:
              </p>
              {report.exclusion_matches.map((e, i) => (
                <p key={i} className="mt-1">
                  • {e.exclusion_name} ({e.clause_reference})
                </p>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Ombudsman appeal */}
      <div className="card border-royal/20">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-royal">
            <FileText size={16} /> Ombudsman & Grievance Appeal Drafter
          </h3>
          <div className="flex gap-2">
            <button className="btn-ghost !py-1.5 text-xs" onClick={copyAppeal}>
              {copied ? <Check size={14} className="text-forest" /> : <Copy size={14} />}
              {copied ? "Copied" : "Copy"}
            </button>
            <button className="btn-ghost !py-1.5 text-xs" onClick={downloadAppeal}>
              <Download size={14} /> Download
            </button>
          </div>
        </div>
        <div className="space-y-2 rounded-xl bg-slate-soft p-4 font-mono text-xs leading-relaxed text-slate-700">
          <p className="font-semibold text-slate-800">
            TO: {report.ombudsman_appeal.to_gro}
          </p>
          <p className="font-semibold text-slate-800">
            CC: {report.ombudsman_appeal.to_ombudsman}
          </p>
          <p className="font-semibold text-royal">
            SUBJECT: {report.ombudsman_appeal.subject}
          </p>
          <pre className="whitespace-pre-wrap font-mono text-xs text-slate-600">
            {report.ombudsman_appeal.body}
          </pre>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {report.ombudsman_appeal.irDAI_circulars.map((r, i) => (
            <span
              key={i}
              className="rounded-full bg-royal/10 px-3 py-1 text-[11px] font-semibold text-royal"
            >
              {r}
            </span>
          ))}
        </div>
      </div>

      {/* Disclaimer */}
      <p className="flex items-start gap-2 text-[11px] text-slate-400">
        <Info size={13} className="mt-0.5 shrink-0" />
        This report is a deterministic audit of IRDAI rules and your policy text. It is
        for decision support and should be verified with the insurer before filing. The
        appeal is drafted from the computed math and clause citations — no figures are
        invented.
      </p>
    </motion.div>
  );
}

/* ---------------- Sub-components ---------------- */

function ProbabilityGauge({ score, ring }: { score: number; ring: string }) {
  const r = 62;
  const circ = 2 * Math.PI * r;
  const offset = circ - (score / 100) * circ;
  const color = score >= 75 ? "#10B981" : score >= 50 ? "#F59E0B" : "#EF4444";

  return (
    <div className="relative h-44 w-44">
      <svg viewBox="0 0 150 150" className="h-full w-full -rotate-90">
        <circle
          cx="75"
          cy="75"
          r={r}
          fill="none"
          stroke="#EEF2F7"
          strokeWidth="13"
        />
        <motion.circle
          cx="75"
          cy="75"
          r={r}
          fill="none"
          stroke={color}
          strokeWidth="13"
          strokeLinecap="round"
          strokeDasharray={circ}
          initial={{ strokeDashoffset: circ }}
          animate={{ strokeDashoffset: offset }}
          transition={{ duration: 1.2, ease: "easeOut" }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-4xl font-extrabold" style={{ color }}>
          {score}%
        </span>
        <span className="text-[10px] uppercase tracking-wide text-slate-400">
          approval odds
        </span>
      </div>
    </div>
  );
}

function Metric({ label, value, icon }: { label: string; value: string; icon: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-100 bg-slate-soft p-3">
      <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-400">
        {icon} {label}
      </div>
      <div className="mt-1 text-sm font-bold text-slate-800">{value}</div>
    </div>
  );
}

function ScoreBar({ label, value }: { label: string; value: number }) {
  const v = Math.max(0, Math.min(100, value));
  return (
    <div>
      <div className="flex justify-between text-[11px] text-slate-500">
        <span>{label}</span>
        <span className="font-semibold">{Math.round(v)}%</span>
      </div>
      <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
        <div
          className="h-full rounded-full transition-all"
          style={{
            width: `${v}%`,
            background: v >= 75 ? "#10B981" : v >= 50 ? "#F59E0B" : "#EF4444",
          }}
        />
      </div>
    </div>
  );
}

function MiniStat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-slate-100 p-2.5">
      <div className="text-[10px] uppercase tracking-wide text-slate-400">{label}</div>
      <div className="mt-0.5 text-sm font-bold text-slate-800">{value}</div>
    </div>
  );
}

function Pill({ green, label }: { green: boolean; label: string }) {
  return (
    <div
      className={`rounded-lg px-3 py-2 text-center text-xs font-semibold ${
        green ? "bg-forest/10 text-forest-deep" : "bg-crimson-alert/10 text-crimson-alert"
      }`}
    >
      {label}: {green ? "OK" : "At Risk"}
    </div>
  );
}

function SeverityChip({ severity }: { severity: string }) {
  const map: Record<string, string> = {
    critical: "bg-crimson-alert/10 text-crimson-alert",
    warning: "bg-amber-warn/10 text-amber-warn",
    info: "bg-royal/10 text-royal",
  };
  return (
    <span
      className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold capitalize ${map[severity]}`}
    >
      {severity}
    </span>
  );
}
