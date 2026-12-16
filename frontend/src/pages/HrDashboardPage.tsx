import { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  api,
  getErrorMessage,
  type AuditLogEntry,
  type BuildVsHireResult,
  type ClustersResult,
  type EvaluationMetrics,
  type WorkforceAnalytics,
} from "../api/client";
import {
  EmptyState,
  ErrorBanner,
  PanelSkeleton,
  Spinner,
  SuccessBanner,
} from "../components/Feedback";

type HrTab = "analytics" | "build" | "models" | "audit";

const AXIS_TICK = { fill: "#78716c", fontSize: 11 };
const GRID_STROKE = "#efeae2";
const PIE_COLORS = ["#0f766e", "#d97706", "#c2410c", "#57534e", "#7c9a92"];

const TOOLTIP_STYLE = {
  borderRadius: 12,
  border: "1px solid #e7e2da",
  boxShadow: "0 8px 24px rgba(28, 25, 23, 0.08)",
  fontSize: 12,
  background: "#ffffff",
  color: "#1c1917",
};

export default function HrDashboardPage() {
  const [tab, setTab] = useState<HrTab>("analytics");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Workforce analytics
  const [analytics, setAnalytics] = useState<WorkforceAnalytics | null>(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(false);
  const [analyticsLoaded, setAnalyticsLoaded] = useState(false);

  // Build vs Hire
  const [buildResult, setBuildResult] = useState<BuildVsHireResult | null>(null);
  const [roleId, setRoleId] = useState<number | "">("");
  const [threshold, setThreshold] = useState(70);
  const [buildLoading, setBuildLoading] = useState(false);
  const [buildLoaded, setBuildLoaded] = useState(false);

  // Models & segmentation
  const [metrics, setMetrics] = useState<EvaluationMetrics | null>(null);
  const [clusters, setClusters] = useState<ClustersResult | null>(null);
  const [modelsLoading, setModelsLoading] = useState(false);
  const [modelsLoaded, setModelsLoaded] = useState(false);

  // Audit logs
  const [logs, setLogs] = useState<AuditLogEntry[] | null>(null);
  const [logsLoading, setLogsLoading] = useState(false);

  const loadAnalytics = useCallback(async () => {
    setAnalyticsLoading(true);
    setError("");
    try {
      const result = await api.getWorkforceAnalytics();
      setAnalytics(result);
      setAnalyticsLoaded(true);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setAnalyticsLoading(false);
    }
  }, []);

  const loadBuild = useCallback(async (selectedRole: number | "", thresholdPct: number) => {
    setBuildLoading(true);
    setError("");
    try {
      const result = await api.getBuildVsHire(selectedRole === "" ? null : selectedRole, thresholdPct);
      setBuildResult(result);
      setBuildLoaded(true);
      if (selectedRole === "") {
        setRoleId(result.role?.id ?? "");
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBuildLoading(false);
    }
  }, []);

  const loadModels = useCallback(async () => {
    setModelsLoading(true);
    setError("");
    try {
      const [metricResult, clusterResult] = await Promise.all([
        api.evaluationMetrics(),
        api.getClusters(),
      ]);
      setMetrics(metricResult);
      setClusters(clusterResult);
      setModelsLoaded(true);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setModelsLoading(false);
    }
  }, []);

  const loadAudit = useCallback(async () => {
    setLogsLoading(true);
    setError("");
    try {
      const result = await api.getAuditLogs(80);
      setLogs(result);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLogsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (tab === "analytics" && !analyticsLoaded && !analyticsLoading) void loadAnalytics();
    if (tab === "build" && !buildLoaded && !buildLoading) void loadBuild(roleId, threshold);
    if (tab === "models" && !modelsLoaded && !modelsLoading) void loadModels();
    if (tab === "audit" && logs === null && !logsLoading) void loadAudit();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab]);

  function applyRole() {
    void loadBuild(roleId, threshold);
  }

  async function refreshAudit() {
    setNotice("");
    await loadAudit();
    setNotice("Audit log refreshed. This view is also recorded.");
  }

  const comparisonRows = metrics?.comparison
    ? [
        { key: "hybrid", label: "Hybrid (Content + Peer)", data: metrics.comparison.hybrid, tone: "hybrid" },
        { key: "content_only", label: "Content-Only", data: metrics.comparison.content_only, tone: "content" },
        { key: "most_popular", label: "Most-Popular Baseline", data: metrics.comparison.most_popular, tone: "popular" },
      ]
    : [];

  const comparisonChart = metrics?.comparison
    ? [
        {
          metric: "P@3",
          Hybrid: metrics.comparison.hybrid.precision_at_3,
          "Content-Only": metrics.comparison.content_only.precision_at_3,
          "Most-Popular": metrics.comparison.most_popular.precision_at_3,
        },
        {
          metric: "P@5",
          Hybrid: metrics.comparison.hybrid.precision_at_5,
          "Content-Only": metrics.comparison.content_only.precision_at_5,
          "Most-Popular": metrics.comparison.most_popular.precision_at_5,
        },
        {
          metric: "R@5",
          Hybrid: metrics.comparison.hybrid.recall_at_5,
          "Content-Only": metrics.comparison.content_only.recall_at_5,
          "Most-Popular": metrics.comparison.most_popular.recall_at_5,
        },
        {
          metric: "NDCG@5",
          Hybrid: metrics.comparison.hybrid.ndcg_at_5,
          "Content-Only": metrics.comparison.content_only.ndcg_at_5,
          "Most-Popular": metrics.comparison.most_popular.ndcg_at_5,
        },
      ]
    : [];

  return (
    <div>
      <div className="page-head">
        <div>
          <p className="eyebrow">HR workspace</p>
          <h1>Workforce &amp; model insights</h1>
        </div>
        <span className="status-pill status-near">HR access · audited</span>
      </div>

      <div className="tabs" role="tablist" aria-label="HR dashboard sections">
        {(
          [
            { id: "analytics", label: "Workforce analytics" },
            { id: "build", label: "Build vs hire" },
            { id: "models", label: "Model & segmentation" },
            { id: "audit", label: "Governance & audit" },
          ] as { id: HrTab; label: string }[]
        ).map((item) => (
          <button
            type="button"
            key={item.id}
            role="tab"
            aria-selected={tab === item.id}
            className={`tab-btn ${tab === item.id ? "active" : ""}`}
            onClick={() => {
              setTab(item.id);
              setError("");
              setNotice("");
            }}
          >
            {item.label}
          </button>
        ))}
      </div>

      <ErrorBanner message={error} onDismiss={() => setError("")} />
      <SuccessBanner message={notice} onDismiss={() => setNotice("")} />

      {tab === "analytics" && (
        <>
          {analyticsLoading && !analytics ? (
            <PanelSkeleton rows={7} />
          ) : analytics ? (
            <>
              <div className="kpi-grid">
                <article className="card kpi-card kpi-emerald">
                  <span className="kpi-label">Total employees</span>
                  <div className="kpi-value-row">
                    <span className="kpi-value">{analytics.total_employees}</span>
                  </div>
                  <p className="kpi-note">
                    {analytics.total_departments} departments · {analytics.total_roles} job roles
                  </p>
                </article>
                <article className="card kpi-card kpi-emerald">
                  <span className="kpi-label">Average experience</span>
                  <div className="kpi-value-row">
                    <span className="kpi-value">{analytics.avg_experience.toFixed(1)}</span>
                    <span className="kpi-suffix">yrs</span>
                  </div>
                  <p className="kpi-note">Across all employees</p>
                </article>
                <article className="card kpi-card kpi-amber">
                  <span className="kpi-label">Average readiness</span>
                  <div className="kpi-value-row">
                    <span className="kpi-value">{analytics.avg_readiness.toFixed(1)}%</span>
                  </div>
                  <p className="kpi-note">{analytics.readiness_evaluated} employees with a target role</p>
                </article>
                <article className="card kpi-card kpi-terracotta">
                  <span className="kpi-label">Verified skills</span>
                  <div className="kpi-value-row">
                    <span className="kpi-value">{analytics.verified_skills}</span>
                  </div>
                  <p className="kpi-note">{analytics.total_skill_holdings} skill records in total</p>
                </article>
              </div>

              <div className="model-grid analytics-grid">
                <section className="card chart-card">
                  <div className="section-head">
                    <div>
                      <p className="eyebrow">Headcount</p>
                      <h2>Employees by department</h2>
                    </div>
                    <span className="badge badge-neutral">{analytics.total_employees} employees</span>
                  </div>
                  <div className="model-chart">
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart
                        data={analytics.by_department}
                        margin={{ top: 8, right: 8, left: -20, bottom: 0 }}
                      >
                        <CartesianGrid vertical={false} stroke={GRID_STROKE} />
                        <XAxis dataKey="department" tickLine={false} axisLine={false} tick={AXIS_TICK} />
                        <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={AXIS_TICK} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "#faf8f5" }} />
                        <Bar dataKey="employees" name="Employees" radius={[6, 6, 0, 0]} maxBarSize={38}>
                          {analytics.by_department.map((row) => (
                            <Cell key={row.department} fill="#0f766e" />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </section>

                <section className="card chart-card">
                  <div className="section-head">
                    <div>
                      <p className="eyebrow">Experience &amp; readiness</p>
                      <h2>Experience mix</h2>
                    </div>
                    <span className="badge badge-amber">{analytics.avg_experience.toFixed(1)} yrs avg</span>
                  </div>
                  <div className="analytics-donut-row">
                    <div className="model-chart analytics-donut">
                      <ResponsiveContainer width="100%" height={200}>
                        <PieChart>
                          <Pie
                            data={analytics.experience_bands}
                            dataKey="count"
                            nameKey="band"
                            innerRadius={52}
                            outerRadius={82}
                            paddingAngle={3}
                            stroke="#ffffff"
                            strokeWidth={2}
                          >
                            {analytics.experience_bands.map((row, index) => (
                              <Cell key={row.band} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                            ))}
                          </Pie>
                          <Tooltip contentStyle={TOOLTIP_STYLE} />
                        </PieChart>
                      </ResponsiveContainer>
                    </div>
                    <div className="analytics-legend">
                      {analytics.experience_bands.map((row, index) => (
                        <div className="analytics-legend-row" key={row.band}>
                          <span
                            className="analytics-dot"
                            style={{ background: PIE_COLORS[index % PIE_COLORS.length] }}
                          />
                          <span>{row.band}</span>
                          <strong>{row.count}</strong>
                        </div>
                      ))}
                      <div className="analytics-readiness-list">
                        <span className="eyebrow">Readiness bands</span>
                        {analytics.readiness_bands.map((row) => (
                          <div className="analytics-legend-row" key={row.band}>
                            <span>{row.band}</span>
                            <strong>{row.count}</strong>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </section>
              </div>

              <div className="model-grid analytics-grid">
                <section className="card chart-card">
                  <div className="section-head">
                    <div>
                      <p className="eyebrow">Skills</p>
                      <h2>Top skills across employees</h2>
                    </div>
                    <span className="badge badge-neutral">By number of employees</span>
                  </div>
                  <div className="model-chart">
                    {analytics.top_skills.length > 0 ? (
                      <ResponsiveContainer width="100%" height={300}>
                        <BarChart
                          data={analytics.top_skills}
                          layout="vertical"
                          margin={{ top: 4, right: 18, left: 18, bottom: 0 }}
                        >
                          <CartesianGrid horizontal={false} stroke={GRID_STROKE} />
                          <XAxis type="number" allowDecimals={false} tickLine={false} axisLine={false} tick={AXIS_TICK} />
                          <YAxis
                            type="category"
                            dataKey="name"
                            width={104}
                            tickLine={false}
                            axisLine={false}
                            tick={{ fill: "#57534e", fontSize: 11 }}
                          />
                          <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "#faf8f5" }} />
                          <Bar
                            dataKey="employee_count"
                            name="Employees"
                            radius={[0, 6, 6, 0]}
                            maxBarSize={18}
                          >
                            {analytics.top_skills.map((row, index) => (
                              <Cell
                                key={row.skill_id}
                                fill={index < 3 ? "#0f766e" : index < 6 ? "#d97706" : "#c2410c"}
                              />
                            ))}
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    ) : (
                      <EmptyState title="No skills yet" hint="Employee skill data will show here." />
                    )}
                  </div>
                </section>

                <section className="card chart-card">
                  <div className="section-head">
                    <div>
                      <p className="eyebrow">Readiness</p>
                      <h2>Average readiness by department</h2>
                    </div>
                    <span className="badge badge-emerald">{analytics.avg_readiness.toFixed(1)}% overall</span>
                  </div>
                  <div className="model-chart">
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart
                        data={analytics.by_department.filter((row) => row.avg_readiness !== null)}
                        margin={{ top: 8, right: 8, left: -20, bottom: 0 }}
                      >
                        <CartesianGrid vertical={false} stroke={GRID_STROKE} />
                        <XAxis dataKey="department" tickLine={false} axisLine={false} tick={AXIS_TICK} />
                        <YAxis domain={[0, 100]} tickLine={false} axisLine={false} tick={AXIS_TICK} />
                        <Tooltip
                          contentStyle={TOOLTIP_STYLE}
                          cursor={{ fill: "#faf8f5" }}
                          formatter={(value, name) => [`${Number(value).toFixed(1)}%`, String(name)]}
                        />
                        <Bar
                          dataKey="avg_readiness"
                          name="Avg readiness"
                          radius={[6, 6, 0, 0]}
                          maxBarSize={38}
                        >
                          {analytics.by_department.map((row) => (
                            <Cell key={row.department} fill="#0f766e" />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <p className="field-hint">Readiness is measured against each employee&apos;s target role.</p>
                </section>
              </div>

              <section className="card chart-card">
                <div className="section-head">
                  <div>
                    <p className="eyebrow">Current roles</p>
                    <h2>Employees by current role</h2>
                  </div>
                  <span className="badge badge-neutral">
                    {analytics.by_current_role.length} current role titles
                  </span>
                </div>
                <div className="analytics-role-list">
                  {analytics.by_current_role.map((row) => {
                    const maxCount = Math.max(...analytics.by_current_role.map((item) => item.count), 1);
                    return (
                      <div className="analytics-role-row" key={row.role}>
                        <span className="analytics-role-name">{row.role}</span>
                        <div className="relevance-track mini-track analytics-role-track">
                          <span style={{ width: `${Math.max(4, (row.count / maxCount) * 100)}%` }} />
                        </div>
                        <strong>{row.count}</strong>
                      </div>
                    );
                  })}
                </div>
                <p className="field-hint">
                  Counts use the current role text in employee profiles. This is separate from the{" "}
                  {analytics.total_roles} job roles in the catalog.
                </p>
              </section>
            </>
          ) : (
            <EmptyState
              title="Workforce analytics unavailable"
              hint="Retry to reload the employee charts."
              action={
                <button type="button" className="btn btn-ghost btn-small" onClick={() => void loadAnalytics()}>
                  Retry
                </button>
              }
            />
          )}
        </>
      )}

      {tab === "build" && (
        <>
          <div className="card selector-bar">
            <label className="field field-inline">
              <span>Open role</span>
              <select
                value={roleId}
                onChange={(event) => setRoleId(event.target.value === "" ? "" : Number(event.target.value))}
                aria-label="Select role for build vs hire"
              >
                {(buildResult?.roles ?? []).map((role) => (
                  <option value={role.id} key={role.id}>
                    {role.title} · {role.code}
                  </option>
                ))}
              </select>
            </label>
            <label className="field field-inline threshold-field">
              <span>Internal readiness threshold · {threshold}%</span>
              <input
                type="range"
                min={40}
                max={95}
                step={5}
                value={threshold}
                onChange={(event) => setThreshold(Number(event.target.value))}
              />
            </label>
            <div className="selector-actions">
              <button
                type="button"
                className="btn btn-primary btn-small"
                onClick={applyRole}
                disabled={buildLoading}
              >
                {buildLoading ? (
                  <>
                    <Spinner size={14} /> Analyzing…
                  </>
                ) : (
                  "Run analyzer"
                )}
              </button>
            </div>
          </div>

          {buildLoading && !buildResult ? (
            <PanelSkeleton rows={6} />
          ) : buildResult ? (
            <>
              <section
                className={`card decision-card ${
                  buildResult.recommendation === "Build Internally" ? "decision-build" : "decision-hire"
                }`}
              >
                <div>
                  <p className="eyebrow">Recommendation</p>
                  <h2>{buildResult.recommendation}</h2>
                  <p className="decision-reason">{buildResult.reason}</p>
                </div>
                <div className="decision-meta">
                  <span className="badge badge-neutral">
                    {buildResult.role?.title} · {buildResult.role?.seniority_level}
                  </span>
                  <span className="badge badge-amber">Threshold {buildResult.threshold_pct}%</span>
                  <span className="badge badge-emerald">{buildResult.candidates.length} internal candidates</span>
                </div>
              </section>

              <section className="card table-card">
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Rank</th>
                        <th scope="col">Internal candidate</th>
                        <th scope="col">Readiness</th>
                        <th scope="col">Missing core skills</th>
                        <th scope="col">Upskilling</th>
                        <th scope="col">Top gap</th>
                      </tr>
                    </thead>
                    <tbody>
                      {buildResult.candidates.map((candidate, index) => (
                        <tr key={candidate.employee_id}>
                          <td className="num nowrap">{index + 1}</td>
                          <td>
                            <span className="cell-title">{candidate.name}</span>
                            <span className="cell-sub">
                              {candidate.code} · {candidate.current_role} · {candidate.department}
                            </span>
                          </td>
                          <td>
                            <div className="readiness-cell">
                              <strong>{candidate.readiness_pct.toFixed(1)}%</strong>
                              <div className="relevance-track mini-track">
                                <span style={{ width: `${Math.max(2, candidate.readiness_pct)}%` }} />
                              </div>
                            </div>
                          </td>
                          <td>
                            {candidate.missing_core_skills.length > 0 ? (
                              <div className="table-pills">
                                {candidate.missing_core_skills.map((skill) => (
                                  <span className="skill-pill skill-pill-gap" key={skill}>
                                    {skill}
                                  </span>
                                ))}
                              </div>
                            ) : (
                              <span className="muted-line">None</span>
                            )}
                          </td>
                          <td className="num nowrap">
                            {candidate.estimated_weeks} wk
                            <span className="cell-sub">{candidate.estimated_upskilling_hours}h total</span>
                          </td>
                          <td>{candidate.top_gap ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          ) : (
            <EmptyState title="No build vs hire data" hint="Select a role and run the analyzer." />
          )}
        </>
      )}

      {tab === "models" && (
        <>
          {modelsLoading && !metrics ? (
            <PanelSkeleton rows={7} />
          ) : metrics && clusters ? (
            <>
              <div className="kpi-grid">
                <article className="card kpi-card kpi-emerald">
                  <span className="kpi-label">Hybrid NDCG@5</span>
                  <div className="kpi-value-row">
                    <span className="kpi-value">
                      {metrics.comparison?.hybrid.ndcg_at_5.toFixed(3) ?? metrics.ndcg_at_5?.toFixed(3) ?? "—"}
                    </span>
                  </div>
                  <p className="kpi-note">Benchmark v{metrics.benchmark_version} · {metrics.cases_count} cases</p>
                </article>
                <article className="card kpi-card kpi-emerald">
                  <span className="kpi-label">Hybrid P@3 / P@5</span>
                  <div className="kpi-value-row">
                    <span className="kpi-value">{metrics.precision_at_3.toFixed(2)}</span>
                    <span className="kpi-suffix">/ {metrics.precision_at_5.toFixed(2)}</span>
                  </div>
                  <p className="kpi-note">MRR {metrics.mrr.toFixed(2)}</p>
                </article>
                <article className="card kpi-card kpi-amber">
                  <span className="kpi-label">K-Means silhouette</span>
                  <div className="kpi-value-row">
                    <span className="kpi-value">{clusters.silhouette_score.toFixed(3)}</span>
                  </div>
                  <p className="kpi-note">k = {clusters.k} across {clusters.n_employees} employees</p>
                </article>
                <article className="card kpi-card kpi-terracotta">
                  <span className="kpi-label">Peer interactions</span>
                  <div className="kpi-value-row">
                    <span className="kpi-value">72</span>
                  </div>
                  <p className="kpi-note">Enrollments, completions, ratings in seed data</p>
                </article>
              </div>

              <section className="card chart-card">
                <div className="section-head">
                  <div>
                    <p className="eyebrow">Model evaluation</p>
                    <h2>Hybrid vs baselines</h2>
                  </div>
                  <span className="badge badge-neutral">Live benchmark</span>
                </div>
                <div className="model-grid">
                  <div className="table-scroll">
                    <table className="data-table comparison-table">
                      <thead>
                        <tr>
                          <th scope="col">Model</th>
                          <th scope="col">P@3</th>
                          <th scope="col">P@5</th>
                          <th scope="col">R@5</th>
                          <th scope="col">NDCG@5</th>
                          <th scope="col">MRR</th>
                        </tr>
                      </thead>
                      <tbody>
                        {comparisonRows.map((row) => (
                          <tr key={row.key} className={`comparison-row comparison-${row.tone}`}>
                            <td>
                              <span className="cell-title">{row.label}</span>
                            </td>
                            <td className="num">{row.data.precision_at_3.toFixed(3)}</td>
                            <td className="num">{row.data.precision_at_5.toFixed(3)}</td>
                            <td className="num">{row.data.recall_at_5.toFixed(3)}</td>
                            <td className="num">{row.data.ndcg_at_5.toFixed(3)}</td>
                            <td className="num">{row.data.mrr.toFixed(3)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="model-chart">
                    <ResponsiveContainer width="100%" height={250}>
                      <BarChart data={comparisonChart} margin={{ top: 6, right: 4, left: -22, bottom: 0 }}>
                        <CartesianGrid vertical={false} stroke={GRID_STROKE} />
                        <XAxis dataKey="metric" tickLine={false} axisLine={false} tick={AXIS_TICK} />
                        <YAxis domain={[0, 1]} tickLine={false} axisLine={false} tick={AXIS_TICK} />
                        <Tooltip
                          contentStyle={{
                            borderRadius: 12,
                            border: "1px solid #e7e2da",
                            boxShadow: "0 8px 24px rgba(28, 25, 23, 0.08)",
                            fontSize: 12,
                            background: "#ffffff",
                            color: "#1c1917",
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: 11 }} />
                        <Bar dataKey="Hybrid" fill="#0f766e" radius={[5, 5, 0, 0]} maxBarSize={18} />
                        <Bar dataKey="Content-Only" fill="#d97706" radius={[5, 5, 0, 0]} maxBarSize={18} />
                        <Bar dataKey="Most-Popular" fill="#c2410c" radius={[5, 5, 0, 0]} maxBarSize={18} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </section>

              <section className="card chart-card">
                <div className="section-head">
                  <div>
                    <p className="eyebrow">K-Means diagnostics</p>
                    <h2>Elbow curve &amp; silhouette by K</h2>
                  </div>
                  <span className="badge badge-emerald">Silhouette {clusters.silhouette_score.toFixed(3)}</span>
                </div>
                <div className="model-grid">
                  <div className="model-chart">
                    <ResponsiveContainer width="100%" height={230}>
                      <LineChart data={clusters.elbow} margin={{ top: 8, right: 8, left: -22, bottom: 0 }}>
                        <CartesianGrid vertical={false} stroke={GRID_STROKE} />
                        <XAxis dataKey="k" tickLine={false} axisLine={false} tick={AXIS_TICK} />
                        <YAxis tickLine={false} axisLine={false} tick={AXIS_TICK} />
                        <Tooltip
                          contentStyle={{
                            borderRadius: 12,
                            border: "1px solid #e7e2da",
                            background: "#ffffff",
                            color: "#1c1917",
                            fontSize: 12,
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: 11 }} />
                        <Line type="monotone" dataKey="inertia" stroke="#0f766e" strokeWidth={2} dot={{ r: 3 }} />
                        <Line type="monotone" dataKey="silhouette" stroke="#c2410c" strokeWidth={2} dot={{ r: 3 }} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="cluster-list">
                    {clusters.clusters.map((cluster) => (
                      <article className="cluster-card" key={cluster.cluster_id}>
                        <div>
                          <strong>{cluster.label}</strong>
                          <small>
                            {cluster.size} employee{cluster.size === 1 ? "" : "s"} · cluster {cluster.cluster_id + 1}
                          </small>
                        </div>
                        <div className="pill-wrap">
                          {cluster.top_domains.slice(0, 3).map((domain) => (
                            <span className="skill-pill skill-pill-soft" key={domain.domain}>
                              {domain.domain} {domain.avg_proficiency.toFixed(1)}
                            </span>
                          ))}
                        </div>
                      </article>
                    ))}
                  </div>
                </div>
                <p className="field-hint">{clusters.explanation}</p>
              </section>

              <section className="card provenance-card">
                <div>
                  <p className="eyebrow">Data transparency</p>
                  <h2>Provenance notice</h2>
                </div>
                <p className="muted-line">
                  Skill and job-role catalog records combine curated examples with public Kaggle job-role and course
                  datasets mapped into the canonical taxonomy. Peer interactions (72 completions/enrollments/ratings)
                  are synthetic seed data for demonstrating collaborative filtering and K-Means segmentation. Skill
                  data is scoped to L&amp;D upskilling; HR and manager views and updates are written to the audit log.
                </p>
              </section>
            </>
          ) : (
            <EmptyState
              title="Model insights unavailable"
              hint="Retry to recompute live metrics and clusters."
              action={
                <button type="button" className="btn btn-ghost btn-small" onClick={() => void loadModels()}>
                  Retry
                </button>
              }
            />
          )}
        </>
      )}

      {tab === "audit" && (
        <section className="card audit-card">
          <div className="section-head">
            <div>
              <p className="eyebrow">Governance</p>
              <h2>Audit log</h2>
            </div>
            <button
              type="button"
              className="btn btn-ghost btn-small"
              onClick={() => void refreshAudit()}
              disabled={logsLoading}
            >
              {logsLoading ? (
                <>
                  <Spinner size={14} /> Loading…
                </>
              ) : (
                "Refresh log"
              )}
            </button>
          </div>
          <p className="field-hint">
            Sensitive HR, manager, and skill-data views and updates are recorded. Skill data is used for L&amp;D
            upskilling with access logging.
          </p>
          {logsLoading && logs === null ? (
            <PanelSkeleton rows={6} />
          ) : logs && logs.length > 0 ? (
            <div className="table-scroll">
              <table className="data-table audit-table">
                <thead>
                  <tr>
                    <th scope="col">Time</th>
                    <th scope="col">Actor</th>
                    <th scope="col">Action</th>
                    <th scope="col">Resource</th>
                    <th scope="col">Details</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.map((entry) => (
                    <tr key={entry.id}>
                      <td className="nowrap cell-sub">
                        {entry.created_at ? new Date(entry.created_at).toLocaleString() : "—"}
                      </td>
                      <td>
                        <span className="cell-title">{entry.actor_name}</span>
                        <span className="cell-sub">{entry.actor_role}</span>
                      </td>
                      <td>
                        <span className="audit-action">{entry.action}</span>
                      </td>
                      <td>
                        <span className="cell-title">{entry.resource_type || "—"}</span>
                        <span className="cell-sub">{entry.resource_id || "—"}</span>
                      </td>
                      <td>
                        <code className="audit-details">{JSON.stringify(entry.details)}</code>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState title="No audit entries yet" hint="Sensitive actions will appear here." />
          )}
        </section>
      )}
    </div>
  );
}
