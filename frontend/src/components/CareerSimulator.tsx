import { useEffect, useMemo, useState } from "react";
import {
  api,
  getErrorMessage,
  type CareerPathResult,
  type Recommendation,
} from "../api/client";
import { EmptyState, ErrorBanner, PanelSkeleton, Spinner } from "./Feedback";

interface CareerSimulatorProps {
  employeeId: number;
  weeklyHours: number | null;
  recommendations: Recommendation[];
  onUseRole?: (roleId: number) => void;
}

export default function CareerSimulator({
  employeeId,
  weeklyHours,
  recommendations,
  onUseRole,
}: CareerSimulatorProps) {
  const [result, setResult] = useState<CareerPathResult | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const [loading, setLoading] = useState(true);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");

  const courseOptions = useMemo(() => {
    const seen = new Map<number, Recommendation>();
    recommendations.forEach((rec) => {
      if (rec.course_id !== null && !seen.has(rec.course_id)) seen.set(rec.course_id, rec);
    });
    return Array.from(seen.values()).slice(0, 8);
  }, [recommendations]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    setSelected([]);
    api
      .simulateCareerPath({ employee_id: employeeId, course_ids: [], weekly_study_hours: weeklyHours })
      .then((loaded) => {
        if (!cancelled) setResult(loaded);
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
  }, [employeeId, weeklyHours]);

  async function runSimulation(nextSelected: number[]) {
    setSelected(nextSelected);
    setLoading(true);
    setError("");
    try {
      const updated = await api.simulateCareerPath({
        employee_id: employeeId,
        course_ids: nextSelected,
        weekly_study_hours: weeklyHours,
      });
      setResult(updated);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  function toggleCourse(courseId: number) {
    const next = selected.includes(courseId)
      ? selected.filter((id) => id !== courseId)
      : [...selected, courseId].slice(0, 4);
    void runSimulation(next);
  }

  async function copyRole() {
    if (result?.best_fit_role) {
      onUseRole?.(result.best_fit_role.role_id);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    }
  }

  if (loading && !result) return <PanelSkeleton rows={5} />;

  return (
    <section className="card simulator-card">
      <div className="section-head">
        <div>
          <p className="eyebrow">Career path simulator</p>
          <h2>What-if role and course explorer</h2>
        </div>
        {result && (
          <span className="badge badge-emerald">Archetype · {result.current_cluster}</span>
        )}
      </div>
      <p className="field-hint">
        Compare readiness across roles. Toggle courses to preview projected readiness and cluster shifts.
      </p>

      <ErrorBanner message={error} onDismiss={() => setError("")} />

      {courseOptions.length > 0 && (
        <div className="sim-course-picker">
          <span className="closes-label">Hypothetical courses</span>
          <div className="pill-wrap">
            {courseOptions.map((course) => (
              <button
                type="button"
                key={`${course.course_id}`}
                className={`sim-course-btn ${selected.includes(course.course_id as number) ? "active" : ""}`}
                aria-pressed={selected.includes(course.course_id as number)}
                onClick={() => toggleCourse(course.course_id as number)}
                disabled={loading}
              >
                {course.title}
                <small>{course.duration_hours}h</small>
              </button>
            ))}
          </div>
        </div>
      )}

      {result ? (
        <>
          <div className="sim-summary">
            <span className="badge badge-neutral">Current · {result.current_cluster}</span>
            <span className="sim-arrow">→</span>
            <span className="badge badge-emerald">Projected · {result.projected_cluster}</span>
            {result.best_fit_role && (
              <button type="button" className="btn btn-ghost btn-small" onClick={copyRole}>
                {copied ? "Target role set" : `Use best fit · ${result.best_fit_role.role_title}`}
              </button>
            )}
            {loading && (
              <span className="inline-loading">
                <Spinner size={13} /> Simulating
              </span>
            )}
          </div>

          <div className="table-scroll sim-table-scroll">
            <table className="data-table sim-table">
              <thead>
                <tr>
                  <th scope="col">Target role</th>
                  <th scope="col">Readiness</th>
                  <th scope="col">Projected</th>
                  <th scope="col">Missing core skills</th>
                  <th scope="col">Hours</th>
                  <th scope="col">Weeks</th>
                  <th scope="col">Target cluster</th>
                </tr>
              </thead>
              <tbody>
                {result.roles.map((row) => (
                  <tr key={row.role_id}>
                    <td>
                      <span className="cell-title">{row.role_title}</span>
                      <span className="cell-sub">{row.role_code}</span>
                    </td>
                    <td className="num nowrap">{row.readiness_pct.toFixed(1)}%</td>
                    <td className="num nowrap">
                      <strong className={row.readiness_delta > 0 ? "delta-up" : ""}>
                        {row.projected_readiness_pct.toFixed(1)}%
                      </strong>
                      {row.readiness_delta > 0 && (
                        <span className="delta-note"> +{row.readiness_delta.toFixed(1)}</span>
                      )}
                    </td>
                    <td>
                      {row.missing_core_skills.length > 0 ? (
                        <div className="table-pills">
                          {row.missing_core_skills.map((skill) => (
                            <span className="skill-pill skill-pill-gap" key={skill}>
                              {skill}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span className="muted-line">None</span>
                      )}
                    </td>
                    <td className="num nowrap">{row.estimated_upskilling_hours}h</td>
                    <td className="num nowrap">{row.estimated_weeks}</td>
                    <td className="sim-cluster-cell">{row.target_cluster}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <EmptyState title="Simulator unavailable" hint="Retry after refreshing the dashboard." />
      )}
    </section>
  );
}
