"""Role-calibrated skill-gap analysis with trends, pacing, and TF-IDF similarity."""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .normalizer import SkillNormalizer, category_to_domain, proficiency_label
from .proficiency import apply_verification
from .questionnaire import DEFAULT_WEEKLY_HOURS, QuestionnaireCatalog
from .trends import TrendCatalog


def topological_gap_order(
    ordered_gaps: list[dict[str, Any]],
    normalizer: SkillNormalizer,
    prefer_foundation: bool = False,
) -> list[dict[str, Any]]:
    """Keep priority order while placing prerequisite skills before dependents."""
    by_id = {str(gap["skill_id"]): gap for gap in ordered_gaps}
    original_index = {str(gap["skill_id"]): idx for idx, gap in enumerate(ordered_gaps)}
    if len(by_id) <= 1:
        return list(ordered_gaps)
    indegree: dict[str, int] = {skill_id: 0 for skill_id in by_id}
    dependents: dict[str, list[str]] = {skill_id: [] for skill_id in by_id}
    for skill_id in by_id:
        for prereq in normalizer.prerequisites(skill_id):
            if prereq in by_id:
                indegree[skill_id] += 1
                dependents[prereq].append(skill_id)
    if prefer_foundation:
        # Low weekly time: prerequisite gaps that unlock foundation gaps also count as foundation.
        foundation_targets = [
            skill_id for skill_id, gap in by_id.items() if gap.get("learning_phase") == "Foundation"
        ]
        stack = list(foundation_targets)
        seen_foundation: set[str] = set()
        while stack:
            current = stack.pop()
            if current in seen_foundation:
                continue
            seen_foundation.add(current)
            for prereq in normalizer.prerequisites(current):
                if prereq in by_id:
                    by_id[prereq]["learning_phase"] = "Foundation"
                    stack.append(prereq)
    ready = sorted([sid for sid, degree in indegree.items() if degree == 0], key=lambda sid: original_index[sid])
    result: list[dict[str, Any]] = []
    visited: set[str] = set()
    while ready:
        current = ready.pop(0)
        if current in visited:
            continue
        visited.add(current)
        result.append(by_id[current])
        for child in dependents.get(current, []):
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
        ready.sort(key=lambda sid: original_index[sid])
    if len(result) < len(ordered_gaps):
        for gap in ordered_gaps:
            skill_id = str(gap["skill_id"])
            if skill_id not in visited:
                result.append(gap)
    return result


def tfidf_pairwise_cosine(text_a: str, text_b: str) -> float:
    """TF-IDF cosine similarity for two documents, bounded to [0, 1]."""
    if not str(text_a or "").strip() or not str(text_b or "").strip():
        return 0.0
    vectorizer = TfidfVectorizer(
        lowercase=True,
        stop_words="english",
        ngram_range=(1, 2),
        sublinear_tf=True,
    )
    try:
        matrix = vectorizer.fit_transform([str(text_a), str(text_b)])
    except ValueError:
        return 0.0
    similarity = float(cosine_similarity(matrix[0:1], matrix[1:2])[0][0])
    return round(float(np.clip(similarity, 0.0, 1.0)), 4)


def employee_profile_text(employee: dict[str, Any], skills: list[dict[str, Any]]) -> str:
    parts = [
        str(employee.get("current_role") or ""),
        str(employee.get("qualifications") or ""),
    ]
    for skill in skills:
        parts.append(str(skill.get("name") or ""))
        parts.append(str(skill.get("category") or ""))
    return " ".join(part for part in parts if part).strip()


def role_profile_text(role: dict[str, Any]) -> str:
    parts = [
        str(role.get("title") or ""),
        str(role.get("department") or ""),
        str(role.get("seniority_level") or ""),
        str(role.get("summary") or ""),
    ]
    for item in role.get("required_skills", []) or []:
        weight = max(1, min(int(float(item.get("weight", 1))), 5))
        parts.extend([str(item.get("name") or "")] * weight)
        parts.append(str(item.get("category") or ""))
    for item in role.get("preferred_skills", []) or []:
        parts.append(str(item.get("name") or ""))
    return " ".join(part for part in parts if part).strip()


