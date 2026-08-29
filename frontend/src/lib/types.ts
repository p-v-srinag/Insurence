// TypeScript mirrors of the backend Pydantic schemas.

export type ClaimStatus = "high_approval" | "subject_to_deductions" | "high_rejection_risk";

export interface ClaimProbabilityScore {
  overall_score: number;
  status: ClaimStatus;
  waiting_period_score: number;
  exclusion_score: number;
  sublimit_score: number;
  disclosure_score: number;
  breakdown: Record<string, number>;
}

export interface ProportionateDeductionResult {
  applies: boolean;
  allowed_room_rent: number | null;
  actual_room_rent: number | null;
  deduction_percentage: number;
  associated_expenses_billed: number;
  eligible_associated_expenses: number;
  deduction_amount: number;
  formula_used: string;
}

export interface WaitingPeriodAnalysis {
  ped_compliant: boolean;
  specific_ailment_compliant: boolean;
  initial_waiting_compliant: boolean;
  moratorium_applies: boolean;
  ped_effective_cap_months: number;
  policy_tenure_months: number;
  details: string;
}

export interface ExclusionMatch {
  exclusion_name: string;
  clause_reference: string;
  matches_claim: boolean;
  severity: "critical" | "warning" | "info";
  financial_impact: number;
}

export interface SubLimitBreach {
  limit_name: string;
  allowed_amount: number;
  claimed_amount: number;
  breach_amount: number;
  clause_reference: string;
}

export interface OptimalClaimStrategy {
  recommended_room_category: string;
  recommended_room_rent_per_day: number;
  expected_payout: number;
  out_of_pocket: number;
  savings_vs_current: number;
  proportionate_deduction_avoided: boolean;
  strategy_notes: string[];
}

export interface TruthTableRow {
  trap_name: string;
  policy_reference: string;
  financial_impact: number;
  severity: "critical" | "warning" | "info";
}

export interface FailureAnalysisItem {
  failure_reason: string;
  clause_triggered: string;
  irDAI_reference?: string | null;
  probability_of_rejection: number;
  preemptive_action: string;
}

export interface OmbudsmanAppeal {
  to_gro: string;
  to_ombudsman: string;
  subject: string;
  body: string;
  clause_citations: string[];
  irDAI_circulars: string[];
  mathematical_calculations: string;
  annexures: string[];
}

export interface AuditReport {
  claim_probability: ClaimProbabilityScore;
  proportionate_deduction: ProportionateDeductionResult;
  waiting_period_analysis: WaitingPeriodAnalysis;
  exclusion_matches: ExclusionMatch[];
  sublimit_breaches: SubLimitBreach[];
  optimal_strategy: OptimalClaimStrategy;
  truth_table: TruthTableRow[];
  failure_analysis: FailureAnalysisItem[];
  ombudsman_appeal: OmbudsmanAppeal;
  total_eligible_amount: number;
  total_deductions: number;
  final_payout: number;
  out_of_pocket_total: number;
}
