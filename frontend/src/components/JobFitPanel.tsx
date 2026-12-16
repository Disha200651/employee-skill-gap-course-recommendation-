import type { JobMatchResult, RoleFitRecommendation } from "../api/client";
import { Spinner } from "./Feedback";

interface JobFitPanelProps {
  result: JobMatchResult | null;
  loading?: boolean;
  activeRoleId?: number | "";
  onSelectRole?: (role: RoleFitRecommendation) => void;
  onRefresh?: () => void;
}

function fitTone(score: number): string {
  if (score >= 80) return "fit-strong";
  if (score >= 65) return "fit-good";
  if (score >= 50) return "fit-possible";
  return "fit-stretch";
}

export default function JobFitPanel({
  result,
  loading = false,
  activeRoleId = "",
  onSelectRole,
  onRefresh,
}: JobFitPanelProps) {
  if (!result) {
    if (!loading) return null;
    return (
      <section className="card job-fit-card job-fit-loading" aria-busy="true" aria-label="Loading job matches">
        <div className="section-head">
          <div>
            <p className="eyebrow">Job fit</p>
            <h2>Finding jobs that suit your profile</h2>
          </div>
        </div>
        <div className="inline-loading">
          <Spinner size={16} />
          Comparing your profile with every job role…
        </div>
      </section>
    );
  }

  const best = result.best_fit_role ?? result.recommendations[0] ?? null;
  const others = result.recommendations.filter((role) => role.role_id !== best?.role_id);
  const basisLabel = result.resume_used
    ? `Resume + profile${result.resume_source ? ` · ${result.resume_source}` : ""}`
    : "Profile details";

  return (
    <section className="card job-fit-card">
      <div className="section-head job-fit-head">
        <div>
          <p className="eyebrow">Job fit</p>
          <h2>Jobs that suit your profile</h2>
        </div>
        <div className="job-fit-actions">
          <span className="badge badge-emerald">
            {result.total_skills_used} skill{result.total_skills_used === 1 ? "" : "s"} · {basisLabel}
          </span>
          {onRefresh && (
            <button
              type="button"
              className="btn btn-ghost btn-small"
              onClick={onRefresh}
              disabled={loading}
            >
              {loading ? (
                <>
                  <Spinner size={13} />
                  Updating
                </>
              ) : (
                "Refresh matches"
              )}
            </button>
          )}
        </div>
      </div>

      {!best ? (
        <p className="muted-line">No job roles are available to compare yet.</p>
      ) : (
        <>
          <div className="job-fit-hero">
            <div className="job-fit-hero-main">
              <div className="job-fit-title-row">
                <span className="fit-label">Best match</span>
                <h3>{best.role_title}</h3>
              </div>
              <p className="job-fit-meta">
                {best.department || "General"}
                {best.seniority_level ? ` · ${best.seniority_level}` : ""}
                {best.role_code ? ` · ${best.role_code}` : ""}
                {best.title_alignment === "related" && result.current_role
                  ? ` · Related to your current title (${result.current_role})`
                  : ""}
              </p>

              <div className="job-fit-score-row">
                <strong className="job-fit-score">{best.fit_score.toFixed(0)}%</strong>
                <div className="job-fit-score-side">
                  <span className={`fit-badge ${fitTone(best.fit_score)}`}>{best.fit_label}</span>
                  <div className="fit-bar" aria-label={`Fit score ${best.fit_score.toFixed(0)} percent`}>
                    <span style={{ width: `${Math.min(100, Math.max(0, best.fit_score))}%` }} />
                  </div>
                </div>
              </div>

              <p className="job-fit-reason">{best.reason}</p>
              {best.reasons.length > 1 && (
                <ul className="job-fit-reasons">
                  {best.reasons.slice(1, 4).map((reason, index) => (
                    <li key={`${reason}-${index}`}>{reason}</li>
                  ))}
                </ul>
              )}

              <div className="job-fit-metrics">
                <span>
                  <small>Skill readiness</small>
                  <strong>{best.readiness_pct.toFixed(0)}%</strong>
                </span>
                <span>
                  <small>Required skills matched</small>
                  <strong>
                    {best.matched_count}/{best.required_count}
                  </strong>
                </span>
                <span>
                  <small>Experience fit</small>
                  <strong>{best.seniority_fit_pct.toFixed(0)}%</strong>
                </span>
                <span>
                  <small>Upskilling time</small>
                  <strong>
                    {best.estimated_weeks > 0 ? `~${best.estimated_weeks} wk` : "Ready now"}
                  </strong>
                </span>
              </div>

              {best.matched_skills.length > 0 && (
                <div className="job-fit-skill-row">
                  <span className="closes-label">You have</span>
                  <div className="pill-wrap">
                    {best.matched_skills.map((skill) => (
                      <span className="skill-pill skill-pill-matched" key={skill}>
                        {skill}
                      </span>
                    ))}
                  </div>
                </div>
              )}
              {best.missing_skills.length > 0 && (
                <div className="job-fit-skill-row">
                  <span className="closes-label">Skills to build</span>
                  <div className="pill-wrap">
                    {best.missing_skills.map((skill) => (
                      <span className="skill-pill skill-pill-gap" key={skill}>
                        {skill}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {onSelectRole && (
                <div className="job-fit-cta">
                  <button
                    type="button"
                    className="btn btn-primary btn-small"
                    disabled={activeRoleId === best.role_id}
                    onClick={() => onSelectRole(best)}
                  >
                    {activeRoleId === best.role_id ? "Target role selected" : "Use as target role"}
                  </button>
                  <span className="field-hint">
                    Switches your readiness analysis and course matches to this role.
                  </span>
                </div>
              )}
            </div>

            <aside className="job-fit-side">
              <span className="closes-label">Based on</span>
              <ul className="job-fit-basis">
                <li>{basisLabel}</li>
                <li>
                  {result.total_skills_used} skill{result.total_skills_used === 1 ? "" : "s"} used (
                  {result.profile_skills_found} profile
                  {result.resume_used ? `, ${result.resume_skills_found} resume` : ""})
                </li>
                <li>
                  {result.years_experience} yr{result.years_experience === 1 ? "" : "s"} experience
                  {result.current_role ? ` · ${result.current_role}` : " · No current title"}
                </li>
              </ul>
              {result.top_domains.length > 0 && (
                <div className="job-fit-domains">
                  {result.top_domains.map((domain) => (
                    <span className="badge badge-neutral" key={domain.domain}>
                      {domain.domain} · {domain.skill_count}
                    </span>
                  ))}
                </div>
              )}
              {result.warnings.length > 0 && (
                <p className="job-fit-warning">{result.warnings[0]}</p>
              )}
            </aside>
          </div>

          {others.length > 0 && (
            <div className="job-fit-ranked">
              <span className="closes-label">Other job options</span>
              <div className="job-fit-list">
                {others.map((role, index) => {
                  const rank = result.recommendations.findIndex((item) => item.role_id === role.role_id) + 1;
                  return (
                    <div className="job-fit-row" key={role.role_id}>
                      <span className="job-fit-rank">#{rank || index + 2}</span>
                      <div className="job-fit-row-main">
                        <div className="job-fit-row-top">
                          <strong>{role.role_title}</strong>
                          <span className={`job-fit-row-score ${fitTone(role.fit_score)}`}>
                            {role.fit_score.toFixed(0)}% · {role.fit_label}
                          </span>
                        </div>
                        <div className="fit-bar fit-bar-thin">
                          <span style={{ width: `${Math.min(100, Math.max(0, role.fit_score))}%` }} />
                        </div>
                        <p className="job-fit-row-note">
                          {role.department || "General"}
                          {role.seniority_level ? ` · ${role.seniority_level}` : ""} ·{" "}
                          {role.missing_skills.length > 0
                            ? `Build: ${role.missing_skills.slice(0, 3).join(", ")}`
                            : "Skills ready"}
                        </p>
                      </div>
                      {onSelectRole && (
                        <button
                          type="button"
                          className="btn btn-ghost btn-small"
                          disabled={activeRoleId === role.role_id}
                          onClick={() => onSelectRole(role)}
                        >
                          {activeRoleId === role.role_id ? "Selected" : "Use role"}
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
