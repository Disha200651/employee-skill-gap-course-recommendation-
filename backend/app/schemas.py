from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

UserRole = Literal["employee", "manager", "hr_manager"]
SeniorityLevel = Literal["Junior", "Mid-Level", "Senior", "Lead"]
CourseLevel = Literal["Beginner", "Intermediate", "Advanced"]


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    role: UserRole = "employee"

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Name must contain at least 2 characters")
        return cleaned

    @field_validator("password")
    @classmethod
    def password_byte_limit(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 bytes")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10)


class UserOut(BaseModel):
    id: int
    name: str
    email: EmailStr
    role: UserRole
    employee_id: int | None = None
    employee_code: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut


class MessageOut(BaseModel):
    message: str


# ---------------------------------------------------------------------------
# Skills and normalization
# ---------------------------------------------------------------------------
class SkillProficiencyOut(BaseModel):
    skill_id: str
    name: str
    category: str
    domain: str | None = None
    proficiency: float
    normalized_proficiency: float
    proficiency_level: str
    raw: str | None = None
    match_method: str | None = None
    match_score: float | None = None
    base_proficiency: float | None = None
    effective_proficiency: float | None = None
    verified_effective_proficiency: float | None = None
    calibration_delta: float | None = None
    evidence_score: float | None = None
    manager_rating: float | None = None
    assessment_score: float | None = None
    verification_badges: list[str] = Field(default_factory=list)


class SkillNormalizeRequest(BaseModel):
    raw_skills: str = Field(default="", max_length=5000)


class SkillNormalizationOut(BaseModel):
    skills: list[SkillProficiencyOut]
    unmatched_skills: list[str]


class TaxonomySkillOut(BaseModel):
    id: str
    name: str
    category: str
    domain: str | None = None
    prerequisite_skill_ids: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    is_custom: bool = False


class TaxonomyOut(BaseModel):
    categories: list[str]
    domains: list[str] = Field(default_factory=list)
    skills: list[TaxonomySkillOut]


class SkillCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    category: str = Field(min_length=2, max_length=80)
    domain: str | None = Field(default=None, max_length=80)
    aliases: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("name", "category")
    @classmethod
    def clean_skill_text(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Value must contain at least 2 characters")
        return cleaned


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------
class RoleSkillInput(BaseModel):
    skill: str = Field(min_length=1, max_length=80)
    weight: int = Field(default=3, ge=1, le=5)
    target_proficiency: float = Field(default=3, ge=1, le=5)


class RoleSkillOut(BaseModel):
    skill_id: str
    name: str
    category: str
    domain: str | None = None
    weight: float
    target_proficiency: float


class PreferredSkillOut(BaseModel):
    skill_id: str
    name: str
    category: str
    domain: str | None = None


class RoleCreate(BaseModel):
    code: str | None = Field(default=None, max_length=40)
    title: str = Field(min_length=2, max_length=140)
    department: str = Field(default="", max_length=120)
    seniority_level: SeniorityLevel = "Mid-Level"
    summary: str = Field(default="", max_length=300)
    required_skills: list[RoleSkillInput] = Field(min_length=1)
    preferred_skills: list[str] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=140)
    department: str | None = Field(default=None, max_length=120)
    seniority_level: SeniorityLevel | None = None
    summary: str | None = Field(default=None, max_length=300)
    required_skills: list[RoleSkillInput] | None = Field(default=None, min_length=1)
    preferred_skills: list[str] | None = None


class RoleOut(BaseModel):
    id: int
    code: str
    title: str
    department: str
    seniority_level: str
    summary: str
    required_skills: list[RoleSkillOut]
    preferred_skills: list[PreferredSkillOut]
    created_at: datetime | None = None
    updated_at: datetime | None = None


# ---------------------------------------------------------------------------
# Courses
# ---------------------------------------------------------------------------
class CourseCreate(BaseModel):
    code: str | None = Field(default=None, max_length=40)
    title: str = Field(min_length=2, max_length=200)
    provider: str = Field(min_length=1, max_length=120)
    level: CourseLevel = "Intermediate"
    duration_hours: float = Field(gt=0, le=500)
    target_skills: list[str] = Field(min_length=1)
    skill_tags: list[str] = Field(default_factory=list)
    syllabus_keywords: list[str] = Field(default_factory=list)
    description: str = Field(default="", max_length=600)
    rating: float = Field(default=4.0, ge=0, le=5)
    url: str | None = Field(default=None, max_length=500)

    @field_validator("url")
    @classmethod
    def clean_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class CourseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    provider: str | None = Field(default=None, min_length=1, max_length=120)
    level: CourseLevel | None = None
    duration_hours: float | None = Field(default=None, gt=0, le=500)
    target_skills: list[str] | None = Field(default=None, min_length=1)
    skill_tags: list[str] | None = None
    syllabus_keywords: list[str] | None = None
    description: str | None = Field(default=None, max_length=600)
    rating: float | None = Field(default=None, ge=0, le=5)
    url: str | None = Field(default=None, max_length=500)


class CourseOut(BaseModel):
    id: int
    code: str
    title: str
    provider: str
    level: str
    duration_hours: float
    target_skills: list[str]
    skill_tags: list[str]
    syllabus_keywords: list[str]
    description: str
    rating: float
    url: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


# ---------------------------------------------------------------------------
# Employees
# ---------------------------------------------------------------------------
class EmployeeCreate(BaseModel):
    code: str | None = Field(default=None, max_length=40)
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    current_role: str = Field(default="Employee", max_length=120)
    department: str = Field(default="", max_length=120)
    years_experience: float = Field(default=0, ge=0, le=60)
    qualifications: str = Field(default="", max_length=400)
    raw_skills: str = Field(default="", max_length=5000)
    target_role_id: int | None = None


class EmployeeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    email: EmailStr | None = None
    current_role: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=120)
    years_experience: float | None = Field(default=None, ge=0, le=60)
    qualifications: str | None = Field(default=None, max_length=400)
    raw_skills: str | None = Field(default=None, max_length=5000)
    target_role_id: int | None = None


