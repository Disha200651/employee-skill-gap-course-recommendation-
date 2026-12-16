"""Role skill demand and trend metadata.

Trend signals are loaded from ``data/role_trends.json``. Roles without explicit
metadata (for example HR-created roles or Kaggle-mapped roles) fall back to
rule-based tiers from role requirement weight and default skill momentum, so
every role still gets a complete demand-and-trend view.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..config import DATA_DIR

TIER_LABELS = {
    "core": "Core Requirement",
    "rising": "Rising / High-Demand",
    "nice": "Nice-to-Have",
}
MOMENTUM_LABELS = {
    "high_growth": "High Growth",
    "steady": "Steady",
    "foundational": "Foundational",
}

# Multiplier used for urgency and learning-path ordering.
TREND_MULTIPLIERS: dict[tuple[str, str], float] = {
    ("core", "high_growth"): 1.35,
    ("core", "steady"): 1.15,
    ("core", "foundational"): 1.10,
    ("rising", "high_growth"): 1.40,
    ("rising", "steady"): 1.25,
    ("rising", "foundational"): 1.18,
    ("nice", "high_growth"): 1.00,
    ("nice", "steady"): 0.85,
    ("nice", "foundational"): 0.78,
}

# Normalized 0-1 priority used by the trend-aware course recommender.
TREND_PRIORITY_SCORES: dict[tuple[str, str], float] = {
    ("core", "high_growth"): 1.00,
    ("core", "steady"): 0.80,
    ("core", "foundational"): 0.70,
    ("rising", "high_growth"): 1.00,
    ("rising", "steady"): 0.85,
    ("rising", "foundational"): 0.75,
    ("nice", "high_growth"): 0.55,
    ("nice", "steady"): 0.35,
    ("nice", "foundational"): 0.25,
}

DEFAULT_DEMAND_PCT = {
    "core": 85,
    "rising": 72,
    "nice": 55,
}


def is_high_priority_trend(tier: str, momentum: str) -> bool:
    """Required skills that are rising or high-growth are high-priority trend gaps."""
    return tier in {"core", "rising"} and (tier == "rising" or momentum == "high_growth")


def trend_multiplier(tier: str, momentum: str) -> float:
    return TREND_MULTIPLIERS.get((tier, momentum), 1.0)


def trend_priority_score(tier: str, momentum: str) -> float:
    return TREND_PRIORITY_SCORES.get((tier, momentum), 0.5)


def _role_code(role: dict[str, Any]) -> str:
    return str(role.get("code") or role.get("role_code") or "")


class TrendCatalog:
    """Loads role trend metadata and builds role-level demand overviews."""

    def __init__(self, trends_path: str | Path | None = None):
        self.path = Path(trends_path) if trends_path else DATA_DIR / "role_trends.json"
        self.version = "1.0"
        self.updated = ""
        self.tier_labels = dict(TIER_LABELS)
        self.momentum_labels = dict(MOMENTUM_LABELS)
        self.skill_momentum_defaults: dict[str, str] = {}
        self.roles: dict[str, dict[str, Any]] = {}
        if self.path.exists():
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            self.version = str(payload.get("version", "1.0"))
            self.updated = str(payload.get("updated", ""))
            self.tier_labels.update(payload.get("tier_labels", {}))
            self.momentum_labels.update(payload.get("momentum_labels", {}))
            self.skill_momentum_defaults = dict(payload.get("skill_momentum_defaults", {}))
            self.roles = dict(payload.get("roles", {}))

    @staticmethod
    def _rule_tier(is_required: bool, weight: float) -> str:
        if not is_required:
            return "nice"
        return "core" if float(weight or 0) >= 4 else "rising"

    def _default_momentum(self, skill_id: str, category: str = "") -> str:
        if skill_id in self.skill_momentum_defaults:
            return self.skill_momentum_defaults[skill_id]
        if category in {"Data & ML"}:
            return "high_growth"
        if category in {"Cloud & DevOps"}:
            return "steady"
        return "foundational"

    def skill_signal(
        self,
        role: dict[str, Any],
        *,
        skill_id: str,
        name: str,
        category: str = "",
        is_required: bool = True,
        weight: float = 3.0,
        target_proficiency: float = 3.0,
    ) -> dict[str, Any]:
        """Resolve demand tier and momentum for one skill in a role."""
        role_meta = self.roles.get(_role_code(role), {})
        meta_skills = role_meta.get("skills", {}) if isinstance(role_meta, dict) else {}
        explicit = meta_skills.get(name) or meta_skills.get(skill_id) or {}
        tier = str(explicit.get("tier") or self._rule_tier(is_required, weight)).strip()
        if tier not in TIER_LABELS:
            tier = self._rule_tier(is_required, weight)
        momentum = str(
            explicit.get("momentum") or self._default_momentum(skill_id, category)
        ).strip()
        if momentum not in MOMENTUM_LABELS:
            momentum = self._default_momentum(skill_id, category)
        demand_pct = explicit.get("demand_pct")
        if demand_pct is None:
            demand_pct = DEFAULT_DEMAND_PCT.get(tier, 60)
        return {
            "skill_id": skill_id,
            "name": name,
            "category": category,
            "is_required": bool(is_required),
            "weight": round(float(weight), 2),
            "target_proficiency": round(float(target_proficiency), 2),
            "demand_tier": tier,
            "demand_tier_label": self.tier_labels.get(tier, tier),
            "trend_momentum": momentum,
            "trend_momentum_label": self.momentum_labels.get(momentum, momentum),
            "demand_pct": int(round(float(demand_pct))),
            "note": str(explicit.get("note") or ""),
            "trend_multiplier": trend_multiplier(tier, momentum),
            "trend_priority_score": trend_priority_score(tier, momentum),
            "is_high_priority_trend": is_high_priority_trend(tier, momentum),
        }

    def build_role_trends(
        self,
        role: dict[str, Any],
        *,
        effective_skills: dict[str, dict[str, Any]] | None = None,
        gaps_by_skill: dict[str, dict[str, Any]] | None = None,
        matched_ids: set[str] | None = None,
    ) -> dict[str, Any]:
        """Build the complete role demand/trend view, optionally annotated with an employee."""
        effective_skills = effective_skills or {}
        gaps_by_skill = gaps_by_skill or {}
        matched_ids = matched_ids or set()
        role_meta = self.roles.get(_role_code(role), {})
        rows: list[dict[str, Any]] = []
        seen: set[str] = set()

        for requirement in role.get("required_skills", []) or []:
            skill_id = str(requirement.get("skill_id") or "")
            if not skill_id or skill_id in seen:
                continue
            seen.add(skill_id)
            name = str(requirement.get("name") or skill_id)
            category = str(requirement.get("category") or "")
            signal = self.skill_signal(
                role,
                skill_id=skill_id,
                name=name,
                category=category,
                is_required=True,
                weight=float(requirement.get("weight", 3)),
                target_proficiency=float(requirement.get("target_proficiency", 3)),
            )
            rows.append(self._decorate_row(signal, effective_skills, gaps_by_skill, matched_ids))

        for preferred in role.get("preferred_skills", []) or []:
            skill_id = str(preferred.get("skill_id") or "")
            if not skill_id or skill_id in seen:
                continue
            seen.add(skill_id)
            name = str(preferred.get("name") or skill_id)
            category = str(preferred.get("category") or "")
            signal = self.skill_signal(
                role,
                skill_id=skill_id,
                name=name,
                category=category,
                is_required=False,
                weight=2.0,
                target_proficiency=3.0,
            )
            rows.append(self._decorate_row(signal, effective_skills, gaps_by_skill, matched_ids))

        tier_order = {"rising": 0, "core": 1, "nice": 2}
        rows.sort(
            key=lambda row: (
                tier_order.get(row["demand_tier"], 3),
                0 if row["is_required"] else 1,
                -row["demand_pct"],
                row["name"],
            )
        )
        high_priority = [
            {
                "skill_id": row["skill_id"],
                "name": row["name"],
                "demand_tier": row["demand_tier"],
                "demand_tier_label": row["demand_tier_label"],
                "trend_momentum": row["trend_momentum"],
                "trend_momentum_label": row["trend_momentum_label"],
                "urgency": row.get("urgency", ""),
                "urgency_score": row.get("urgency_score", 0.0),
                "note": row.get("note", ""),
            }
            for row in rows
            if row.get("is_gap") and row.get("is_high_priority_trend")
        ]

        tier_counts = {key: 0 for key in TIER_LABELS}
        momentum_counts = {key: 0 for key in MOMENTUM_LABELS}
        for row in rows:
            tier_counts[row["demand_tier"]] = tier_counts.get(row["demand_tier"], 0) + 1
            momentum_counts[row["trend_momentum"]] = momentum_counts.get(row["trend_momentum"], 0) + 1

        return {
            "role_id": role.get("id"),
            "role_code": _role_code(role),
            "role_title": role.get("title", ""),
            "outlook": str(role_meta.get("outlook") or "Demand signals are derived from role weights and skill momentum."),
            "market_growth_pct": float(role_meta.get("market_growth_pct") or 0.0),
            "metadata_version": self.version,
            "updated": self.updated,
            "skills": rows,
            "high_priority_trend_gaps": high_priority,
            "tier_counts": tier_counts,
            "momentum_counts": momentum_counts,
        }

    @staticmethod
    def _decorate_row(
        signal: dict[str, Any],
        effective_skills: dict[str, dict[str, Any]],
        gaps_by_skill: dict[str, dict[str, Any]],
        matched_ids: set[str],
    ) -> dict[str, Any]:
        skill_id = signal["skill_id"]
        skill = effective_skills.get(skill_id)
        current = float(skill.get("effective_proficiency", skill.get("proficiency", 0.0))) if skill else 0.0
        gap = gaps_by_skill.get(skill_id)
        if gap is not None:
            status = "gap"
        elif skill_id in matched_ids:
            status = "matched"
        elif skill is not None:
            status = "present"
        else:
            status = "not_started"
        return {
            **signal,
            "current_proficiency": round(current, 2),
            "status": status,
            "is_gap": gap is not None,
            "urgency": gap.get("urgency", "") if gap else "",
            "urgency_score": float(gap.get("urgency_score", 0.0)) if gap else 0.0,
            "gap_type": gap.get("gap_type") if gap else None,
        }