def _urgency_label(score: float) -> str:
    if score >= 18:
        return "Critical"
    if score >= 10:
        return "High"
    if score >= 5:
        return "Medium"
    return "Steady"


class GapEngine:
    """Compare a candidate profile with a weighted role using calibration and trends."""

    def __init__(
        self,
        normalizer: SkillNormalizer | None = None,
        trend_catalog: TrendCatalog | None = None,
        questionnaire_catalog: QuestionnaireCatalog | None = None,
    ):
        self.normalizer = normalizer or SkillNormalizer()
        self.trend_catalog = trend_catalog or TrendCatalog()
        self.questionnaire_catalog = questionnaire_catalog or QuestionnaireCatalog(normalizer=self.normalizer)

    def _employee_skills(
        self, employee: dict[str, Any], normalized_skills: list[dict[str, Any]] | None
    ) -> list[dict[str, Any]]:
        if normalized_skills is not None:
            return normalized_skills
        if employee.get("normalized_skills"):
            return list(employee["normalized_skills"])
        return self.normalizer.parse_raw_skills(employee.get("raw_skills", ""))

    def _apply_verification_fields(
        self,
        items: list[dict[str, Any]],
        verifications: dict[str, dict[str, Any]],
    ) -> None:
        for item in items:
            skill_id = str(item.get("skill_id") or "")
            base_claim = float(item.get("proficiency") or 0.0)
            calibrated_value = float(item.get("effective_proficiency") or 0.0)
            record = verifications.get(skill_id)
            effective, badges = apply_verification(calibrated_value, record)
            item["domain"] = item.get("domain") or self.normalizer.skill_domain(skill_id)
            item["verified_effective_proficiency"] = round(effective, 2)
            item["effective_proficiency"] = round(effective, 2)
            item["calibration_delta"] = round(effective - base_claim, 2)
            item["manager_rating"] = record.get("manager_rating") if record else None
            item["assessment_score"] = record.get("assessment_score") if record else None
            item["verification_badges"] = badges if record else []

    def _effective_skill_maps(
        self,
        skills: list[dict[str, Any]],
        skill_evidence: dict[str, float],
        verifications: dict[str, dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, Any]]]:
        """Return calibrated resume skills, effective map (incl. partial credit), and partial list."""
        verifications = verifications or {}
        calibrated = self.questionnaire_catalog.calibrate_skills(skills, skill_evidence)
        base_ids = {str(item["skill_id"]) for item in skills}
        virtual: list[dict[str, Any]] = []
        for skill_id in skill_evidence:
            if skill_id in base_ids or skill_id not in self.normalizer.skills:
                continue
            skill = self.normalizer.get_skill(skill_id)
            virtual.append(
                {
                    "skill_id": skill_id,
                    "name": skill["name"],
                    "category": skill["category"],
                    "domain": skill.get("domain") or category_to_domain(skill["category"]),
                    "proficiency": 0.0,
                    "normalized_proficiency": 0.0,
                    "proficiency_level": "Beginner",
                    "raw": None,
                    "match_method": "questionnaire",
                    "match_score": None,
                }
            )
        calibrated_virtual = self.questionnaire_catalog.calibrate_skills(virtual, skill_evidence)
        self._apply_verification_fields(calibrated, verifications)
        self._apply_verification_fields(calibrated_virtual, verifications)
        partial_credit = [
            {
                "skill_id": item["skill_id"],
                "name": item["name"],
                "effective_proficiency": item["effective_proficiency"],
                "evidence_score": item.get("evidence_score", 0.0),
            }
            for item in calibrated_virtual
            if float(item["effective_proficiency"]) > 0
        ]
        effective_map: dict[str, dict[str, Any]] = {}
        for item in calibrated:
            effective_map[item["skill_id"]] = item
        for item in calibrated_virtual:
            effective_map[item["skill_id"]] = item
        return calibrated, effective_map, partial_credit

    def compute(
        self,
        employee: dict[str, Any],
        role: dict[str, Any],
        normalized_skills: list[dict[str, Any]] | None = None,
        unmatched_skills: list[str] | None = None,
        answers: dict[str, str] | None = None,
        weekly_study_hours: float | None = None,
        verifications: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        skills = self._employee_skills(employee, normalized_skills)
        if unmatched_skills is None:
            unmatched_skills = self.normalizer.normalize_raw_skills(employee.get("raw_skills", ""))[
                "unmatched_skills"
            ]

        calibration = self.questionnaire_catalog.resolve(role, answers, weekly_study_hours)
        skill_evidence = calibration["skill_evidence"]
        calibrated_skills, effective_map, partial_credit = self._effective_skill_maps(
            skills, skill_evidence, verifications
        )
        base_map = {item["skill_id"]: item for item in skills}

        matched: list[dict[str, Any]] = []
        gaps: list[dict[str, Any]] = []
        preferred_matches: list[str] = []
        total_weight = 0.0
        earned_weight = 0.0

        for requirement in role.get("required_skills", []) or []:
            skill_id = requirement.get("skill_id")
            if not skill_id:
                continue
            skill = self.normalizer.get_skill(skill_id)
            weight = float(requirement.get("weight", 1))
            target = float(requirement.get("target_proficiency", 3))
            signal = self.trend_catalog.skill_signal(
                role,
                skill_id=skill_id,
                name=skill["name"],
                category=skill["category"],
                is_required=True,
                weight=weight,
                target_proficiency=target,
            )
            total_weight += weight
            base_skill = base_map.get(skill_id)
            effective_skill = effective_map.get(skill_id)
            base_current = float(base_skill["proficiency"]) if base_skill else 0.0
            current = float(effective_skill["effective_proficiency"]) if effective_skill else 0.0
            earned_weight += weight * min(current / target, 1.0) if target > 0 else weight

            verification_record = (verifications or {}).get(skill_id)
            base = {
                "skill_id": skill_id,
                "name": skill["name"],
                "category": skill["category"],
                "domain": skill.get("domain") or category_to_domain(skill["category"]),
                "weight": int(weight) if weight.is_integer() else weight,
                "target_proficiency": round(target, 2),
                "demand_tier": signal["demand_tier"],
                "demand_tier_label": signal["demand_tier_label"],
                "trend_momentum": signal["trend_momentum"],
                "trend_momentum_label": signal["trend_momentum_label"],
                "demand_pct": signal["demand_pct"],
                "trend_note": signal["note"],
                "is_high_priority_trend": signal["is_high_priority_trend"],
                "trend_multiplier": signal["trend_multiplier"],
                "trend_priority_score": signal["trend_priority_score"],
                "base_proficiency": round(base_current, 2),
                "effective_proficiency": round(current, 2),
                "verified_effective_proficiency": round(current, 2),
                "calibration_delta": round(current - base_current, 2),
                "manager_rating": verification_record.get("manager_rating") if verification_record else None,
                "assessment_score": verification_record.get("assessment_score") if verification_record else None,
                "verification_badges": (effective_skill or {}).get("verification_badges", []),
            }
            if effective_skill is None or current <= 0:
                evidence = skill_evidence.get(skill_id)
                evidence_multiplier = 1.0 + 0.15 * (1.0 - evidence) if evidence is not None else 1.0
                priority_score = round(weight * target, 2)
                urgency_score = round(priority_score * signal["trend_multiplier"] * evidence_multiplier, 2)
                gap_type = "missing" if base_current <= 0 and current <= 0 else "proficiency"
                gap_levels = round(target - current, 2)
                if gap_type == "missing" and current > 0:
                    gap_type = "proficiency"
                estimated_hours = max(6, int(round(gap_levels * 12 + (6 if gap_type == "missing" else 0))))
                is_foundation = current < target * 0.5 or (
                    signal["trend_momentum"] == "foundational" and current < target
                )
                gaps.append(
                    {
                        **base,
                        "current_proficiency": round(current, 2),
                        "gap_type": gap_type,
                        "gap_levels": gap_levels,
                        "priority_score": priority_score,
                        "urgency_score": urgency_score,
                        "urgency": _urgency_label(urgency_score),
                        "is_trending": bool(
                            signal["trend_momentum"] == "high_growth" or signal["demand_tier"] == "rising"
                        ),
                        "estimated_hours": estimated_hours,
                        "learning_phase": "Foundation" if is_foundation else "Differentiate",
                    }
                )
            elif current + 1e-9 < target:
                evidence = skill_evidence.get(skill_id)
                evidence_multiplier = 1.0 + 0.15 * (1.0 - evidence) if evidence is not None else 1.0
                priority_score = round(weight * (target - current), 2)
                urgency_score = round(priority_score * signal["trend_multiplier"] * evidence_multiplier, 2)
                gap_levels = round(target - current, 2)
                estimated_hours = max(6, int(round(gap_levels * 12)))
                is_foundation = current < target * 0.5 or (
                    signal["trend_momentum"] == "foundational" and current < target
                )
                gaps.append(
                    {
                        **base,
                        "current_proficiency": round(current, 2),
                        "gap_type": "proficiency",
                        "gap_levels": gap_levels,
                        "priority_score": priority_score,
                        "urgency_score": urgency_score,
                        "urgency": _urgency_label(urgency_score),
                        "is_trending": bool(
                            signal["trend_momentum"] == "high_growth" or signal["demand_tier"] == "rising"
                        ),
                        "estimated_hours": estimated_hours,
                        "learning_phase": "Foundation" if is_foundation else "Differentiate",
                    }
                )
            else:
                matched.append(
                    {
                        **base,
                        "proficiency": round(current, 2),
                        "proficiency_level": proficiency_label(current),
                        "normalized_proficiency": round(current / 5.0, 4),
                    }
                )
            if effective_skill is not None and base_skill is not None:
                _ = base_skill  # base skill is already reflected in base_proficiency/effective fields

        for preferred in role.get("preferred_skills", []) or []:
            skill_id = preferred.get("skill_id")
            if skill_id in effective_map and skill_id not in [m["skill_id"] for m in matched]:
                preferred_matches.append(preferred.get("name") or self.normalizer.get_skill(skill_id)["name"])

        gaps.sort(key=lambda item: (-float(item["urgency_score"]), -float(item["weight"]), -float(item["gap_levels"]), item["name"]))
        matched.sort(
            key=lambda item: (
                -float(item["weight"]),
                -float(item["proficiency"]) / max(float(item["target_proficiency"]), 0.01),
                item["name"],
            )
        )

        readiness = (earned_weight / total_weight * 100.0) if total_weight > 0 else 100.0
        readiness = round(float(np.clip(readiness, 0.0, 100.0)), 2)
        gap_score = round(float(np.clip(100.0 - readiness, 0.0, 100.0)), 2)

        employee_text = employee_profile_text(employee, skills)
        role_text = role_profile_text(role)
        cosine = tfidf_pairwise_cosine(employee_text, role_text)

        missing_count = sum(1 for gap in gaps if gap["gap_type"] == "missing")
        below_count = sum(1 for gap in gaps if gap["gap_type"] == "proficiency")

        # Learning path pacing: low weekly hours put foundation gaps first;
        # higher hours follow urgency so rising skills are not delayed.
        weekly_hours = calibration.get("weekly_study_hours")
        basis_hours = float(weekly_hours) if weekly_hours and weekly_hours > 0 else DEFAULT_WEEKLY_HOURS
        if weekly_hours is not None and weekly_hours < 4:
            ordered_path = sorted(
                gaps,
                key=lambda item: (
                    0 if item["learning_phase"] == "Foundation" else 1,
                    -float(item["urgency_score"]),
                    -float(item["gap_levels"]),
                    item["name"],
                ),
            )
        else:
            ordered_path = sorted(
                gaps,
                key=lambda item: (
                    -float(item["urgency_score"]),
                    0 if item["learning_phase"] == "Foundation" else 1,
                    item["name"],
                ),
            )
        ordered_path = topological_gap_order(
            ordered_path,
            self.normalizer,
            prefer_foundation=weekly_hours is not None and weekly_hours < 4,
        )
        learning_path: list[dict[str, Any]] = []
        elapsed_weeks = 0
        for index, gap in enumerate(ordered_path, start=1):
            weeks = max(1, int(np.ceil(float(gap["estimated_hours"]) / basis_hours)))
            start_week = elapsed_weeks + 1
            elapsed_weeks += weeks
            week_label = (
                f"Week {start_week}" if weeks == 1 else f"Weeks {start_week}-{elapsed_weeks}"
            )
            learning_path.append(
                {
                    "order": index,
                    "skill_id": gap["skill_id"],
                    "name": gap["name"],
                    "phase": gap["learning_phase"],
                    "urgency": gap["urgency"],
                    "urgency_score": gap["urgency_score"],
                    "demand_tier": gap["demand_tier"],
                    "demand_tier_label": gap["demand_tier_label"],
                    "trend_momentum": gap["trend_momentum"],
                    "trend_momentum_label": gap["trend_momentum_label"],
                    "estimated_hours": gap["estimated_hours"],
                    "estimated_weeks": weeks,
                    "cumulative_weeks": elapsed_weeks,
                    "weekly_hours_basis": basis_hours,
                    "prerequisite_skill_ids": self.normalizer.prerequisites(str(gap["skill_id"])),
                    "milestone": f"{week_label}: reach level {gap['target_proficiency']} in {gap['name']}",
                }
            )

        gaps_by_skill = {gap["skill_id"]: gap for gap in gaps}
        matched_ids = {item["skill_id"] for item in matched}
        effective_by_skill = {item["skill_id"]: item for item in calibrated_skills}
        for item in effective_map.values():
            effective_by_skill.setdefault(item["skill_id"], item)
        trends = self.trend_catalog.build_role_trends(
            role,
            effective_skills=effective_by_skill,
            gaps_by_skill=gaps_by_skill,
            matched_ids=matched_ids,
        )
        calibration_out = {
            **calibration,
            "partial_credit": partial_credit,
            "theory_discounts": [
                {
                    "skill_id": item["skill_id"],
                    "name": item["name"],
                    "base_proficiency": item["base_proficiency"],
                    "effective_proficiency": item["effective_proficiency"],
                    "calibration_delta": item["calibration_delta"],
                }
                for item in calibrated_skills
                if float(item["calibration_delta"]) <= -0.05
            ],
        }

        return {
            "employee_id": employee.get("id"),
            "employee_code": employee.get("code"),
            "employee_name": employee.get("name"),
            "target_role_id": role.get("id"),
            "target_role_code": role.get("code"),
            "target_role_title": role.get("title"),
            "readiness_pct": readiness,
            "gap_score": gap_score,
            "skill_gap_score": gap_score,
            "weighted_coverage": round(min(earned_weight / total_weight, 1.0), 4) if total_weight else 1.0,
            "cosine_similarity": cosine,
            "matched_skills": matched,
            "gap_skills": gaps,
            "preferred_matches": preferred_matches,
            "normalized_skills": calibrated_skills,
            "unmatched_skills": list(unmatched_skills or []),
            "stats": {
                "total_required": len(matched) + len(gaps),
                "matched_count": len(matched),
                "gap_count": len(gaps),
                "missing_count": missing_count,
                "below_target_count": below_count,
            },
            "calibration": calibration_out,
            "trends": trends,
            "high_priority_trend_gaps": trends["high_priority_trend_gaps"],
            "trending_gap_count": len(trends["high_priority_trend_gaps"]),
            "learning_path": learning_path,
        }
