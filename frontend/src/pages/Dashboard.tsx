import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  getErrorMessage,
  type ClustersResult,
  type CourseInteraction,
  type Employee,
  type GapAnalysis,
  type JobMatchResult,
  type JobRole,
  type RoleFitRecommendation,
  type QuizResult,
  type Recommendation,
  type RoleQuestionnaire,
  type User,
} from "../api/client";
import CareerSimulator from "../components/CareerSimulator";
import CourseCard, { type CourseFeedbackDraft } from "../components/CourseCard";
import {
  DashboardSkeleton,
  EmptyState,
  ErrorBanner,
  Spinner,
  SuccessBanner,
} from "../components/Feedback";
import GapCharts from "../components/GapCharts";
import JobFitPanel from "../components/JobFitPanel";
import RoleQuestions from "../components/RoleQuestions";
import SkillQuizModal from "../components/SkillQuizModal";
import TrendPanel from "../components/TrendPanel";

type RecFilter = "all" | "trend" | "quick" | "multi";

export default function Dashboard({ user }: { user: User }) {
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [roles, setRoles] = useState<JobRole[]>([]);
  const [employeeId, setEmployeeId] = useState<number | "">("");
  const [roleId, setRoleId] = useState<number | "">("");
  const [analysis, setAnalysis] = useState<GapAnalysis | null>(null);
  const [questionnaire, setQuestionnaire] = useState<RoleQuestionnaire | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [weeklyHours, setWeeklyHours] = useState<number | null>(null);
  const [questionLoading, setQuestionLoading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [computing, setComputing] = useState(false);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [recFilter, setRecFilter] = useState<RecFilter>("all");
  const [clusters, setClusters] = useState<ClustersResult | null>(null);
  const [jobMatch, setJobMatch] = useState<JobMatchResult | null>(null);
  const [matchLoading, setMatchLoading] = useState(false);
  const [quizTarget, setQuizTarget] = useState<{ skillId: string; skillName: string } | null>(null);
  const [notice, setNotice] = useState("");
  const [feedbackBusyId, setFeedbackBusyId] = useState<number | null>(null);
  const requestSeq = useRef(0);
  const contextSeq = useRef(0);
  const matchSeq = useRef(0);

  const refreshClusters = useCallback(async () => {
    try {
      setClusters(await api.getClusters());
    } catch {
      // Archetype badge is optional; the dashboard still renders without it.
    }
  }, []);

  useEffect(() => {
    void refreshClusters();
  }, [refreshClusters, reloadKey]);

  const refreshJobMatch = useCallback(async (empId: number) => {
    const seq = ++matchSeq.current;
    setMatchLoading(true);
    try {
      const result = await api.recommendRoles({ employee_id: empId, top_k: 5 });
      if (seq === matchSeq.current) setJobMatch(result);
    } catch {
      // Job fit is optional; the dashboard still renders if this call fails.
      if (seq === matchSeq.current) setJobMatch(null);
    } finally {
      if (seq === matchSeq.current) setMatchLoading(false);
    }
  }, []);

  useEffect(() => {
    if (employeeId === "") {
      matchSeq.current += 1;
      setJobMatch(null);
      setMatchLoading(false);
      return;
    }
    void refreshJobMatch(Number(employeeId));
  }, [employeeId, reloadKey, refreshJobMatch]);

  const runAnalysis = useCallback(
    async (
      empId: number,
      targetRoleId: number,
      nextAnswers: Record<string, string>,
      nextWeeklyHours: number | null,
      soft: boolean,
    ) => {
      const seq = ++requestSeq.current;
      setComputing(true);
      setError("");
      if (!soft) {
        setLoading(true);
        setAnalysis(null);
      }
      try {
        const result = await api.computeGap({
          employee_id: empId,
          target_role_id: targetRoleId,
          top_k: 12,
          persist: true,
          answers: nextAnswers,
          weekly_study_hours: nextWeeklyHours,
        });
        if (seq === requestSeq.current) setAnalysis(result);
      } catch (err) {
        if (seq !== requestSeq.current) return;
        setError(getErrorMessage(err));
        if (!soft) setAnalysis(null);
      } finally {
        if (seq === requestSeq.current) {
          setComputing(false);
          setLoading(false);
        }
      }
    },
    [],
  );

  const loadContext = useCallback(
    async (empId: number, targetRoleId: number) => {
      const ctx = ++contextSeq.current;
      requestSeq.current += 1;
      setLoading(true);
      setComputing(false);
      setQuestionLoading(true);
      setQuestionnaire(null);
      setAnswers({});
      setWeeklyHours(null);
      setAnalysis(null);
      setError("");
      setRecFilter("all");
      try {
        const loadedQuestionnaire = await api.getRoleQuestionnaire(targetRoleId, empId);
        if (ctx !== contextSeq.current) return;
        setQuestionnaire(loadedQuestionnaire);
        const savedAnswers = loadedQuestionnaire.answers ?? {};
        const savedWeekly = loadedQuestionnaire.weekly_study_hours ?? null;
        setAnswers(savedAnswers);
        setWeeklyHours(savedWeekly);
        setQuestionLoading(false);
        await runAnalysis(empId, targetRoleId, savedAnswers, savedWeekly, false);
      } catch (err) {
        if (ctx !== contextSeq.current) return;
        setQuestionnaire(null);
        setQuestionLoading(false);
        setError(getErrorMessage(err));
        setAnalysis(null);
        setLoading(false);
        setComputing(false);
      }
    },
    [runAnalysis],
  );

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");

    (async () => {
      try {
        const [emps, rls] = await Promise.all([api.listEmployees(), api.listRoles()]);
        if (cancelled) return;
        setEmployees(emps);
        setRoles(rls);

        const initial =
          user.role === "employee"
            ? emps.find((item) => item.id === user.employee_id) ?? emps[0]
            : emps[0];
        if (!initial) {
          setEmployeeId("");
          setRoleId("");
          setAnalysis(null);
          setLoading(false);
          return;
        }

        const savedRoleValid =
          initial.target_role_id !== null && rls.some((role) => role.id === initial.target_role_id);
        const initialRoleId = savedRoleValid ? (initial.target_role_id as number) : rls[0]?.id;
        setEmployeeId(initial.id);
        if (initialRoleId === undefined) {
          setRoleId("");
          setAnalysis(null);
          setLoading(false);
          return;
        }
        setRoleId(initialRoleId);
        await loadContext(initial.id, initialRoleId);
      } catch (err) {
        if (!cancelled) {
          setError(getErrorMessage(err));
          setAnalysis(null);
          setLoading(false);
        }
      }
    })();

    return () => {
      cancelled = true;
      contextSeq.current += 1;
      requestSeq.current += 1;
    };
  }, [user.role, user.employee_id, reloadKey, loadContext]);

  function handleEmployeeChange(value: string) {
    const nextId = Number(value);
    const employee = employees.find((item) => item.id === nextId);
    if (!employee) return;
    setEmployeeId(nextId);
    const savedRoleValid =
      employee.target_role_id !== null && roles.some((role) => role.id === employee.target_role_id);
    const nextRoleId = savedRoleValid ? (employee.target_role_id as number) : roles[0]?.id;
    if (nextRoleId === undefined) {
      setRoleId("");
      setAnalysis(null);
      setError("No job roles are available for analysis.");
      return;
    }
    setRoleId(nextRoleId);
    void loadContext(nextId, nextRoleId);
  }

  function handleRoleChange(value: string) {
    const nextId = Number(value);
    if (!Number.isFinite(nextId)) return;
    setRoleId(nextId);
    if (employeeId !== "") void loadContext(Number(employeeId), nextId);
  }

  function handleRoleFromFit(role: RoleFitRecommendation) {
    handleRoleChange(String(role.role_id));
    setNotice(`Target role set to ${role.role_title}. Gap analysis and courses updated.`);
  }

  function handleAnswer(questionId: string, optionId: string) {
    if (employeeId === "" || roleId === "") return;
    const nextAnswers = { ...answers, [questionId]: optionId };
    setAnswers(nextAnswers);
    void runAnalysis(Number(employeeId), Number(roleId), nextAnswers, weeklyHours, true);
  }

  function handleWeeklyHours(hours: number) {
    if (employeeId === "" || roleId === "") return;
    setWeeklyHours(hours);
    void runAnalysis(Number(employeeId), Number(roleId), answers, hours, true);
  }

  async function handleQuizVerified(result: QuizResult) {
    const verified = result.verification.verified_effective_proficiency ?? "—";
    setNotice(`Quiz verified ${result.skill_name}: ${result.score}% · level ${verified}/5. Gap score updated.`);
    setQuizTarget(null);
    if (employeeId !== "" && roleId !== "") {
      await runAnalysis(Number(employeeId), Number(roleId), answers, weeklyHours, true);
      await refreshJobMatch(Number(employeeId));
    }
    await refreshClusters();
  }

  async function handleFeedback(rec: Recommendation, payload: CourseFeedbackDraft) {
    if (employeeId === "" || roleId === "" || rec.course_id === null) return;
    setFeedbackBusyId(rec.course_id);
    setError("");
    setNotice("");
    try {
      const saved = await api.submitCourseFeedback(rec.course_id, {
        employee_id: Number(employeeId),
        ...payload,
      });
      setNotice(
        `Saved ${saved.course_title}: ${saved.status}${saved.rating ? ` · ${saved.rating}★` : ""}. Recommendations re-ranked.`,
      );
      await runAnalysis(Number(employeeId), Number(roleId), answers, weeklyHours, true);
      await refreshClusters();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setFeedbackBusyId(null);
    }
  }

  function retry() {
    setError("");
    if (employeeId !== "" && roleId !== "") {
      void loadContext(Number(employeeId), Number(roleId));
    } else {
      setReloadKey((key) => key + 1);
    }
  }

  if (!analysis) {
    if (loading || computing) return <DashboardSkeleton />;

    let title = "Dashboard unavailable";
    let hint = "Retry the analysis after clearing the error.";
    if (!error) {
      if (employees.length === 0) {
        title = "No employee profiles yet";
        hint = "Add an employee or import an employees CSV.";
      } else if (roles.length === 0) {
        title = "No job roles yet";
        hint = "Add a job role in Catalog, then retry.";
      } else {
        title = "Nothing to analyze yet";
        hint = "Select an employee and a target role.";
      }
    }

    return (
      <div>
        <ErrorBanner message={error} onDismiss={() => setError("")} />
        <EmptyState
          title={title}
          hint={hint}
          action={
            <button type="button" className="btn btn-ghost btn-small" onClick={retry}>
              Retry
            </button>
          }
        />
      </div>
    );
  }

  const { stats, recommendations, calibration } = analysis;
  const statusClass =
    analysis.readiness_pct >= 85
      ? "status-ready"
      : analysis.readiness_pct >= 60
        ? "status-near"
        : "status-focus";
  const statusLabel =
    stats.gap_count === 0
      ? "Role ready"
      : `${stats.gap_count} gap${stats.gap_count === 1 ? "" : "s"} · ${analysis.readiness_pct.toFixed(0)}% ready`;

  const topScore = recommendations.length > 0 ? Math.round(recommendations[0].match_score) : null;
  const kpis = [
    {
      label: "Role readiness",
      value: `${analysis.readiness_pct.toFixed(1)}%`,
      suffix: "",
      note:
        calibration.applied && calibration.answered_count > 0
          ? `Calibrated by ${calibration.answered_count} answer${calibration.answered_count === 1 ? "" : "s"}`
          : analysis.readiness_pct >= 85
            ? "Role ready"
            : analysis.readiness_pct >= 60
              ? "Almost ready"
              : "Needs focus",
      tone: "emerald",
    },
    {
      label: "Skill gaps",
      value: `${stats.gap_count}`,
      suffix: `/ ${stats.total_required}`,
      note: `${stats.missing_count} missing · ${stats.below_target_count} below target`,
      tone: "terracotta",
    },
    {
      label: "Trending skill gaps",
      value: `${analysis.trending_gap_count}`,
      suffix: "",
      note:
        analysis.trending_gap_count > 0
          ? "High-priority demand gaps"
          : "No trending gaps",
      tone: "amber",
    },
    {
      label: "Top courses",
      value: `${recommendations.length}`,
      suffix: "",
      note: topScore !== null ? `Top match ${topScore}%` : "No gaps to close",
      tone: "amber",
    },
  ];

  const answeredCount = questionnaire
    ? questionnaire.questions.filter((question) => Boolean(answers[question.id])).length
    : 0;
  const totalQuestions = questionnaire?.questions.length ?? 0;

  const recFilters: { id: RecFilter; label: string; count: number }[] = [
    { id: "all", label: "All matches", count: recommendations.length },
    {
      id: "trend",
      label: "Trend matches",
      count: recommendations.filter((rec) => rec.trend_match).length,
    },
    {
      id: "quick",
      label: "Quick ≤ 10h",
      count: recommendations.filter((rec) => rec.duration_hours <= 10).length,
    },
    {
      id: "multi",
      label: "2+ gaps",
      count: recommendations.filter((rec) => rec.addressed_skills.length >= 2).length,
    },
  ];
  const filteredRecommendations = recommendations.filter((rec) => {
    if (recFilter === "trend") return rec.trend_match;
    if (recFilter === "quick") return rec.duration_hours <= 10;
    if (recFilter === "multi") return rec.addressed_skills.length >= 2;
    return true;
  });

  const learningPath = analysis.learning_path ?? [];
  const pacedPlan = analysis.paced_course_plan ?? [];
  const pathWeeks = learningPath.length > 0 ? learningPath[learningPath.length - 1].cumulative_weeks : 0;
  const pathBasis = learningPath.length > 0 ? learningPath[0].weekly_hours_basis : calibration.pacing.default_hours;
  const archetype = clusters?.assignments.find((item) => item.employee_id === Number(employeeId));
  const interactionMap = new Map<number, CourseInteraction>(
    (analysis.interactions ?? []).map((item) => [item.course_id, item]),
  );

  return (
    <div>
      <div className="page-head">
        <div>
          <p className="eyebrow">Overview</p>
          <h1>Skill gap dashboard</h1>
        </div>
        <div className="head-badges">
          {archetype && (
            <span className="badge badge-emerald" title={`Silhouette ${clusters?.silhouette_score.toFixed(3) ?? "—"}`}>
              Archetype · {archetype.cluster_label}
            </span>
          )}
          <span className={`status-pill ${statusClass}`}>{statusLabel}</span>
        </div>
      </div>

      <ErrorBanner message={error} onDismiss={() => setError("")} />
      <SuccessBanner message={notice} onDismiss={() => setNotice("")} />

      <div className="kpi-grid">
        {kpis.map((kpi) => (
          <article className={`card kpi-card kpi-${kpi.tone}`} key={kpi.label}>
            <span className="kpi-label">{kpi.label}</span>
            <div className="kpi-value-row">
              <span className="kpi-value">{kpi.value}</span>
              {kpi.suffix && <span className="kpi-suffix">{kpi.suffix}</span>}
            </div>
            <p className="kpi-note">{kpi.note}</p>
          </article>
        ))}
      </div>

      <div className="card selector-bar">
        <label className="field field-inline">
          <span>Employee</span>
          <select
            value={employeeId}
            onChange={(event) => handleEmployeeChange(event.target.value)}
            disabled={user.role !== "hr_manager"}
            aria-label="Select employee"
          >
            {employees.map((employee) => (
              <option value={employee.id} key={employee.id}>
                {employee.name} · {employee.code}
              </option>
            ))}
          </select>
        </label>

        <label className="field field-inline">
          <span>Target role</span>
          <select
            value={roleId}
            onChange={(event) => handleRoleChange(event.target.value)}
            aria-label="Select target role"
          >
            {roles.map((role) => (
              <option value={role.id} key={role.id}>
                {role.title} · {role.seniority_level}
              </option>
            ))}
          </select>
        </label>

        <div className="selector-actions">
          {computing && (
            <span className="inline-loading">
              <Spinner size={14} />
              Updating
            </span>
          )}
          <button
            type="button"
            className="btn btn-ghost btn-small"
            onClick={retry}
            disabled={computing}
          >
            Refresh
          </button>
        </div>
      </div>

      {employeeId !== "" && (
        <JobFitPanel
          result={jobMatch}
          loading={matchLoading}
          activeRoleId={roleId}
          onSelectRole={handleRoleFromFit}
          onRefresh={() => void refreshJobMatch(Number(employeeId))}
        />
      )}

      <section className="card questions-card dashboard-questions">
        <div className="section-head">
          <div>
            <p className="eyebrow">Role check-in</p>
            <h2>Calibrate your readiness</h2>
          </div>
          <div className="question-meta">
            {questionnaire && (
              <span className="badge badge-neutral">
                {answeredCount}/{totalQuestions} answered
              </span>
            )}
            {calibration.pacing.hours_per_week !== null && (
              <span className="badge badge-emerald">Pacing · {calibration.pacing.label}</span>
            )}
          </div>
        </div>
        <p className="field-hint">Answers and weekly study time update scores and matches live.</p>
        <RoleQuestions
          questionnaire={questionnaire}
          answers={answers}
          weeklyHours={weeklyHours}
          onAnswer={handleAnswer}
          onWeeklyHours={handleWeeklyHours}
          loading={questionLoading}
        />
      </section>

      <GapCharts analysis={analysis} />

      <TrendPanel trends={analysis.trends} />

      {learningPath.length > 0 && (
        <section className="card path-card">
          <div className="section-head">
            <div>
              <p className="eyebrow">Learning path</p>
              <h2>Paced plan to close gaps</h2>
            </div>
            <span className="badge badge-neutral">
              ~{pathWeeks} wk{pathWeeks === 1 ? "" : "s"} · {pathBasis}h/wk
            </span>
          </div>
          <div className="path-list">
            {learningPath.map((item) => (
              <div className="path-item" key={item.skill_id}>
                <span className="path-order">{item.order}</span>
                <div className="path-main">
                  <div className="path-top">
                    <strong>{item.name}</strong>
                    <span className={`tier-badge tier-${item.demand_tier}`}>
                      {item.demand_tier_label}
                    </span>
                  </div>
                  <div className="path-meta">
                    <span>{item.phase}</span>
                    <i>·</i>
                    <span>{item.estimated_hours}h</span>
                    <i>·</i>
                    <span>finish ~week {item.cumulative_weeks}</span>
                    {item.prerequisite_skill_ids.length > 0 && (
                      <>
                        <i>·</i>
                        <span>after {item.prerequisite_skill_ids.join(", ")}</span>
                      </>
                    )}
                  </div>
                  {item.milestone && <p className="path-milestone">{item.milestone}</p>}
                </div>
                <span className="urgency-pill">{item.urgency}</span>
              </div>
            ))}
          </div>

          {pacedPlan.length > 0 && (
            <div className="paced-plan">
              <span className="closes-label">Paced course plan</span>
              <div className="paced-list">
                {pacedPlan.map((item) => (
                  <div className="paced-item" key={`${item.order}-${item.skill_id}-${item.course_code}`}>
                    <span className="paced-weeks">
                      Wk {item.week_start}
                      {item.week_end !== item.week_start ? `–${item.week_end}` : ""}
                    </span>
                    <div className="paced-main">
                      <strong>{item.title}</strong>
                      <small>
                        {item.skill_name} · {item.provider} · {item.duration_hours}h · {item.milestone}
                      </small>
                    </div>
                    <span className={`mode-badge ${item.recommendation_mode.toLowerCase().includes("hybrid") ? "mode-hybrid" : "mode-cold"}`}>
                      {item.recommendation_mode.toLowerCase().includes("hybrid") ? "Hybrid" : "Cold-start"}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {employeeId !== "" && (
        <CareerSimulator
          employeeId={Number(employeeId)}
          weeklyHours={weeklyHours}
          recommendations={recommendations}
          onUseRole={(nextRoleId) => handleRoleChange(String(nextRoleId))}
        />
      )}

      <section className="card skills-card">
        <div className="section-head">
          <div>
            <p className="eyebrow">Profile match</p>
            <h2>Skills breakdown</h2>
          </div>
          <span className="badge badge-neutral">Cosine {analysis.cosine_similarity.toFixed(2)}</span>
        </div>

        <div className="skill-groups">
          <div className="skill-group">
            <div className="skill-group-head">
              <h3>Gaps to close</h3>
              <span className="count-chip count-gap">{analysis.gap_skills.length}</span>
            </div>
            {analysis.gap_skills.length > 0 ? (
              <div className="pill-wrap">
                {analysis.gap_skills.map((gap) => (
                  <span
                    className={`skill-pill ${
                      gap.gap_type === "missing" ? "skill-pill-missing" : "skill-pill-gap"
                    }`}
                    key={gap.skill_id}
                    title={`${gap.category} · current ${Number(gap.effective_proficiency.toFixed(1))}/5 · target ${gap.target_proficiency}/5 · ${gap.demand_tier_label} · ${gap.trend_momentum_label}`}
                  >
                    {gap.name}
                    <small>
                      {gap.gap_type === "missing"
                        ? `Missing · w${gap.weight}`
                        : `-${gap.gap_levels} lvl · w${gap.weight}`}
                      {gap.is_trending ? " · trend" : ""}
                    </small>
                    {(gap.verification_badges ?? []).map((badge) => (
                      <em className="verify-badge" key={badge}>
                        {badge}
                      </em>
                    ))}
                    <button
                      type="button"
                      className="quiz-trigger"
                      onClick={() => setQuizTarget({ skillId: gap.skill_id, skillName: gap.name })}
                    >
                      Quiz
                    </button>
                  </span>
                ))}
              </div>
            ) : (
              <p className="muted-line">No gaps. All required skills meet the target level.</p>
            )}
          </div>

          <div className="skill-group">
            <div className="skill-group-head">
              <h3>Matched skills</h3>
              <span className="count-chip count-ok">{analysis.matched_skills.length}</span>
            </div>
            {analysis.matched_skills.length > 0 ? (
              <div className="pill-wrap">
                {analysis.matched_skills.map((skill) => (
                  <span
                    className="skill-pill skill-pill-matched"
                    key={skill.skill_id}
                    title={`${skill.category} · weight ${skill.weight} · ${skill.demand_tier_label}`}
                  >
                    {skill.name}
                    <small>
                      {Number(skill.effective_proficiency.toFixed(1))}/{skill.target_proficiency}
                    </small>
                    {(skill.verification_badges ?? []).map((badge) => (
                      <em className="verify-badge" key={badge}>
                        {badge}
                      </em>
                    ))}
                    <button
                      type="button"
                      className="quiz-trigger"
                      onClick={() => setQuizTarget({ skillId: skill.skill_id, skillName: skill.name })}
                    >
                      Quiz
                    </button>
                  </span>
                ))}
              </div>
            ) : (
              <p className="muted-line">No required skills matched yet.</p>
            )}
          </div>
        </div>

        {analysis.preferred_matches.length > 0 && (
          <div className="preferred-line">
            <span>Preferred matches</span>
            <div className="pill-wrap">
              {analysis.preferred_matches.map((name) => (
                <span className="skill-pill skill-pill-soft" key={name}>
                  {name}
                </span>
              ))}
            </div>
          </div>
        )}

        {analysis.unmatched_skills.length > 0 && (
          <div className="unmatched-row">
            <span>Unrecognized input</span>
            <div className="pill-wrap">
              {analysis.unmatched_skills.map((name, index) => (
                <span className="skill-pill skill-pill-unmatched" key={`${name}-${index}`}>
                  {name}
                </span>
              ))}
            </div>
          </div>
        )}
      </section>

      <section className="rec-section">
        <div className="section-head">
          <div>
            <p className="eyebrow">Recommended learning</p>
            <h2>Courses ranked by gap impact</h2>
          </div>
          {recommendations.length > 0 && (
            <span className="badge badge-neutral">Top {recommendations.length}</span>
          )}
        </div>

        {recommendations.length > 0 ? (
          <>
            <div className="rec-toolbar" role="group" aria-label="Filter recommended courses">
              {recFilters.map((filter) => (
                <button
                  key={filter.id}
                  type="button"
                  className={`trend-filter ${recFilter === filter.id ? "active" : ""}`}
                  aria-pressed={recFilter === filter.id}
                  onClick={() => setRecFilter(filter.id)}
                >
                  {filter.label}
                  <span>{filter.count}</span>
                </button>
              ))}
            </div>

            {filteredRecommendations.length > 0 ? (
              <div className="course-list">
                {filteredRecommendations.map((rec, index) => (
                  <CourseCard
                    rec={rec}
                    rank={recommendations.indexOf(rec) + 1 || index + 1}
                    interaction={rec.course_id !== null ? interactionMap.get(rec.course_id) ?? null : null}
                    feedbackBusy={rec.course_id !== null && feedbackBusyId === rec.course_id}
                    onFeedback={handleFeedback}
                    key={`${rec.course_id ?? rec.code}-${index}`}
                  />
                ))}
              </div>
            ) : (
              <EmptyState
                title="No courses in this filter"
                hint="Try another filter to see more matches."
                action={
                  <button
                    type="button"
                    className="btn btn-ghost btn-small"
                    onClick={() => setRecFilter("all")}
                  >
                    Show all courses
                  </button>
                }
              />
            )}
          </>
        ) : (
          <EmptyState
            tone="success"
            title="No courses needed"
            hint="This profile meets every required skill for the selected role."
          />
        )}
      </section>

      {quizTarget && employeeId !== "" && (
        <SkillQuizModal
          employeeId={Number(employeeId)}
          skillId={quizTarget.skillId}
          skillName={quizTarget.skillName}
          onClose={() => setQuizTarget(null)}
          onVerified={handleQuizVerified}
        />
      )}
    </div>
  );
}
