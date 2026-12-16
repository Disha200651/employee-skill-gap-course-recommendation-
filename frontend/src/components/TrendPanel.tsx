import { useMemo, useState } from "react";
import type { RoleTrends, TrendSkill } from "../api/client";

type TrendFilter = "all" | "gaps" | "rising" | "nice";

function statusLabel(row: TrendSkill): string {
  if (row.is_gap) {
    if (row.gap_type === "missing") return "Gap · missing";
    return `Gap · ${row.current_proficiency}/${row.target_proficiency}`;
  }
  if (row.status === "matched") return "Matched";
  if (row.status === "present") return "On resume";
  if (!row.is_required) return "Preferred";
  return "To explore";
}

export default function TrendPanel({ trends }: { trends: RoleTrends }) {
  const [filter, setFilter] = useState<TrendFilter>("all");
  const filters: { id: TrendFilter; label: string; count: number }[] = [
    { id: "all", label: "All skills", count: trends.skills.length },
    { id: "gaps", label: "Gaps", count: trends.skills.filter((row) => row.is_gap).length },
    {
      id: "rising",
      label: "Rising",
      count: trends.skills.filter((row) => row.demand_tier === "rising").length,
    },
    {
      id: "nice",
      label: "Nice-to-have",
      count: trends.skills.filter((row) => row.demand_tier === "nice").length,
    },
  ];
  const rows = useMemo(
    () =>
      trends.skills.filter((row) => {
        if (filter === "gaps") return row.is_gap;
        if (filter === "rising") return row.demand_tier === "rising";
        if (filter === "nice") return row.demand_tier === "nice";
        return true;
      }),
    [trends.skills, filter],
  );

  return (
    <section className="card trend-card">
      <div className="section-head trend-head">
        <div>
          <p className="eyebrow">Role demand</p>
          <h2>Skill demand &amp; trend</h2>
        </div>
        {trends.market_growth_pct > 0 && (
          <span className="badge badge-emerald">↗ {trends.market_growth_pct.toFixed(1)}% role growth</span>
        )}
      </div>

      <p className="trend-outlook">{trends.outlook}</p>

      {trends.high_priority_trend_gaps.length > 0 && (
        <div className="trend-highlights">
          <span className="closes-label">High-priority trend gaps</span>
          <div className="pill-wrap">
            {trends.high_priority_trend_gaps.map((gap) => (
              <span
                className="trend-gap-pill"
                key={gap.skill_id}
                title={`${gap.note} · ${gap.demand_tier_label} · ${gap.trend_momentum_label}`}
              >
                {gap.name}
                <small>{gap.urgency || gap.trend_momentum_label}</small>
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="trend-filters" role="group" aria-label="Filter skills by demand">
        {filters.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`trend-filter ${filter === item.id ? "active" : ""}`}
            aria-pressed={filter === item.id}
            onClick={() => setFilter(item.id)}
          >
            {item.label}
            <span>{item.count}</span>
          </button>
        ))}
      </div>

      {rows.length === 0 ? (
        <p className="muted-line trend-empty">
          {filter === "gaps" ? "No gaps in this view." : "No skills match this filter."}
        </p>
      ) : (
        <div className="trend-grid">
          {rows.map((row) => (
            <article
              className={`trend-row ${row.is_gap ? "trend-row-gap" : ""}`}
              key={row.skill_id}
              title={row.note || `${row.demand_pct}% market demand`}
            >
              <div className="trend-row-top">
                <strong>{row.name}</strong>
                <span className={`tier-badge tier-${row.demand_tier}`}>{row.demand_tier_label}</span>
              </div>
              <div className="trend-row-meta">
                <span className={`momentum momentum-${row.trend_momentum}`}>
                  <i aria-hidden="true" />
                  {row.trend_momentum_label}
                </span>
                <span className={`trend-status ${row.is_gap ? "trend-status-gap" : ""}`}>
                  {statusLabel(row)}
                </span>
              </div>
              <div
                className="trend-meter"
                role="img"
                aria-label={`${row.demand_pct} percent demand`}
              >
                <span style={{ width: `${Math.max(4, Math.min(100, row.demand_pct))}%` }} />
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
