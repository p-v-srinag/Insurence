from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Literal, Dict, Any
from datetime import date
from enum import Enum


class InsuranceCategory(str, Enum):
    HEALTH = "Health"
    MOTOR = "Motor"
    LIFE = "Life"
    COMMERCIAL = "Commercial"


class RoomRentType(str, Enum):
    NO_CAPPING = "no_capping"
    ABSOLUTE_LIMIT = "absolute_limit"
    PERCENTAGE_SUM_INSURED = "percentage_sum_insured"


class PolicyRulesSchema(BaseModel):
    policy_name: str
    sum_insured: float
    room_rent_type: RoomRentType
    room_rent_limit_per_day: float
    icu_rent_limit_per_day: Optional[float] = None
    proportionate_deduction_clause: bool = Field(
        description="True if policy applies proportionate deductions on ICU/Room rent breach"
    )
    ped_waiting_period_months: int
    specific_ailment_waiting_period_months: int
    initial_waiting_period_days: int
    copay_percentage: float
    consumables_covered: bool
    mandatory_exclusions: List[str]
    clause_citations: Dict[str, str] = Field(
        default_factory=dict,
        description="Mapping of clause names to page/section references"
    )
    ayush_covered: bool = False
    domiciliary_hospitalization_limit: Optional[float] = None
    daycare_procedures_covered: bool = True
    no_claim_bonus_percentage: float = 0.0
    restore_sum_insured: bool = False
    daily_cash_benefit: Optional[float] = None
    organ_donor_expenses_covered: bool = False
    modern_treatment_methods_covered: bool = False


class UserProfile(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    age: int = Field(ge=18, le=100)
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")


class ClaimParticulars(BaseModel):
    category: InsuranceCategory
    insurer_name: str
    sum_insured: float = Field(gt=0)
    annual_premium_paid: float = Field(ge=0)
    policy_age_months: int = Field(ge=0)
    claim_amount_requested: float = Field(gt=0)


class HospitalBillBreakdown(BaseModel):
    room_rent_charged_per_day: float = Field(ge=0)
    icu_rent_charged_per_day: float = Field(ge=0)
    number_of_days_admitted: int = Field(ge=1)
    surgeon_fees: float = Field(ge=0)
    ot_charges: float = Field(ge=0)
    nursing_charges: float = Field(ge=0)
    anesthesia_charges: float = Field(ge=0)
    pharmacy_charges: float = Field(ge=0)
    implant_charges: float = Field(ge=0)
    consumables_charges: float = Field(ge=0)
    diagnostic_charges: float = Field(ge=0)
    other_charges: float = Field(ge=0, default=0)
    admission_type: Literal["emergency", "planned", "daycare"] = "planned"
    diagnosis: str
    icd10_code: Optional[str] = None
    # IRDAI Turnaround-Time (TAT) tracking:
    # cashless request approval and cashless discharge settlement, in minutes.
    cashless_approval_minutes: Optional[int] = None
    cashless_discharge_minutes: Optional[int] = None
    # Disclosure: how long before the claim event the condition was first
    # declared in writing to the insurer (None = unknown). Drives the
    # non-disclosure / moratorium analysis.
    condition_disclosed_months_ago: Optional[int] = None


class MotorClaimDetails(BaseModel):
    vehicle_type: str = Field(default="Car", description="2-Wheeler/Bike, Car, Truck/Lorry, Bus/Heavy Commercial")
    vehicle_make: str
    vehicle_model: str
    vehicle_year: int
    registration_number: str = Field(pattern=r"^[A-Z]{2}[0-9]{2}[A-Z]{1,2}[0-9]{4}$")
    damaged_components: List[str] = Field(default_factory=list)
    estimated_repair_cost: float = Field(ge=0)
    depreciation_applied: float = Field(ge=0, le=100, default=0)


class IntakeRequest(BaseModel):
    user_profile: UserProfile
    claim_particulars: ClaimParticulars
    hospital_bill: Optional[HospitalBillBreakdown] = None
    motor_claim: Optional[MotorClaimDetails] = None


class ProportionateDeductionResult(BaseModel):
    applies: bool
    allowed_room_rent: float
    actual_room_rent: float
    deduction_percentage: float
    associated_expenses_billed: float
    eligible_associated_expenses: float
    deduction_amount: float
    formula_used: str


class WaitingPeriodAnalysis(BaseModel):
    ped_compliant: bool
    specific_ailment_compliant: bool
    initial_waiting_compliant: bool
    moratorium_applies: bool
    ped_effective_cap_months: int = 36
    policy_tenure_months: int
    details: str


class ExclusionMatch(BaseModel):
    exclusion_name: str
    clause_reference: str
    matches_claim: bool
    severity: Literal["critical", "warning", "info"]
    financial_impact: float = 0


class SubLimitBreach(BaseModel):
    limit_name: str
    allowed_amount: float
    claimed_amount: float
    breach_amount: float
    clause_reference: str


class ClaimProbabilityScore(BaseModel):
    overall_score: float = Field(ge=0, le=100)
    status: Literal["high_approval", "subject_to_deductions", "high_rejection_risk"]
    waiting_period_score: float
    exclusion_score: float
    sublimit_score: float
    disclosure_score: float
    breakdown: Dict[str, Any]


class OptimalClaimStrategy(BaseModel):
    recommended_room_category: str
    recommended_room_rent_per_day: float
    expected_payout: float
    out_of_pocket: float
    savings_vs_current: float
    proportionate_deduction_avoided: bool
    strategy_notes: List[str]


class TruthTableRow(BaseModel):
    trap_name: str
    policy_reference: str
    financial_impact: float
    severity: Literal["critical", "warning", "info"]


class FailureAnalysisItem(BaseModel):
    failure_reason: str
    clause_triggered: str
    irDAI_reference: Optional[str] = None
    probability_of_rejection: float
    preemptive_action: str


class OmbudsmanAppeal(BaseModel):
    to_gro: str
    to_ombudsman: str
    subject: str
    body: str
    clause_citations: List[str]
    irDAI_circulars: List[str]
    mathematical_calculations: str
    annexures: List[str]


class AuditReport(BaseModel):
    claim_probability: ClaimProbabilityScore
    proportionate_deduction: ProportionateDeductionResult
    waiting_period_analysis: WaitingPeriodAnalysis
    exclusion_matches: List[ExclusionMatch]
    sublimit_breaches: List[SubLimitBreach]
    optimal_strategy: OptimalClaimStrategy
    truth_table: List[TruthTableRow]
    failure_analysis: List[FailureAnalysisItem]
    ombudsman_appeal: OmbudsmanAppeal
    total_eligible_amount: float
    total_deductions: float
    final_payout: float
    out_of_pocket_total: float