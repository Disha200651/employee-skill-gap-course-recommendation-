const API_BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "/api";
const TOKEN_KEY = "skilllens_access_token";
const REFRESH_KEY = "skilllens_refresh_token";

let memoryToken: string | null = null;
let memoryRefreshToken: string | null = null;
let refreshPromise: Promise<boolean> | null = null;

function readStorage(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStorage(key: string, value: string | null): void {
  try {
    if (value) window.localStorage.setItem(key, value);
    else window.localStorage.removeItem(key);
  } catch {
    // Storage can be blocked; the in-memory token still works for this tab.
  }
}

export function getToken(): string | null {
  if (memoryToken) return memoryToken;
  memoryToken = readStorage(TOKEN_KEY);
  return memoryToken;
}

export function getRefreshToken(): string | null {
  if (memoryRefreshToken) return memoryRefreshToken;
  memoryRefreshToken = readStorage(REFRESH_KEY);
  return memoryRefreshToken;
}

export function setTokens(accessToken: string | null, refreshToken: string | null): void {
  memoryToken = accessToken;
  memoryRefreshToken = refreshToken;
  writeStorage(TOKEN_KEY, accessToken);
  writeStorage(REFRESH_KEY, refreshToken);
}

export function storeSession(auth: AuthResponse): void {
  setTokens(auth.access_token, auth.refresh_token);
}

export function clearSession(): void {
  setTokens(null, null);
}

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function formatDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail.map((item) => {
      if (item && typeof item === "object") {
        const record = item as { loc?: unknown[]; msg?: string };
        const location = Array.isArray(record.loc)
          ? record.loc.filter((part) => part !== "body").join(".")
          : "";
        const message = record.msg ?? "Invalid value";
        return location ? `${location}: ${message}` : message;
      }
      return String(item);
    });
    return messages.slice(0, 3).join(" · ");
  }
  if (detail && typeof detail === "object") {
    const record = detail as { message?: unknown; missing_columns?: unknown };
    if (typeof record.message === "string") return record.message;
    if (Array.isArray(record.missing_columns)) {
      return `Missing columns: ${record.missing_columns.join(", ")}`;
    }
    try {
      return JSON.stringify(detail);
    } catch {
      return "Request failed";
    }
  }
  return "";
}

export function getErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}

async function refreshSession(): Promise<boolean> {
  const refreshToken = getRefreshToken();
  if (!refreshToken) return false;
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const response = await fetch(`${API_BASE}/auth/refresh`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
        if (!response.ok) return false;
        const data = (await response.json()) as Partial<AuthResponse>;
        if (!data.access_token || !data.refresh_token) return false;
        setTokens(data.access_token, data.refresh_token);
        return true;
      } catch {
        return false;
      } finally {
        refreshPromise = null;
      }
    })();
  }
  return refreshPromise;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  auth?: boolean;
}

async function request<T>(path: string, options: RequestOptions = {}, retried = false): Promise<T> {
  const { method = "GET", body, auth = true } = options;
  const headers: Record<string, string> = {};
  const token = getToken();
  if (auth && token) headers.Authorization = `Bearer ${token}`;

  let requestBody: BodyInit | undefined;
  if (body instanceof FormData) {
    requestBody = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    requestBody = JSON.stringify(body);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { method, headers, body: requestBody });
  } catch {
    throw new ApiError(0, "Cannot reach the API server. Check that the backend is running.", null);
  }

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    const detail =
      data && typeof data === "object" && "detail" in data
        ? (data as { detail: unknown }).detail
        : data;
    const isAuthAttempt = path === "/auth/login" || path === "/auth/register";
    if (response.status === 401 && auth && !isAuthAttempt) {
      if (!retried && (await refreshSession())) {
        return request<T>(path, options, true);
      }
      clearSession();
      window.dispatchEvent(new Event("skilllens:unauthorized"));
    }
    const message = formatDetail(detail) || `Request failed (${response.status})`;
    throw new ApiError(response.status, message, detail);
  }

  return data as T;
}

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------
export type UserRole = "employee" | "manager" | "hr_manager";