class EmployeeOut(BaseModel):
    id: int
    code: str
    name: str
    email: EmailStr
    current_role: str
    department: str
    years_experience: float
    qualifications: str
    raw_skills: str
    target_role_id: int | None = None
    target_role_title: str | None = None
    target_role_code: str | None = None
    normalized_skills: list[SkillProficiencyOut]
    unmatched_skills: list[str]
    created_at: datetime | None = None
    updated_at: datetime | None = None


# ---------------------------------------------------------------------------
# Gap analysis and recommendations
# ---------------------------------------------------------------------------
class GapComputeRequest(BaseModel):
    employee_id: int = Field(gt=0)
    target_role_id: int | None = Field(default=None, gt=0)
    top_k: int = Field(default=5, ge=1, le=20)
    persist: bool = True
    answers: dict[str, str] | None = None
    weekly_study_hours: float | None = Field(default=None, ge=0, le=60)


class MatchedSkillOut(BaseModel):
    skill_id: str
    name: str
    category: str
    weight: float
    proficiency: float
    proficiency_level: str
    normalized_proficiency: float
    target_proficiency: float
    demand_tier: str = "core"
    demand_tier_label: str = "Core Requirement"
    trend_momentum: str = "steady"
    trend_momentum_label: str = "Steady"
    demand_pct: int = 0
    trend_note: str = ""
    is_high_priority_trend: bool = False
    trend_multiplier: float = 1.0
    trend_priority_score: float = 0.5
    base_proficiency: float = 0.0
    effective_proficiency: float = 0.0
    verified_effective_proficiency: float = 0.0
    calibration_delta: float = 0.0
    domain: str | None = None
    manager_rating: float | None = None
    assessment_score: float | None = None
    verification_badges: list[str] = Field(default_factory=list)


class GapSkillOut(BaseModel):
    skill_id: str
    name: str
    category: str
    weight: float
    target_proficiency: float
    current_proficiency: float
    gap_type: Literal["missing", "proficiency"]
    gap_levels: float
    priority_score: float
    demand_tier: str = "core"
    demand_tier_label: str = "Core Requirement"
    trend_momentum: str = "steady"
    trend_momentum_label: str = "Steady"
    demand_pct: int = 0
    trend_note: str = ""
    is_high_priority_trend: bool = False
    trend_multiplier: float = 1.0
    trend_priority_score: float = 0.5
    base_proficiency: float = 0.0
    effective_proficiency: float = 0.0
    verified_effective_proficiency: float = 0.0
    calibration_delta: float = 0.0
    domain: str | None = None
    manager_rating: float | None = None
    assessment_score: float | None = None
    verification_badges: list[str] = Field(default_factory=list)
    urgency_score: float = 0.0
    urgency: str = ""
    is_trending: bool = False
    estimated_hours: int = 0
    learning_phase: str = "Foundation"


