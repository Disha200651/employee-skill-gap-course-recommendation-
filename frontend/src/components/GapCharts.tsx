import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  PolarAngleAxis,
  RadialBar,
  RadialBarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { GapAnalysis } from "../api/client";

const TOOLTIP_STYLE = {
  borderRadius: 12,
  border: "1px solid #e7e2da",
  boxShadow: "0 8px 24px rgba(28, 25, 23, 0.08)",
  fontSize: 12,
  background: "#ffffff",
  color: "#1c1917",
};

const TOOLTIP_LABEL_STYLE = {
  color: "#1c1917",
  fontWeight: 700,
  marginBottom: 2,
};

const TOOLTIP_ITEM_STYLE = {
  color: "#57534e",
  fontSize: 12,
};

function shortName(name: string): string {
  return name.length > 15 ? `${name.slice(0, 14)}…` : name;
}

export default function GapCharts({ analysis }: { analysis: GapAnalysis }) {
  const { readiness_pct, stats, gap_skills } = analysis;
  const gaugeData = [{ name: "Readiness", value: Math.max(0, Math.min(100, readiness_pct)) }];
  const readinessColor = readiness_pct >= 85 ? "#15803d" : readiness_pct >= 60 ? "#0f766e" : "#c2410c";

  const barData = gap_skills.slice(0, 8).map((gap) => ({
    name: shortName(gap.name),
    fullName: gap.name,
    Required: gap.target_proficiency,
    Current: gap.current_proficiency,
  }));

  return (
    <section className="card chart-card">
      <div className="section-head">
        <div>
          <p className="eyebrow">Skill gap</p>
          <h2>Readiness breakdown</h2>
        </div>
        <span className="badge badge-neutral">{stats.total_required} required skills</span>
      </div>

      <div className="chart-grid">
        <div className="gauge-panel">
          <div
            className="gauge-wrap"
            role="img"
            aria-label={`Role readiness ${readiness_pct.toFixed(1)} percent`}
          >
            <ResponsiveContainer width="100%" height={216}>
              <RadialBarChart
                cx="50%"
                cy="50%"
                innerRadius="74%"
                outerRadius="100%"
                barSize={14}
                data={gaugeData}
                startAngle={90}
                endAngle={-270}
              >
                <PolarAngleAxis type="number" domain={[0, 100]} angleAxisId={0} tick={false} />
                <RadialBar
                  background={{ fill: "#f0ece5" }}
                  dataKey="value"
                  angleAxisId={0}
                  cornerRadius={10}
                  fill={readinessColor}
                  isAnimationActive={false}
                />
              </RadialBarChart>
            </ResponsiveContainer>
            <div className="gauge-center">
              <strong>{readiness_pct.toFixed(1)}%</strong>
              <span>Ready</span>
            </div>
          </div>
          <div className="coverage-legend">
            <div>
              <span className="dot dot-emerald" />
              <span>Matched</span>
              <strong>{stats.matched_count}</strong>
            </div>
            <div>
              <span className="dot dot-terracotta" />
              <span>Gaps</span>
              <strong>{stats.gap_count}</strong>
            </div>
          </div>
        </div>

        <div className="bar-panel">
          {barData.length === 0 ? (
            <div className="chart-empty">
              <span className="empty-mark empty-mark-success">✓</span>
              <strong>No skill gaps</strong>
              <span>All required skills meet the target level.</span>
            </div>
          ) : (
            <>
              <div className="bar-legend" aria-hidden="true">
                <span>
                  <i className="swatch swatch-sand" />
                  Required
                </span>
                <span>
                  <i className="swatch swatch-emerald" />
                  Current
                </span>
              </div>
              <ResponsiveContainer width="100%" height={248}>
                <BarChart
                  data={barData}
                  margin={{ top: 8, right: 6, left: -24, bottom: 2 }}
                  barGap={4}
                >
                  <CartesianGrid vertical={false} stroke="#efeae2" />
                  <XAxis
                    dataKey="name"
                    tickLine={false}
                    axisLine={false}
                    interval={0}
                    tick={{ fill: "#78716c", fontSize: 11 }}
                    angle={barData.length > 4 ? -18 : 0}
                    textAnchor={barData.length > 4 ? "end" : "middle"}
                    height={barData.length > 4 ? 52 : 32}
                  />
                  <YAxis
                    domain={[0, 5]}
                    ticks={[0, 1, 2, 3, 4, 5]}
                    tickLine={false}
                    axisLine={false}
                    tick={{ fill: "#a8a29e", fontSize: 11 }}
                  />
                  <Tooltip
                    contentStyle={TOOLTIP_STYLE}
                    labelStyle={TOOLTIP_LABEL_STYLE}
                    itemStyle={TOOLTIP_ITEM_STYLE}
                    cursor={{ fill: "#faf8f5" }}
                    formatter={(value, name) => [`${Number(value)} / 5`, String(name)]}
                  />
                  <Bar
                    dataKey="Required"
                    fill="#e7d6c6"
                    radius={[6, 6, 0, 0]}
                    maxBarSize={26}
                    isAnimationActive={false}
                  />
                  <Bar
                    dataKey="Current"
                    radius={[6, 6, 0, 0]}
                    maxBarSize={26}
                    isAnimationActive={false}
                  >
                    {barData.map((entry) => (
                      <Cell key={entry.fullName} fill="#0f766e" />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
