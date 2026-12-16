import { useCallback, useEffect, useState } from "react";
import {
  api,
  getErrorMessage,
  type TeamAnalytics,
  type TeamMember,
} from "../api/client";
import {
  EmptyState,
  ErrorBanner,
  PanelSkeleton,
  Spinner,
  SuccessBanner,
} from "../components/Feedback";

function heatClass(value: number): string {
  if (value >= 4) return "heat-high";
  if (value >= 3) return "heat-ok";
  if (value >= 2) return "heat-mid";
  if (value > 0) return "heat-low";
  return "heat-empty";
}

export default function ManagerPage() {
  const [data, setData] = useState<TeamAnalytics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [selected, setSelected] = useState<{
    employeeId: number;
    memberName: string;
    skillId: string;
    skillName: string;
    current: number | null;
  } | null>(null);
  const [rating, setRating] = useState("4");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await api.getTeamAnalytics();
      setData(result);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleEndorse() {
    if (!selected) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const result = await api.endorseSkill(
        selected.employeeId,
        selected.skillId,
        Number(rating),
        note,
      );
      setNotice(
        `Endorsed ${selected.memberName} — ${selected.skillName}: ${result.manager_rating}/5. Effective level ${result.verified_effective_proficiency ?? "—"}.`,
      );
      setSelected(null);
      setNote("");
      await load();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  if (loading && !data) {
    return (
      <div>
        <div className="page-head">
          <div>
            <p className="eyebrow">Manager workspace</p>
            <h1>Team skill coverage</h1>
          </div>
        </div>
        <PanelSkeleton rows={7} />
      </div>
    );
  }

  if (!data) {
    return (
      <div>
        <ErrorBanner message={error} onDismiss={() => setError("")} />
        <EmptyState
          title="Team analytics unavailable"
          hint="Check your manager profile or retry."
          action={
            <button type="button" className="btn btn-ghost btn-small" onClick={() => void load()}>
              Retry
            </button>
          }
        />
      </div>
    );
  }

  const readinessValues = data.members
    .map((member) => member.readiness_pct)
    .filter((value): value is number => value !== null);
  const avgReadiness =
    readinessValues.length > 0
      ? readinessValues.reduce((sum, value) => sum + value, 0) / readinessValues.length
      : 0;
  const heatSkills = data.critical_skills.slice(0, 10);

  function selectCell(member: TeamMember, skillId: string, skillName: string) {
    const existing = member.skills[skillId];
    setSelected({
      employeeId: member.employee_id,
      memberName: member.name,
      skillId,
      skillName,
      current: existing?.manager_rating ?? null,
    });
    setRating(String(Math.round(existing?.effective_proficiency || existing?.proficiency || 3)));
    setNote("");
    setNotice("");
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <p className="eyebrow">Manager workspace</p>
          <h1>Team skill coverage</h1>
        </div>
        <div className="head-badges">
          <span className="badge badge-neutral">{data.department}</span>
          <span className="status-pill status-near">{data.team_size} team members</span>
        </div>
      </div>

      <ErrorBanner message={error} onDismiss={() => setError("")} />
      <SuccessBanner message={notice} onDismiss={() => setNotice("")} />

      <div className="kpi-grid">
        <article className="card kpi-card kpi-emerald">
          <span className="kpi-label">Team size</span>
          <div className="kpi-value-row">
            <span className="kpi-value">{data.team_size}</span>
          </div>
          <p className="kpi-note">Direct reports in {data.department}</p>
        </article>
        <article className="card kpi-card kpi-amber">
          <span className="kpi-label">Critical skills tracked</span>
          <div className="kpi-value-row">
            <span className="kpi-value">{data.critical_skills.length}</span>
          </div>
          <p className="kpi-note">Required by team target roles</p>
        </article>
        <article className="card kpi-card kpi-terracotta">
          <span className="kpi-label">Single points of failure</span>
          <div className="kpi-value-row">
            <span className="kpi-value">{data.spofs.length}</span>
          </div>
          <p className="kpi-note">Skills with one or zero holders ≥ 3</p>
        </article>
        <article className="card kpi-card kpi-emerald">
          <span className="kpi-label">Avg role readiness</span>
          <div className="kpi-value-row">
            <span className="kpi-value">{avgReadiness.toFixed(1)}%</span>
          </div>
          <p className="kpi-note">Across members with target roles</p>
        </article>
      </div>

      {data.spofs.length > 0 && (
        <section className="card spof-card">
          <div className="section-head">
            <div>
              <p className="eyebrow">Risk alerts</p>
              <h2>Single points of failure</h2>
            </div>
            <span className="badge badge-terracotta">{data.spofs.length} alerts</span>
          </div>
          <div className="spof-list">
            {data.spofs.map((spof) => (
              <div className={`spof-item spof-${spof.severity}`} key={spof.skill_id}>
                <span className="spof-tag">SPOF</span>
                <div>
                  <strong>{spof.message}</strong>
                  <small>
                    {spof.domain} · {spof.holders}/{data.team_size} engineers at level ≥ {spof.threshold}
                  </small>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="card heatmap-card">
        <div className="section-head">
          <div>
            <p className="eyebrow">Skill coverage heatmap</p>
            <h2>Team proficiency matrix</h2>
          </div>
          <span className="badge badge-neutral">Click a cell to endorse</span>
        </div>
        <p className="field-hint">
          Cells show verified effective proficiency (1–5). Warm cells mark gaps; click any cell to adjust a manager rating.
        </p>
        <div className="table-scroll">
          <table className="data-table heatmap-table">
            <thead>
              <tr>
                <th scope="col">Member</th>
                <th scope="col">Readiness</th>
                {heatSkills.map((skill) => (
                  <th scope="col" key={skill.skill_id} title={`${skill.domain} · criticality ${skill.criticality}`}>
                    {skill.name}
                    {skill.coverage_gap ? " ⚠" : ""}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.members.map((member) => (
                <tr key={member.employee_id}>
                  <td className="heat-member-cell">
                    <span className="cell-title">{member.name}</span>
                    <span className="cell-sub">
                      {member.code} · {member.target_role_title || member.current_role}
                    </span>
                  </td>
                  <td className="num nowrap">
                    {member.readiness_pct !== null ? `${member.readiness_pct.toFixed(1)}%` : "—"}
                  </td>
                  {heatSkills.map((skill) => {
                    const cell = member.skills[skill.skill_id];
                    const value = cell ? Number(cell.effective_proficiency) : 0;
                    return (
                      <td key={skill.skill_id} className="heat-cell-wrap">
                        <button
                          type="button"
                          className={`heat-cell ${heatClass(value)}`}
                          title={
                            cell
                              ? `${member.name} · ${skill.name}: ${value.toFixed?.(1) ?? value}/5${cell.manager_rating ? ` · manager ${cell.manager_rating}/5` : ""}`
                              : `${member.name} · ${skill.name}: not on profile`
                          }
                          onClick={() => selectCell(member, skill.skill_id, skill.name)}
                        >
                          {cell ? value.toFixed(1) : "—"}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card endorse-card">
        <div className="section-head">
          <div>
            <p className="eyebrow">Skill endorsement</p>
            <h2>Verify a direct report</h2>
          </div>
          {selected && (
            <span className="badge badge-emerald">
              {selected.memberName} · {selected.skillName}
            </span>
          )}
        </div>
        {selected ? (
          <div className="endorse-row">
            <label className="field">
              <span>Manager rating (1–5)</span>
              <select value={rating} onChange={(event) => setRating(event.target.value)}>
                {[1, 2, 3, 4, 5].map((value) => (
                  <option value={value} key={value}>
                    {value} · {value >= 4 ? "Advanced" : value >= 3 ? "Intermediate" : "Basic"}
                  </option>
                ))}
              </select>
            </label>
            <label className="field endorse-note">
              <span>Evidence note (optional)</span>
              <input
                type="text"
                value={note}
                onChange={(event) => setNote(event.target.value)}
                maxLength={400}
                placeholder="Reviewed production work, code review, or design doc"
              />
            </label>
            <div className="endorse-actions">
              <button
                type="button"
                className="btn btn-primary btn-small"
                onClick={() => void handleEndorse()}
                disabled={saving}
              >
                {saving ? (
                  <>
                    <Spinner size={14} /> Saving…
                  </>
                ) : (
                  "Save endorsement"
                )}
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-small"
                onClick={() => setSelected(null)}
                disabled={saving}
              >
                Cancel
              </button>
            </div>
          </div>
        ) : (
          <p className="muted-line">Select any heatmap cell to set a manager rating. Changes are recorded in the audit log.</p>
        )}
      </section>
    </div>
  );
}