class GapStatsOut(BaseModel):
    total_required: int
    matched_count: int
    gap_count: int
    missing_count: int
    below_target_count: int


class AddressedGapDetailOut(BaseModel):
    skill_id: str
    name: str
    weight: float
    gap_type: str
    demand_tier: str = "core"
    trend_momentum: str = "steady"


class RecommendedCourseOut(BaseModel):
    course_id: int | None = None
    code: str
    title: str
    provider: str
    level: str
    duration_hours: float
    rating: float
    url: str | None = None
    target_skills: list[str]
    addressed_skills: list[str] = Field(default_factory=list)
    addressed_gap_skills: list[str]
    addressed_gap_details: list[AddressedGapDetailOut]
    gap_overlap_score: float
    cosine_similarity: float
    trend_priority_score: float = 0.0
    level_alignment: float
    time_fit_score: float = 0.0
    difficulty_time_fit: float = 0.0
    match_score: float = 0.0
    trend_match: bool = False
    trend_badge: str | None = None
    relevance_score: float
    match_reason: str
    explanation: str = ""
    collaborative_score: float = 0.0
    peer_rating: float | None = None
    peer_count: int = 0
    recommendation_mode: str = "Content-Based (Cold-Start Fallback)"
    domain_conflict_penalty: float = 1.0
    primary_domain: str = ""


class CalibrationOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    applied: bool = False
    answered_count: int = 0
    total_questions: int = 0
    practice_index: float | None = None
    answers: dict[str, str] = Field(default_factory=dict)
    weekly_study_hours: float | None = None
    pacing: dict[str, Any] = Field(default_factory=dict)
    skill_evidence: dict[str, float] = Field(default_factory=dict)
    partial_credit: list[dict[str, Any]] = Field(default_factory=list)
    theory_discounts: list[dict[str, Any]] = Field(default_factory=list)


class TrendSkillOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    skill_id: str
    name: str
    category: str = ""
    is_required: bool = True
    weight: float = 0.0
    target_proficiency: float = 0.0
    demand_tier: str
    demand_tier_label: str
    trend_momentum: str
    trend_momentum_label: str
    demand_pct: int = 0
    note: str = ""
    trend_multiplier: float = 1.0
    trend_priority_score: float = 0.5
    is_high_priority_trend: bool = False
    current_proficiency: float = 0.0
    status: str = "not_started"
    is_gap: bool = False
    urgency: str = ""
    urgency_score: float = 0.0
    gap_type: str | None = None


class TrendGapOut(BaseModel):
    skill_id: str
    name: str
    demand_tier: str
    demand_tier_label: str
    trend_momentum: str
    trend_momentum_label: str
    urgency: str = ""
    urgency_score: float = 0.0
    note: str = ""


class RoleTrendsOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    role_id: int | None = None
    role_code: str
    role_title: str
    outlook: str = ""
    market_growth_pct: float = 0.0
    metadata_version: str = "1.0"
    updated: str = ""
    skills: list[TrendSkillOut] = Field(default_factory=list)
    high_priority_trend_gaps: list[TrendGapOut] = Field(default_factory=list)
    tier_counts: dict[str, int] = Field(default_factory=dict)
    momentum_counts: dict[str, int] = Field(default_factory=dict)


class LearningPathItemOut(BaseModel):
    order: int
    skill_id: str
    name: str
    phase: str
    urgency: str = ""
    urgency_score: float = 0.0
    demand_tier: str = "core"
    demand_tier_label: str = "Core Requirement"
    trend_momentum: str = "steady"
    trend_momentum_label: str = "Steady"
    estimated_hours: int = 0
    estimated_weeks: int = 1
    cumulative_weeks: int = 1
    weekly_hours_basis: float = 3.0
    prerequisite_skill_ids: list[str] = Field(default_factory=list)
    milestone: str = ""


class GapAnalysisOut(BaseModel):
    analysis_id: int | None = None
    employee_id: int
    employee_code: str
    employee_name: str
    target_role_id: int
    target_role_code: str
    target_role_title: str
    readiness_pct: float
    gap_score: float
    skill_gap_score: float = 0.0
    weighted_coverage: float
    cosine_similarity: float
    matched_skills: list[MatchedSkillOut]
    gap_skills: list[GapSkillOut]
    preferred_matches: list[str]
    normalized_skills: list[SkillProficiencyOut]
    unmatched_skills: list[str]
    stats: GapStatsOut
    calibration: CalibrationOut = Field(default_factory=CalibrationOut)
    trends: RoleTrendsOut | None = None
    high_priority_trend_gaps: list[TrendGapOut] = Field(default_factory=list)
    trending_gap_count: int = 0
    learning_path: list[LearningPathItemOut] = Field(default_factory=list)
    paced_course_plan: list[dict[str, Any]] = Field(default_factory=list)
    interactions: list[dict[str, Any]] = Field(default_factory=list)
    recommendations: list[RecommendedCourseOut]


