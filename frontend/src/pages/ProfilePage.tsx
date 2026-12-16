import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  api,
  getErrorMessage,
  type Employee,
  type JobMatchResult,
  type JobRole,
  type RoleFitRecommendation,
  type RoleQuestionnaire,
  type SkillProficiency,
  type TaxonomySkill,
  type User,
} from "../api/client";
import {
  EmptyState,
  ErrorBanner,
  PanelSkeleton,
  Spinner,
  SuccessBanner,
} from "../components/Feedback";
import JobFitPanel from "../components/JobFitPanel";
import RoleQuestions from "../components/RoleQuestions";
import SkillChipsEditor, { serializeSkills } from "../components/SkillChipsEditor";

interface ProfilePageProps {
  user: User;
  onAnalyze?: () => void;
}

export default function ProfilePage({ user, onAnalyze }: ProfilePageProps) {
  const [profile, setProfile] = useState<Employee | null>(null);
  const [roles, setRoles] = useState<JobRole[]>([]);
  const [taxonomy, setTaxonomy] = useState<TaxonomySkill[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const [name, setName] = useState("");
  const [currentRole, setCurrentRole] = useState("");
  const [department, setDepartment] = useState("");
  const [yearsExperience, setYearsExperience] = useState("0");
  const [qualifications, setQualifications] = useState("");
  const [targetRoleId, setTargetRoleId] = useState<number | "">("");
  const [skills, setSkills] = useState<SkillProficiency[]>([]);

  const [resumeFile, setResumeFile] = useState<File | null>(null);
  const [resumeText, setResumeText] = useState("");
  const [extracting, setExtracting] = useState(false);
  const [resumeSummary, setResumeSummary] = useState("");
  const [resumeWarnings, setResumeWarnings] = useState<string[]>([]);

  const [jobMatch, setJobMatch] = useState<JobMatchResult | null>(null);
  const [matchLoading, setMatchLoading] = useState(false);

  const [questionnaire, setQuestionnaire] = useState<RoleQuestionnaire | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [weeklyHours, setWeeklyHours] = useState<number | null>(null);
  const [questionLoading, setQuestionLoading] = useState(false);
  const questionSeq = useRef(0);
  const matchSeq = useRef(0);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    setNotice("");

    if (user.employee_id === null) {
      setProfile(null);
      setLoading(false);
      return;
    }

    Promise.all([
      api.getEmployee(user.employee_id),
      api.listRoles(),
      api.getSkillTaxonomy().catch(() => ({ categories: [], skills: [] })),
    ])
      .then(([employee, roleList, skillTaxonomy]) => {
        if (cancelled) return;
        setProfile(employee);
        setRoles(roleList);
        setTaxonomy(skillTaxonomy.skills);
        setName(employee.name);
        setCurrentRole(employee.current_role);
        setDepartment(employee.department);
        setYearsExperience(String(employee.years_experience));
        setQualifications(employee.qualifications);
        setTargetRoleId(employee.target_role_id ?? "");
        setSkills(employee.normalized_skills);
        const seq = ++matchSeq.current;
        setMatchLoading(true);
        api
          .recommendRoles({ employee_id: employee.id, top_k: 5 })
          .then((match) => {
            if (!cancelled && seq === matchSeq.current) setJobMatch(match);
          })
          .catch(() => {
            // Job fit is optional on first load; the profile form still renders.
          })
          .finally(() => {
            if (!cancelled && seq === matchSeq.current) setMatchLoading(false);
          });
      })
      .catch((err) => {
        if (!cancelled) setError(getErrorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [user.employee_id, reloadKey]);

  useEffect(() => {
    if (loading || !profile) return;
    if (targetRoleId === "") {
      questionSeq.current += 1;
      setQuestionnaire(null);
      setAnswers({});
      setWeeklyHours(null);
      setQuestionLoading(false);
      return;
    }
    const seq = ++questionSeq.current;
    setQuestionLoading(true);
    api
      .getRoleQuestionnaire(Number(targetRoleId), profile.id)
      .then((result) => {
        if (seq !== questionSeq.current) return;
        setQuestionnaire(result);
        setAnswers(result.answers ?? {});
        setWeeklyHours(result.weekly_study_hours ?? null);
      })
      .catch((err) => {
        if (seq !== questionSeq.current) return;
        setQuestionnaire(null);
        setAnswers({});
        setWeeklyHours(null);
        setError(getErrorMessage(err));
      })
      .finally(() => {
        if (seq === questionSeq.current) setQuestionLoading(false);
      });
  }, [targetRoleId, profile, loading]);

  function handleTargetRoleChange(value: string) {
    setTargetRoleId(value === "" ? "" : Number(value));
    setQuestionnaire(null);
    setAnswers({});
    setWeeklyHours(null);
    setQuestionLoading(value !== "");
  }

  async function refreshMatches(
    overrides: {
      file?: File | null;
      text?: string;
      skills?: SkillProficiency[];
      years?: string;
      qualifications?: string;
    } = {},
  ) {
    if (!profile) return;
    const seq = ++matchSeq.current;
    const yearsValue = overrides.years ?? yearsExperience;
    const parsedYears = Number(yearsValue);
    setMatchLoading(true);
    try {
      const result = await api.recommendRoles({
        employee_id: profile.id,
        file: overrides.file ?? undefined,
        text: overrides.text,
        current_role: currentRole,
        department,
        years_experience: Number.isFinite(parsedYears) ? parsedYears : null,
        qualifications: overrides.qualifications ?? qualifications,
        raw_skills: serializeSkills(overrides.skills ?? skills),
        top_k: 5,
      });
      if (seq === matchSeq.current) setJobMatch(result);
    } catch (err) {
      if (seq === matchSeq.current) setError(getErrorMessage(err));
    } finally {
      if (seq === matchSeq.current) setMatchLoading(false);
    }
  }

  function handleUseRecommendedRole(role: RoleFitRecommendation) {
    handleTargetRoleChange(String(role.role_id));
    setNotice(`Target role set to ${role.role_title}. Save your profile to analyze readiness.`);
  }

  async function handleExtract() {
    if (!resumeFile && !resumeText.trim()) {
      setError("Upload a resume file or paste resume text first.");
      return;
    }
    setExtracting(true);
    setError("");
    setResumeSummary("");
    setResumeWarnings([]);
    try {
      const result = await api.parseResume({
        file: resumeFile,
        text: resumeFile ? undefined : resumeText,
      });
      const merged = new Map<string, SkillProficiency>();
      result.skills.forEach((skill) => merged.set(skill.skill_id, skill));
      skills.forEach((skill) => {
        if (!merged.has(skill.skill_id)) merged.set(skill.skill_id, skill);
      });
      const mergedSkills = Array.from(merged.values());
      const nextYears =
        result.years_experience !== null ? String(result.years_experience) : yearsExperience;
      const nextQualifications =
        result.qualifications.length > 0 ? result.qualifications.join("; ") : qualifications;
      setSkills(mergedSkills);
      if (result.years_experience !== null) {
        setYearsExperience(nextYears);
      }
      if (result.qualifications.length > 0) {
        setQualifications(nextQualifications);
      }
      const parts = [`${result.skills.length} skill${result.skills.length === 1 ? "" : "s"}`];
      if (result.years_experience !== null) parts.push(`${result.years_experience} yrs experience`);
      if (result.qualifications.length > 0) parts.push(result.qualifications[0]);
      setResumeSummary(`Extracted ${parts.join(" · ")}. Review your chips, then save.`);
      setResumeWarnings(result.warnings ?? []);
      void refreshMatches({
        file: resumeFile ?? undefined,
        text: resumeFile ? undefined : resumeText,
        skills: mergedSkills,
        years: nextYears,
        qualifications: nextQualifications,
      });
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setExtracting(false);
    }
  }

  function handleAnswer(questionId: string, optionId: string) {
    setAnswers((prev) => ({ ...prev, [questionId]: optionId }));
    setNotice("");
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!profile) return;
    setNotice("");

    const years = Number(yearsExperience);
    if (yearsExperience.trim() === "" || !Number.isFinite(years)) {
      setError("Years of experience must be a number.");
      return;
    }
    if (targetRoleId === "") {
      setError("Select a target role to analyze your readiness.");
      return;
    }
    const roleId = Number(targetRoleId);

    setSaving(true);
    setError("");
    try {
      const updated = await api.updateEmployee(profile.id, {
        name: name.trim(),
        current_role: currentRole.trim(),
        department: department.trim(),
        years_experience: years,
        qualifications: qualifications.trim(),
        raw_skills: serializeSkills(skills),
        target_role_id: roleId,
      });
      const savedQuestionnaire = await api.saveQuestionnaire({
        employee_id: profile.id,
        role_id: roleId,
        answers,
        weekly_study_hours: weeklyHours,
      });
      setProfile(updated);
      setSkills(updated.normalized_skills);
      setQuestionnaire(savedQuestionnaire);
      setAnswers(savedQuestionnaire.answers ?? {});
      setWeeklyHours(savedQuestionnaire.weekly_study_hours ?? null);
      setNotice("Profile, skills, and role answers saved.");
      onAnalyze?.();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div>
        <div className="page-head">
          <div>
            <p className="eyebrow">Employee workspace</p>
            <h1>My profile</h1>
          </div>
        </div>
        <PanelSkeleton rows={6} />
      </div>
    );
  }

  const totalQuestions = questionnaire?.questions.length ?? 0;
  const answeredCount = questionnaire
    ? questionnaire.questions.filter((question) => Boolean(answers[question.id])).length
    : 0;

  return (
    <div>
      <div className="page-head">
        <div>
          <p className="eyebrow">Employee workspace</p>
          <h1>My profile</h1>
        </div>
        {profile && (
          <span className="badge badge-neutral">
            {profile.code}
            {profile.target_role_title ? ` · ${profile.target_role_title}` : " · No target role"}
          </span>
        )}
      </div>

      <ErrorBanner message={error} onDismiss={() => setError("")} />
      <SuccessBanner message={notice} onDismiss={() => setNotice("")} />

      {profile && (
        <JobFitPanel
          result={jobMatch}
          loading={matchLoading}
          activeRoleId={targetRoleId}
          onSelectRole={handleUseRecommendedRole}
          onRefresh={() => void refreshMatches()}
        />
      )}

      {!profile ? (
        <EmptyState
          title="No employee profile linked"
          hint="Ask HR to link your account or register a new employee account."
          action={
            error ? (
              <button
                type="button"
                className="btn btn-ghost btn-small"
                onClick={() => setReloadKey((key) => key + 1)}
              >
                Retry
              </button>
            ) : undefined
          }
        />
      ) : (
        <form className="profile-form" onSubmit={handleSave}>
          <div className="profile-flow">
            <div className="profile-col">
              <section className="card form-card">
                <div className="card-head-row">
                  <div>
                    <p className="eyebrow">Details</p>
                    <h2>Profile basics</h2>
                  </div>
                </div>
                <div className="form-grid">
                  <label className="field">
                    <span>Full name</span>
                    <input
                      type="text"
                      value={name}
                      onChange={(event) => setName(event.target.value)}
                      minLength={2}
                      maxLength={120}
                      required
                    />
                  </label>

                  <label className="field">
                    <span>Email</span>
                    <input type="email" value={profile.email} disabled readOnly />
                  </label>

                  <label className="field">
                    <span>Current role</span>
                    <input
                      type="text"
                      value={currentRole}
                      onChange={(event) => setCurrentRole(event.target.value)}
                      maxLength={120}
                      placeholder="Backend Developer"
                    />
                  </label>

                  <label className="field">
                    <span>Department</span>
                    <input
                      type="text"
                      value={department}
                      onChange={(event) => setDepartment(event.target.value)}
                      maxLength={120}
                      placeholder="Engineering"
                    />
                  </label>

                  <label className="field">
                    <span>Years of experience</span>
                    <input
                      type="number"
                      value={yearsExperience}
                      onChange={(event) => setYearsExperience(event.target.value)}
                      min={0}
                      max={60}
                      step={0.5}
                      required
                    />
                  </label>

                  <label className="field">
                    <span>Target role</span>
                    <select
                      value={targetRoleId}
                      onChange={(event) => handleTargetRoleChange(event.target.value)}
                      required
                    >
                      <option value="">Select target role</option>
                      {roles.map((role) => (
                        <option value={role.id} key={role.id}>
                          {role.title} · {role.seniority_level}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className="field span-2">
                    <span>Qualifications</span>
                    <input
                      type="text"
                      value={qualifications}
                      onChange={(event) => setQualifications(event.target.value)}
                      maxLength={400}
                      placeholder="B.Tech in Computer Science"
                    />
                  </label>
                </div>
              </section>

              <section className="card form-card resume-card">
                <div className="card-head-row">
                  <div>
                    <p className="eyebrow">Resume</p>
                    <h2>Upload or paste your resume</h2>
                  </div>
                </div>
                <p className="field-hint">
                  Extract skills, estimated experience, and education. PDF, DOCX, TXT, or pasted text.
                </p>
                <div className="resume-actions">
                  <label className="file-inline">
                    <input
                      type="file"
                      accept=".pdf,.docx,.txt,.md,application/pdf,text/plain"
                      onChange={(event) => {
                        setResumeFile(event.target.files?.[0] ?? null);
                        setResumeSummary("");
                        setResumeWarnings([]);
                      }}
                      disabled={extracting || saving}
                    />
                    <span className="file-name">
                      {resumeFile ? resumeFile.name : "Choose PDF, DOCX, or TXT"}
                    </span>
                  </label>
                  {resumeFile && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-small"
                      onClick={() => setResumeFile(null)}
                      disabled={extracting}
                    >
                      Clear file
                    </button>
                  )}
                </div>
                <label className="field">
                  <span>Or paste resume text</span>
                  <textarea
                    className="resume-textarea"
                    value={resumeText}
                    onChange={(event) => {
                      setResumeText(event.target.value);
                      if (!resumeFile) {
                        setResumeSummary("");
                        setResumeWarnings([]);
                      }
                    }}
                    rows={5}
                    maxLength={20000}
                    placeholder="Paste resume text — skills, experience, education…"
                    disabled={extracting || saving}
                  />
                </label>
                {resumeFile && resumeText.trim() && (
                  <p className="field-hint">The uploaded file is parsed first.</p>
                )}
                <div className="resume-footer">
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={handleExtract}
                    disabled={extracting || saving || (!resumeFile && !resumeText.trim())}
                  >
                    {extracting ? (
                      <>
                        <Spinner size={14} />
                        Extracting…
                      </>
                    ) : (
                      "Extract skills"
                    )}
                  </button>
                  {resumeSummary && <span className="resume-summary">{resumeSummary}</span>}
                </div>
                {resumeWarnings.length > 0 && (
                  <ul className="resume-warnings">
                    {resumeWarnings.map((warning, index) => (
                      <li key={`${warning}-${index}`}>{warning}</li>
                    ))}
                  </ul>
                )}
              </section>
            </div>

            <div className="profile-col">
              <section className="card form-card">
                <div className="card-head-row">
                  <div>
                    <p className="eyebrow">Skills</p>
                    <h2>Editable skill chips</h2>
                  </div>
                  <span className="badge badge-neutral">
                    {skills.length} skill{skills.length === 1 ? "" : "s"}
                  </span>
                </div>
                <p className="field-hint">Set your level, remove extras, or add canonical skills.</p>
                <SkillChipsEditor
                  skills={skills}
                  taxonomy={taxonomy}
                  onChange={setSkills}
                  disabled={extracting || saving}
                />
              </section>

              <section className="card form-card questions-card">
                <div className="card-head-row">
                  <div>
                    <p className="eyebrow">Role check-in</p>
                    <h2>Readiness questions</h2>
                  </div>
                  {questionnaire && (
                    <span className="badge badge-emerald">
                      {answeredCount}/{totalQuestions} answered
                      {weeklyHours !== null ? ` · ${weeklyHours}h/wk` : ""}
                    </span>
                  )}
                </div>
                <p className="field-hint">
                  {questionnaire
                    ? `Practical experience for ${questionnaire.role_title}. Calibrates your skill levels.`
                    : "Pick a target role to load 5 short role-specific questions."}
                </p>
                <RoleQuestions
                  questionnaire={questionnaire}
                  answers={answers}
                  weeklyHours={weeklyHours}
                  onAnswer={handleAnswer}
                  onWeeklyHours={(hours) => {
                    setWeeklyHours(hours);
                    setNotice("");
                  }}
                  disabled={saving}
                  loading={questionLoading}
                />
              </section>
            </div>
          </div>

          <div className="form-footer">
            <span className="form-note">Skills and answers are saved together.</span>
            <button className="btn btn-primary" type="submit" disabled={saving || extracting}>
              {saving ? (
                <>
                  <Spinner size={16} />
                  Saving &amp; analyzing…
                </>
              ) : (
                "Save Profile & Analyze"
              )}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