export interface User {
  id: number;
  name: string;
  email: string;
  role: UserRole;
  employee_id: number | null;
  employee_code: string | null;
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: User;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface RegisterPayload {
  name: string;
  email: string;
  password: string;
}

export interface SkillProficiency {
  skill_id: string;
  name: string;
  category: string;
  domain?: string | null;
  proficiency: number;
  normalized_proficiency: number;
  proficiency_level: string;
  raw?: string | null;
  match_method?: string | null;
  match_score?: number | null;
  base_proficiency?: number | null;
  effective_proficiency?: number | null;
  verified_effective_proficiency?: number | null;
  calibration_delta?: number | null;
  evidence_score?: number | null;
  manager_rating?: number | null;
  assessment_score?: number | null;
  verification_badges?: string[];
}

export interface TaxonomySkill {
  id: string;
  name: string;
  category: string;
  domain?: string | null;
  prerequisite_skill_ids?: string[];
  aliases?: string[];
  is_custom?: boolean;
}

export interface SkillCreatePayload {
  name: string;
  category: string;
  domain?: string | null;
  aliases?: string[];
}

export interface SkillTaxonomy {
  categories: string[];
  domains?: string[];
  skills: TaxonomySkill[];
}

export interface NormalizationResult {
  skills: SkillProficiency[];
  unmatched_skills: string[];
}

export interface ResumeParseResult {
  source_name: string;
  skills: SkillProficiency[];
  unmatched_skills: string[];
  years_experience: number | null;
  qualifications: string[];
  warnings: string[];
  text_length: number;
}

export interface RoleRequiredSkill {
  skill_id: string;
  name: string;
  category: string;
  domain?: string | null;
  weight: number;
  target_proficiency: number;
}

export interface RolePreferredSkill {
  skill_id: string;
  name: string;
  category: string;
  domain?: string | null;
}

export interface JobRole {
  id: number;
  code: string;
  title: string;
  department: string;
  seniority_level: string;
  summary: string;
  required_skills: RoleRequiredSkill[];
  preferred_skills: RolePreferredSkill[];
}

export interface Course {
  id: number;
  code: string;
  title: string;
  provider: string;
  level: string;
  duration_hours: number;
  target_skills: string[];
  skill_tags: string[];
  syllabus_keywords: string[];
  description: string;
  rating: number;
  url: string | null;
}

export interface Employee {
  id: number;
  code: string;
  name: string;
  email: string;
  current_role: string;
  department: string;
  years_experience: number;
  qualifications: string;
  raw_skills: string;
  target_role_id: number | null;
  target_role_title: string | null;
  target_role_code: string | null;
  normalized_skills: SkillProficiency[];
  unmatched_skills: string[];
}

export interface EmployeeUpdatePayload {
  name?: string;
  email?: string;
  current_role?: string;
  department?: string;
  years_experience?: number;
  qualifications?: string;
  raw_skills?: string;
  target_role_id?: number | null;
}

export interface RoleSkillInput {
  skill: string;
  weight: number;
  target_proficiency: number;
}

export interface RoleCreatePayload {
  code?: string;
  title: string;
  department: string;
  seniority_level: string;
  summary: string;
  required_skills: RoleSkillInput[];
  preferred_skills: string[];
}

export interface CourseCreatePayload {
  code?: string;
  title: string;
  provider: string;
  level: string;
  duration_hours: number;
  target_skills: string[];
  skill_tags: string[];
  syllabus_keywords: string[];
  description: string;
  rating: number;
  url?: string | null;
}

export interface QuestionnaireOption {
  id: string;
  label: string;
  value: number;
}

export interface RoleQuestion {
  id: string;
  prompt: string;
  skill_ids: string[];
  skill_names: string[];
  options: QuestionnaireOption[];
}

export interface WeeklyHoursOption {
  id: string;
  label: string;
  hours: number;
}

export interface RoleQuestionnaire {
  role_id: number | null;
  role_code: string;
  role_title: string;
  questions: RoleQuestion[];
  weekly_hours_options: WeeklyHoursOption[];
  answers: Record<string, string>;
  weekly_study_hours: number | null;
}

export interface QuestionnaireSubmitPayload {
  employee_id: number;
  role_id: number;
  answers: Record<string, string>;
  weekly_study_hours?: number | null;
}

export interface MatchedSkill {
  skill_id: string;
  name: string;
  category: string;
  weight: number;
  proficiency: number;
  proficiency_level: string;
  normalized_proficiency: number;
  target_proficiency: number;
  demand_tier: string;
  demand_tier_label: string;
  trend_momentum: string;
  trend_momentum_label: string;
  demand_pct: number;
  trend_note: string;
  is_high_priority_trend: boolean;
  trend_multiplier: number;
  trend_priority_score: number;
  base_proficiency: number;
  effective_proficiency: number;
  verified_effective_proficiency?: number;
  calibration_delta: number;
  manager_rating?: number | null;
  assessment_score?: number | null;
  verification_badges?: string[];
}

export interface GapSkill {
  skill_id: string;
  name: string;
  category: string;
  domain?: string | null;
  weight: number;
  target_proficiency: number;
  current_proficiency: number;
  gap_type: "missing" | "proficiency";
  gap_levels: number;
  priority_score: number;
  demand_tier: string;
  demand_tier_label: string;
  trend_momentum: string;
  trend_momentum_label: string;
  demand_pct: number;
  trend_note: string;
  is_high_priority_trend: boolean;
  trend_multiplier: number;
  trend_priority_score: number;
  base_proficiency: number;
  effective_proficiency: number;
  verified_effective_proficiency?: number;
  calibration_delta: number;
  manager_rating?: number | null;
  assessment_score?: number | null;
  verification_badges?: string[];
  urgency_score: number;
  urgency: string;
  is_trending: boolean;
  estimated_hours: number;
  learning_phase: string;
}

export interface AddressedGapDetail {
  skill_id: string;
  name: string;
  weight: number;
  gap_type: string;
  demand_tier?: string;
  trend_momentum?: string;
}

export interface Recommendation {
  course_id: number | null;
  code: string;
  title: string;
  provider: string;
  level: string;
  duration_hours: number;
  rating: number;
  url: string | null;
  target_skills: string[];
  addressed_skills: string[];
  addressed_gap_skills: string[];
  addressed_gap_details: AddressedGapDetail[];
  gap_overlap_score: number;
  cosine_similarity: number;
  trend_priority_score: number;
  level_alignment: number;
  time_fit_score: number;
  difficulty_time_fit: number;
  match_score: number;
  relevance_score: number;
  trend_match: boolean;
  trend_badge: string | null;
  match_reason: string;
  explanation: string;
  collaborative_score: number;
  peer_rating: number | null;
  peer_count: number;
  recommendation_mode: string;
  domain_conflict_penalty: number;
  primary_domain: string;
}

export interface GapStats {
  total_required: number;
  matched_count: number;
  gap_count: number;
  missing_count: number;
  below_target_count: number;
}

export interface PacingInfo {
  key: "unset" | "light" | "steady" | "focused" | "intensive" | string;
  label: string;
  hours_per_week: number | null;
  default_hours: number;
  advice: string;
}

export interface CalibrationInfo {
  applied: boolean;
  answered_count: number;
  total_questions: number;
  practice_index: number | null;
  answers: Record<string, string>;
  weekly_study_hours: number | null;
  pacing: PacingInfo;
  partial_credit: { skill_id: string; name: string; effective_proficiency: number; evidence_score: number }[];
  theory_discounts: {
    skill_id: string;
    name: string;
    base_proficiency: number;
    effective_proficiency: number;
    calibration_delta: number;
  }[];
  answers_source?: string;
  weekly_hours_source?: string;
}

export interface TrendSkill {
  skill_id: string;
  name: string;
  category: string;
  is_required: boolean;
  weight: number;
  target_proficiency: number;
  demand_tier: "core" | "rising" | "nice" | string;
  demand_tier_label: string;
  trend_momentum: "high_growth" | "steady" | "foundational" | string;
  trend_momentum_label: string;
  demand_pct: number;
  note: string;
  current_proficiency: number;
  status: "gap" | "matched" | "present" | "not_started" | string;
  is_gap: boolean;
  urgency: string;
  urgency_score: number;
  gap_type: string | null;
}

export interface TrendGap {
  skill_id: string;
  name: string;
  demand_tier: string;
  demand_tier_label: string;
  trend_momentum: string;
  trend_momentum_label: string;
  urgency: string;
  urgency_score: number;
  note: string;
}

export interface RoleTrends {
  role_id: number | null;
  role_code: string;
  role_title: string;
  outlook: string;
  market_growth_pct: number;
  metadata_version: string;
  updated: string;
  skills: TrendSkill[];
  high_priority_trend_gaps: TrendGap[];
  tier_counts: Record<string, number>;
  momentum_counts: Record<string, number>;
}

export interface LearningPathItem {
  order: number;
  skill_id: string;
  name: string;
  phase: string;
  urgency: string;
  urgency_score: number;
  demand_tier: string;
  demand_tier_label: string;
  trend_momentum: string;
  trend_momentum_label: string;
  estimated_hours: number;
  estimated_weeks: number;
  cumulative_weeks: number;
  weekly_hours_basis: number;
  prerequisite_skill_ids: string[];
  milestone: string;
}

export interface PacedPlanItem {
  order: number;
  skill_id: string;
  skill_name: string;
  course_id: number | null;
  course_code: string;
  title: string;
  provider: string;
  duration_hours: number;
  estimated_weeks: number;
  week_start: number;
  week_end: number;
  milestone: string;
  match_score: number;
  recommendation_mode: string;
}

export interface CourseInteraction {
  id: number | null;
  employee_id: number;
  course_id: number;
  course_code: string;
  course_title: string;
  status: "enrolled" | "completed" | string;
  rating: number | null;
  skill_boost: Record<string, number>;
  updated_at?: string | null;
}

export interface GapAnalysis {
  analysis_id: number | null;
  employee_id: number;
  employee_code: string;
  employee_name: string;
  target_role_id: number;
  target_role_code: string;
  target_role_title: string;
  readiness_pct: number;
  gap_score: number;
  skill_gap_score?: number;
  weighted_coverage: number;
  cosine_similarity: number;
  matched_skills: MatchedSkill[];
  gap_skills: GapSkill[];
  preferred_matches: string[];
  normalized_skills: SkillProficiency[];
  unmatched_skills: string[];
  stats: GapStats;
  calibration: CalibrationInfo;
  trends: RoleTrends;
  high_priority_trend_gaps: TrendGap[];
  trending_gap_count: number;
  learning_path: LearningPathItem[];
  paced_course_plan?: PacedPlanItem[];
  interactions?: CourseInteraction[];
  recommendations: Recommendation[];
}

export interface GapComputePayload {
  employee_id: number;
  target_role_id?: number | null;
  top_k?: number;
  persist?: boolean;
  answers?: Record<string, string> | null;
  weekly_study_hours?: number | null;
}

export interface ImportErrorItem {
  row: number;
  field?: string | null;
  message: string;
}

export interface ImportResult {
  dataset_type: string;
  filename: string;
  rows_total: number;
  created: number;
  updated: number;
  skipped: number;
  errors: ImportErrorItem[];
  message: string;
}

export interface EvaluationCase {
  employee_id: string;
  employee_name: string;
  target_role: string;
  target_role_title: string;
  relevant_courses: string[];
  recommended_courses: string[];
  readiness_pct: number;
  gap_count: number;
  reciprocal_rank: number;
  hits_at_3: number;
  hits_at_5: number;
  precision_at_3: number;
  precision_at_5: number;
  recall_at_3: number;
  recall_at_5: number;
}

export interface ModelMetrics {
  cases_count: number;
  precision_at_3: number;
  precision_at_5: number;
  recall_at_3?: number;
  recall_at_5: number;
  ndcg_at_5: number;
  mrr: number;
  [key: string]: number | undefined;
}

export interface EvaluationMetrics {
  generated_at: string;
  benchmark_version: string;
  k_values: number[];
  cases_count: number;
  precision_at_3: number;
  precision_at_5: number;
  recall_at_3: number;
  recall_at_5: number;
  mrr: number;
  ndcg_at_5?: number;
  comparison?: {
    hybrid: ModelMetrics;
    content_only: ModelMetrics;
    most_popular: ModelMetrics;
  };
  cases: EvaluationCase[];
}

// ---------------------------------------------------------------------------
// Advanced features: verification, clusters, simulator, team, governance
// ---------------------------------------------------------------------------
export interface SkillVerification {
  employee_id: number;
  skill_id: string;
  skill_name: string;
  category: string;
  domain: string;
  self_rating: number | null;
  manager_rating: number | null;
  assessment_score: number | null;
  quiz_attempts: number;
  note: string;
  verified_effective_proficiency: number | null;
  verification_badges: string[];
  updated_at?: string | null;
}

export interface VerificationUpdatePayload {
  employee_id: number;
  skill_id: string;
  self_rating?: number | null;
  manager_rating?: number | null;
  assessment_score?: number | null;
  note?: string;
}

export interface QuizQuestion {
  id: string;
  prompt: string;
  options: string[];
  answer_index: number;
  explanation: string;
}

export interface SkillQuiz {
  skill_id: string;
  skill_name: string;
  category: string;
  domain: string;
  pass_score: number;
  questions: QuizQuestion[];
}

export interface QuizResult {
  skill_id: string;
  skill_name: string;
  correct: number;
  total: number;
  score: number;
  passed: boolean;
  verification: SkillVerification;
}

export interface CourseFeedbackPayload {
  employee_id: number;
  status: "enrolled" | "completed";
  rating?: number | null;
  skill_boost?: Record<string, number>;
}

export interface ClusterAssignment {
  employee_id: number;
  employee_code: string;
  employee_name: string;
  cluster_id: number;
  cluster_label: string;
  readiness_pct: number;
  features: Record<string, number>;
}

export interface ClustersResult {
  n_employees: number;
  k: number;
  silhouette_score: number;
  elbow: { k: number; inertia: number; silhouette: number }[];
  clusters: {
    cluster_id: number;
    label: string;
    size: number;
    centroid_profile: Record<string, number>;
    top_domains: { domain: string; avg_proficiency: number }[];
  }[];
  assignments: ClusterAssignment[];
  feature_names: string[];
  explanation: string;
}

export interface SimulatedRoleRow {
  role_id: number;
  role_code: string;
  role_title: string;
  department: string;
  readiness_pct: number;
  projected_readiness_pct: number;
  readiness_delta: number;
  missing_core_skills: string[];
  gap_count: number;
  estimated_upskilling_hours: number;
  estimated_weeks: number;
  target_cluster: string;
  cluster_shift: string;
  top_gap: string | null;
}

export interface CareerPathResult {
  employee_id: number;
  employee_name: string;
  current_cluster: string;
  projected_cluster: string;
  simulated_courses: { course_id: number; code: string; title: string; duration_hours: number; target_skills: string[] }[];
  weekly_study_hours: number;
  best_fit_role: SimulatedRoleRow | null;
  roles: SimulatedRoleRow[];
}

export interface RoleFitRecommendation {
  role_id: number;
  role_code: string;
  role_title: string;
  department: string;
  seniority_level: string;
  fit_score: number;
  fit_label: string;
  readiness_pct: number;
  coverage_pct: number;
  semantic_similarity: number;
  seniority_fit_pct: number;
  preferred_match_pct: number;
  matched_count: number;
  required_count: number;
  matched_skills: string[];
  missing_skills: string[];
  preferred_matches: string[];
  gap_count: number;
  estimated_upskilling_hours: number;
  estimated_weeks: number;
  title_alignment: "exact" | "related" | "none";
  is_current_role: boolean;
  reason: string;
  reasons: string[];
}

export interface JobMatchResult {
  employee_id: number;
  employee_name: string;
  current_role: string;
  years_experience: number;
  resume_used: boolean;
  resume_source: string | null;
  profile_skills_found: number;
  resume_skills_found: number;
  total_skills_used: number;
  top_domains: { domain: string; skill_count: number; avg_proficiency: number }[];
  warnings: string[];
  best_fit_role: RoleFitRecommendation | null;
  recommendations: RoleFitRecommendation[];
  generated_at: string;
}

export interface JobMatchInput {
  employee_id?: number;
  top_k?: number;
  file?: File | null;
  text?: string;
  current_role?: string;
  department?: string;
  years_experience?: number | null;
  qualifications?: string;
  raw_skills?: string;
}

export interface TeamMemberSkill {
  skill_id: string;
  name: string;
  domain: string;
  proficiency: number;
  effective_proficiency: number;
  manager_rating: number | null;
  assessment_score: number | null;
  verification_badges: string[];
}

export interface TeamMember {
  employee_id: number;
  code: string;
  name: string;
  email: string;
  current_role: string;
  department: string;
  target_role_title: string | null;
  years_experience: number;
  readiness_pct: number | null;
  skills: Record<string, TeamMemberSkill>;
}

export interface TeamAnalytics {
  department: string;
  team_size: number;
  critical_skills: {
    skill_id: string;
    name: string;
    category: string;
    domain: string;
    criticality: number;
    target_proficiency: number;
    required_by: number;
    holders_count?: number;
    coverage_gap?: boolean;
  }[];
  members: TeamMember[];
  spofs: { skill_id: string; name: string; domain: string; holders: number; threshold: number; severity: string; holders_names: string[]; message: string }[];
  generated_at: string;
}

export interface BuildVsHireCandidate {
  employee_id: number;
  code: string;
  name: string;
  current_role: string;
  department: string;
  years_experience: number;
  readiness_pct: number;
  gap_score: number;
  gap_count: number;
  missing_core_skills: string[];
  top_gap: string | null;
  estimated_upskilling_hours: number;
  estimated_weeks: number;
}

export interface BuildVsHireResult {
  role: { id: number; code: string; title: string; department: string; seniority_level: string } | null;
  roles: { id: number; code: string; title: string; department: string }[];
  threshold_pct: number;
  candidates: BuildVsHireCandidate[];
  recommendation: string;
  reason: string;
  generated_at: string;
}

export interface WorkforceAnalytics {
  total_employees: number;
  total_departments: number;
  total_roles: number;
  avg_experience: number;
  avg_readiness: number;
  readiness_evaluated: number;
  verified_skills: number;
  total_skill_holdings: number;
  by_department: {
    department: string;
    employees: number;
    avg_experience: number;
    avg_readiness: number | null;
  }[];
  by_current_role: { role: string; count: number }[];
  experience_bands: { band: string; count: number }[];
  readiness_bands: { band: string; count: number }[];
  top_skills: {
    skill_id: string;
    name: string;
    domain: string | null;
    employee_count: number;
    avg_proficiency: number;
  }[];
  top_domains: { domain: string; holdings: number }[];
  generated_at: string;
}

export interface AuditLogEntry {
  id: number;
  actor_id: number | null;
  actor_name: string;
  actor_role: string;
  action: string;
  resource_type: string;
  resource_id: string;
  details: Record<string, unknown>;
  created_at: string | null;
}

// ---------------------------------------------------------------------------
// API methods
// ---------------------------------------------------------------------------
export const api = {
  register: (payload: RegisterPayload) =>
    request<AuthResponse>("/auth/register", { method: "POST", body: payload, auth: false }),
  login: (payload: LoginPayload) =>
    request<AuthResponse>("/auth/login", { method: "POST", body: payload, auth: false }),
  me: () => request<User>("/auth/me"),
  logout: () => request<{ message: string }>("/auth/logout", { method: "POST" }),

  listEmployees: () => request<Employee[]>("/employees"),
  getEmployee: (employeeId: number) => request<Employee>(`/employees/${employeeId}`),
  updateEmployee: (employeeId: number, payload: EmployeeUpdatePayload) =>
    request<Employee>(`/employees/${employeeId}`, { method: "PUT", body: payload }),

  listRoles: () => request<JobRole[]>("/roles"),
  createRole: (payload: RoleCreatePayload) =>
    request<JobRole>("/roles", { method: "POST", body: payload }),

  getRoleQuestionnaire: (roleId: number, employeeId?: number | null) => {
    const query = employeeId ? `?employee_id=${employeeId}` : "";
    return request<RoleQuestionnaire>(`/roles/${roleId}/questionnaire${query}`);
  },
  saveQuestionnaire: (payload: QuestionnaireSubmitPayload) =>
    request<RoleQuestionnaire>("/roles/questionnaire", { method: "POST", body: payload }),

  listCourses: () => request<Course[]>("/courses"),
  createCourse: (payload: CourseCreatePayload) =>
    request<Course>("/courses", { method: "POST", body: payload }),

  getSkillTaxonomy: () => request<SkillTaxonomy>("/skills/taxonomy"),
  createSkill: (payload: SkillCreatePayload) =>
    request<TaxonomySkill>("/skills", { method: "POST", body: payload }),
  normalizeSkills: (raw_skills: string) =>
    request<NormalizationResult>("/skills/normalize", { method: "POST", body: { raw_skills } }),

  parseResume: (input: { file?: File | null; text?: string }) => {
    const form = new FormData();
    if (input.file) form.append("file", input.file);
    if (input.text) form.append("text", input.text);
    return request<ResumeParseResult>("/resume/parse", { method: "POST", body: form });
  },

  recommendRoles: (input: JobMatchInput) => {
    const form = new FormData();
    if (input.employee_id) form.append("employee_id", String(input.employee_id));
    if (input.top_k) form.append("top_k", String(input.top_k));
    if (input.file) form.append("file", input.file);
    if (input.text) form.append("text", input.text);
    if (input.current_role !== undefined) form.append("current_role", input.current_role);
    if (input.department !== undefined) form.append("department", input.department);
    if (input.years_experience !== undefined && input.years_experience !== null) {
      form.append("years_experience", String(input.years_experience));
    }
    if (input.qualifications !== undefined) form.append("qualifications", input.qualifications);
    if (input.raw_skills !== undefined) form.append("raw_skills", input.raw_skills);
    return request<JobMatchResult>("/job-match/recommend", { method: "POST", body: form });
  },

  getRoleTrends: (roleId: number, employeeId?: number | null) => {
    const query = employeeId ? `?employee_id=${employeeId}` : "";
    return request<RoleTrends>(`/trends/roles/${roleId}${query}`);
  },

  computeGap: (payload: GapComputePayload) =>
    request<GapAnalysis>("/gap-analysis/compute", { method: "POST", body: payload }),

  listVerifications: (employeeId: number) =>
    request<SkillVerification[]>(`/skills/verifications?employee_id=${employeeId}`),
  upsertVerification: (payload: VerificationUpdatePayload) =>
    request<SkillVerification>("/skills/verifications", { method: "POST", body: payload }),
  getSkillQuiz: (skillId: string) =>
    request<SkillQuiz>(`/skills/${encodeURIComponent(skillId)}/quiz`),
  submitSkillQuiz: (skillId: string, payload: { employee_id: number; skill_id: string; answers: number[]; self_rating?: number | null }) =>
    request<QuizResult>(`/skills/${encodeURIComponent(skillId)}/quiz/submit`, { method: "POST", body: payload }),

  listCourseInteractions: (employeeId: number) =>
    request<CourseInteraction[]>(`/courses/interactions?employee_id=${employeeId}`),
  submitCourseFeedback: (courseId: number, payload: CourseFeedbackPayload) =>
    request<CourseInteraction>(`/courses/${courseId}/feedback`, { method: "POST", body: payload }),

  getClusters: () => request<ClustersResult>("/ml/clusters"),
  simulateCareerPath: (payload: { employee_id: number; course_ids?: number[]; weekly_study_hours?: number | null }) =>
    request<CareerPathResult>("/simulator/career-path", { method: "POST", body: payload }),

  getTeamAnalytics: (department?: string) => {
    const query = department ? `?department=${encodeURIComponent(department)}` : "";
    return request<TeamAnalytics>(`/manager/team-analytics${query}`);
  },
  endorseSkill: (employeeId: number, skillId: string, managerRating: number, note = "") =>
    request<SkillVerification>(`/manager/employees/${employeeId}/skills/${encodeURIComponent(skillId)}`, {
      method: "PUT",
      body: { manager_rating: managerRating, note },
    }),

  getBuildVsHire: (roleId?: number | null, thresholdPct = 70) => {
    const params = new URLSearchParams();
    if (roleId) params.set("role_id", String(roleId));
    params.set("threshold_pct", String(thresholdPct));
    return request<BuildVsHireResult>(`/hr/build-vs-hire?${params.toString()}`);
  },
  getWorkforceAnalytics: () => request<WorkforceAnalytics>("/hr/workforce-analytics"),
  getAuditLogs: (limit = 50) => request<AuditLogEntry[]>(`/admin/audit-logs?limit=${limit}`),

  importDataset: (datasetType: string, file: File, upsert: boolean) => {
    const form = new FormData();
    form.append("dataset_type", datasetType);
    form.append("upsert", String(upsert));
    form.append("file", file);
    return request<ImportResult>("/datasets/import", { method: "POST", body: form });
  },

  evaluationMetrics: () => request<EvaluationMetrics>("/evaluation/metrics"),
};