# ---------------------------------------------------------------------------
# Resume parsing, role questions, and trends
# ---------------------------------------------------------------------------
class ResumeParseOut(BaseModel):
    source_name: str
    skills: list[SkillProficiencyOut]
    unmatched_skills: list[str] = Field(default_factory=list)
    years_experience: float | None = None
    qualifications: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    text_length: int = 0


class QuestionnaireOptionOut(BaseModel):
    id: str
    label: str
    value: int


class RoleQuestionOut(BaseModel):
    id: str
    prompt: str
    skill_ids: list[str]
    skill_names: list[str]
    options: list[QuestionnaireOptionOut]


class WeeklyHoursOptionOut(BaseModel):
    id: str
    label: str
    hours: float


class RoleQuestionnaireOut(BaseModel):
    role_id: int | None = None
    role_code: str
    role_title: str
    questions: list[RoleQuestionOut]
    weekly_hours_options: list[WeeklyHoursOptionOut]
    answers: dict[str, str] = Field(default_factory=dict)
    weekly_study_hours: float | None = None


class QuestionnaireSubmit(BaseModel):
    employee_id: int = Field(gt=0)
    role_id: int = Field(gt=0)
    answers: dict[str, str] = Field(default_factory=dict)
    weekly_study_hours: float | None = Field(default=None, ge=0, le=60)


class RoleTrendsResponse(RoleTrendsOut):
    pass


# ---------------------------------------------------------------------------
# Dataset import and evaluation
# ---------------------------------------------------------------------------
class ImportErrorItem(BaseModel):
    row: int
    field: str | None = None
    message: str


class DatasetImportResult(BaseModel):
    dataset_type: str
    filename: str
    rows_total: int
    created: int
    updated: int
    skipped: int
    errors: list[ImportErrorItem]
    message: str


class EvaluationMetricsOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    generated_at: str
    benchmark_version: str
    k_values: list[int]
    cases_count: int
    precision_at_3: float
    precision_at_5: float
    recall_at_3: float
    recall_at_5: float
    mrr: float
    ndcg_at_5: float = 0.0
    comparison: dict[str, Any] = Field(default_factory=dict)
    cases: list[dict[str, Any]]


# ---------------------------------------------------------------------------
# Advanced ML, verification, collaboration, governance
# ---------------------------------------------------------------------------
class VerificationOut(BaseModel):
    employee_id: int
    skill_id: str
    skill_name: str = ""
    category: str = ""
    domain: str = ""
    self_rating: float | None = None
    manager_rating: float | None = None
    assessment_score: float | None = None
    quiz_attempts: int = 0
    note: str = ""
    verified_effective_proficiency: float | None = None
    verification_badges: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class VerificationUpdate(BaseModel):
    employee_id: int = Field(gt=0)
    skill_id: str = Field(min_length=1, max_length=80)
    self_rating: float | None = Field(default=None, ge=1, le=5)
    manager_rating: float | None = Field(default=None, ge=1, le=5)
    assessment_score: float | None = Field(default=None, ge=0, le=100)
    note: str = Field(default="", max_length=400)


class QuizQuestionOut(BaseModel):
    id: str
    prompt: str
    options: list[str]
    answer_index: int
    explanation: str = ""


class SkillQuizOut(BaseModel):
    skill_id: str
    skill_name: str
    category: str
    domain: str
    pass_score: int = 60
    questions: list[QuizQuestionOut]


class QuizSubmitRequest(BaseModel):
    employee_id: int = Field(gt=0)
    skill_id: str = Field(min_length=1, max_length=80)
    answers: list[int]
    self_rating: float | None = Field(default=None, ge=1, le=5)


class QuizResultOut(BaseModel):
    skill_id: str
    skill_name: str
    correct: int
    total: int
    score: int
    passed: bool
    verification: VerificationOut


class CourseFeedbackRequest(BaseModel):
    employee_id: int = Field(gt=0)
    status: Literal["enrolled", "completed"] = "enrolled"
    rating: float | None = Field(default=None, ge=1, le=5)
    skill_boost: dict[str, float] = Field(default_factory=dict)


class CourseInteractionOut(BaseModel):
    id: int | None = None
    employee_id: int
    course_id: int
    course_code: str = ""
    course_title: str = ""
    status: str = "enrolled"
    rating: float | None = None
    skill_boost: dict[str, float] = Field(default_factory=dict)
    updated_at: datetime | None = None


class ClusterAssignmentOut(BaseModel):
    employee_id: int
    employee_code: str
    employee_name: str
    cluster_id: int
    cluster_label: str
    readiness_pct: float
    features: dict[str, float] = Field(default_factory=dict)


class ClustersOut(BaseModel):
    n_employees: int
    k: int
    silhouette_score: float
    elbow: list[dict[str, float]] = Field(default_factory=list)
    clusters: list[dict[str, Any]] = Field(default_factory=list)
    assignments: list[ClusterAssignmentOut] = Field(default_factory=list)
    feature_names: list[str] = Field(default_factory=list)
    explanation: str = ""


class CareerPathRequest(BaseModel):
    employee_id: int = Field(gt=0)
    course_ids: list[int] = Field(default_factory=list, max_length=20)
    weekly_study_hours: float | None = Field(default=None, ge=0, le=60)


class CareerPathOut(BaseModel):
    employee_id: int
    employee_name: str
    current_cluster: str = ""
    projected_cluster: str = ""
    simulated_courses: list[dict[str, Any]] = Field(default_factory=list)
    weekly_study_hours: float = 4.0
    best_fit_role: dict[str, Any] | None = None
    roles: list[dict[str, Any]] = Field(default_factory=list)


class TeamAnalyticsOut(BaseModel):
    department: str
    team_size: int
    critical_skills: list[dict[str, Any]] = Field(default_factory=list)
    members: list[dict[str, Any]] = Field(default_factory=list)
    spofs: list[dict[str, Any]] = Field(default_factory=list)
    generated_at: str = ""


class EndorsementRequest(BaseModel):
    manager_rating: float = Field(ge=1, le=5)
    note: str = Field(default="", max_length=400)


class WorkforceAnalyticsOut(BaseModel):
    total_employees: int = 0
    total_departments: int = 0
    total_roles: int = 0
    avg_experience: float = 0.0
    avg_readiness: float = 0.0
    readiness_evaluated: int = 0
    verified_skills: int = 0
    total_skill_holdings: int = 0
    by_department: list[dict[str, Any]] = Field(default_factory=list)
    by_current_role: list[dict[str, Any]] = Field(default_factory=list)
    experience_bands: list[dict[str, Any]] = Field(default_factory=list)
    readiness_bands: list[dict[str, Any]] = Field(default_factory=list)
    top_skills: list[dict[str, Any]] = Field(default_factory=list)
    top_domains: list[dict[str, Any]] = Field(default_factory=list)
    generated_at: str = ""


class BuildVsHireOut(BaseModel):
    role: dict[str, Any] | None = None
    roles: list[dict[str, Any]] = Field(default_factory=list)
    threshold_pct: float = 70.0
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    recommendation: str = ""
    reason: str = ""
    generated_at: str = ""


class AuditLogOut(BaseModel):
    id: int
    actor_id: int | None = None
    actor_name: str = ""
    actor_role: str = ""
    action: str
    resource_type: str = ""
    resource_id: str = ""
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class RoleFitOut(BaseModel):
    role_id: int
    role_code: str
    role_title: str
    department: str = ""
    seniority_level: str = ""
    fit_score: float
    fit_label: str
    readiness_pct: float
    coverage_pct: float
    semantic_similarity: float
    seniority_fit_pct: float
    preferred_match_pct: float
    matched_count: int
    required_count: int
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    preferred_matches: list[str] = Field(default_factory=list)
    gap_count: int = 0
    estimated_upskilling_hours: int = 0
    estimated_weeks: int = 0
    title_alignment: Literal["exact", "related", "none"] = "none"
    is_current_role: bool = False
    reason: str = ""
    reasons: list[str] = Field(default_factory=list)


class JobMatchOut(BaseModel):
    employee_id: int
    employee_name: str
    current_role: str = ""
    years_experience: float = 0.0
    resume_used: bool = False
    resume_source: str | None = None
    profile_skills_found: int = 0
    resume_skills_found: int = 0
    total_skills_used: int = 0
    top_domains: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    best_fit_role: RoleFitOut | None = None
    recommendations: list[RoleFitOut] = Field(default_factory=list)
    generated_at: str = ""
