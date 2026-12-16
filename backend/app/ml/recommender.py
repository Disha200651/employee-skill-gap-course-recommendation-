"""Hybrid, trend-aware, gap-focused and domain-aware course recommender.

Signals:
1. Gap coverage (weighted gap overlap).
2. Content similarity (TF-IDF cosine between gap query and course text).
3. Collaborative filtering from peer enrollments, completions, and ratings.
4. Trend priority and difficulty/time fit.

Users or courses with too few interactions automatically fall back to a
content-based cold-start ranking. Courses whose core stack conflicts with the
target role's primary stack receive a domain-drift penalty.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .gap_engine import GapEngine
from .normalizer import SkillNormalizer, category_to_domain
from .trends import TrendCatalog

LEVEL_NUMERIC: dict[str, float] = {"beginner": 1.0, "intermediate": 2.0, "advanced": 3.0}

WEIGHT_GAP_OVERLAP = 0.55
WEIGHT_TFIDF_COSINE = 0.20
WEIGHT_TREND_PRIORITY = 0.15
WEIGHT_DIFFICULTY_TIME_FIT = 0.10
WEIGHTED_GAP_SHARE = 0.65
COUNT_GAP_SHARE = 0.35

# Hybrid weights apply when peer/feedback signals exist.
HYBRID_WEIGHT_GAP = 0.45
HYBRID_WEIGHT_COSINE = 0.18
HYBRID_WEIGHT_TREND = 0.12
HYBRID_WEIGHT_FIT = 0.08
HYBRID_WEIGHT_CF = 0.17

CF_MIN_INTERACTIONS = 2
DOMAIN_CONFLICT_PENALTY = 0.72
COLD_START_MODE = "Content-Based (Cold-Start Fallback)"
HYBRID_MODE = "Hybrid (Content + Peer)"

STACK_FAMILIES: dict[str, set[str]] = {
    "python": {
        "python", "fastapi", "django", "pandas", "numpy", "scikit-learn",
        "pytorch", "tensorflow", "mlops", "nlp", "feature-engineering",
    },
    "node": {
        "javascript", "typescript", "nodejs", "react", "nextjs", "angular",
        "vuejs", "redux", "tailwind-css", "graphql",
    },
    "java": {"java", "spring-boot"},
}


def experience_level(years: float | int | None) -> float:
    years = float(years or 0)
    if years < 2:
        return 1.0
    if years < 5:
        return 2.0
    return 3.0


def desired_course_level(target_proficiencies: list[float]) -> float:
    average = float(np.mean(target_proficiencies)) if target_proficiencies else 3.0
    if average <= 2.5:
        return 1.0
    if average <= 4.0:
        return 2.0
    return 3.0


def time_fit_score(duration_hours: float | None, weekly_study_hours: float | None) -> float:
    duration = float(duration_hours or 0)
    if duration <= 0:
        return 0.5
    if weekly_study_hours is None or weekly_study_hours <= 0:
        return 0.8
    weeks = duration / max(float(weekly_study_hours), 1.0)
    return float(np.clip(1.0 - abs(weeks - 4.0) / 8.0, 0.0, 1.0))


def _cosine_dict(left: dict[str, float], right: dict[str, float]) -> float:
    if not left or not right:
        return 0.0
    common = set(left) & set(right)
    if not common:
        return 0.0
    dot = sum(left[key] * right[key] for key in common)
    norm_left = float(np.sqrt(sum(value * value for value in left.values())))
    norm_right = float(np.sqrt(sum(value * value for value in right.values())))
    if norm_left <= 0 or norm_right <= 0:
        return 0.0
    return float(dot / (norm_left * norm_right))


def _interaction_score(record: dict[str, Any]) -> float:
    status = str(record.get("status") or "enrolled").lower()
    rating = record.get("rating")
    rating_value: float | None = None
    if rating is not None and str(rating).strip() != "":
        try:
            rating_value = float(rating)
        except (TypeError, ValueError):
            rating_value = None
    if status == "completed":
        return min(1.0, 0.75 + (0.25 * (rating_value / 5.0) if rating_value else 0.0))
    return min(1.0, 0.25 + (0.15 * (rating_value / 5.0) if rating_value else 0.0))


def _primary_role_stack(role: dict[str, Any]) -> tuple[str | None, dict[str, float]]:
    scores = {family: 0.0 for family in STACK_FAMILIES}
    for requirement in role.get("required_skills", []) or []:
        skill_id = str(requirement.get("skill_id") or "")
        weight = float(requirement.get("weight", 1))
        for family, members in STACK_FAMILIES.items():
            if skill_id in members:
                scores[family] += weight
    best = max(scores.items(), key=lambda pair: pair[1])
    return (best[0] if best[1] > 0 else None), scores


def _primary_role_domain(role: dict[str, Any]) -> str:
    totals: dict[str, float] = {}
    for requirement in role.get("required_skills", []) or []:
        skill_id = str(requirement.get("skill_id") or "")
        if not skill_id:
            continue
        domain = str(requirement.get("domain") or "")
        if not domain:
            domain = category_to_domain(requirement.get("category"))
        totals[domain] = totals.get(domain, 0.0) + float(requirement.get("weight", 1))
    if not totals:
        return ""
    return max(totals.items(), key=lambda pair: pair[1])[0]


class CourseRecommender:
    """Rank courses by gaps, similarity, peer signals, trend, and fit."""

    def __init__(self, normalizer: SkillNormalizer | None = None, trend_catalog: TrendCatalog | None = None):
        self.normalizer = normalizer or SkillNormalizer()
        self.trend_catalog = trend_catalog or TrendCatalog()
        self.gap_engine = GapEngine(self.normalizer, self.trend_catalog)

    def _targets(self, course: dict[str, Any]) -> list[dict[str, Any]]:
        raw = course.get("target_skills") or []
        if isinstance(raw, str):
            items: list[Any] = [part for part in raw.split(";") if part.strip()]
        else:
            items = list(raw)
        skills, _unmatched = self.normalizer.normalize_skill_names(items)
        return skills

    @staticmethod
    def _as_text(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, (list, tuple)):
            return " ".join(str(item) for item in value)
        return str(value)

    def _course_document(self, course: dict[str, Any], targets: list[dict[str, Any]]) -> str:
        parts = [
            self._as_text(course.get("title")),
            self._as_text(course.get("provider")),
            self._as_text(course.get("level")),
            " ".join(item["name"] for item in targets),
            " ".join(item["category"] for item in targets),
            " ".join(str(item.get("domain") or "") for item in targets),
            self._as_text(course.get("skill_tags")),
            self._as_text(course.get("syllabus_keywords")),
            self._as_text(course.get("description")),
        ]
        return " ".join(part for part in parts if part).strip()

    def _gap_query(self, gaps: list[dict[str, Any]], role: dict[str, Any]) -> str:
        parts = [
            str(role.get("title") or ""),
            str(role.get("department") or ""),
            str(role.get("summary") or ""),
        ]
        for gap in sorted(gaps, key=lambda item: -float(item.get("urgency_score", item.get("weight", 0)))):
            repeats = max(1, min(int(round(float(gap.get("weight", 1)))), 5))
            parts.extend([str(gap["name"])] * repeats)
            parts.append(str(gap.get("category") or ""))
            parts.append(str(gap.get("domain") or ""))
            if gap.get("trend_note"):
                parts.append(str(gap["trend_note"]))
        return " ".join(part for part in parts if part).strip()

    @staticmethod
    def _build_interaction_vectors(
        interactions: list[dict[str, Any]] | None,
        courses: list[dict[str, Any]],
    ) -> tuple[dict[str, dict[str, float]], dict[str, dict[str, float]]]:
        """Return user->course scores and course->user scores plus ratings."""
        if not interactions:
            return {}, {}
        code_by_id = {
            str(course.get("id")): str(course.get("code") or "")
            for course in courses
            if course.get("id") is not None
        }
        user_vectors: dict[str, dict[str, float]] = {}
        for record in interactions:
            course_code = str(record.get("course_code") or record.get("course") or record.get("code") or "")
            if not course_code and record.get("course_id") is not None:
                course_code = code_by_id.get(str(record.get("course_id")), "")
            if not course_code:
                continue
            employee_key = str(
                record.get("employee_code") or record.get("employee") or record.get("employee_id") or ""
            )
            if not employee_key:
                continue
            score = _interaction_score(record)
            user_vectors.setdefault(employee_key, {})
            user_vectors[employee_key][course_code] = max(
                user_vectors[employee_key].get(course_code, 0.0), score
            )
        return user_vectors, {}

    def _collaborative_signals(
        self,
        employee: dict[str, Any],
        interactions: list[dict[str, Any]] | None,
        courses: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if not interactions:
            return {"active": False, "scores": {}, "ratings": {}, "counts": {}, "similar_peers": 0}
        code_by_id = {
            str(course.get("id")): str(course.get("code") or "")
            for course in courses
            if course.get("id") is not None
        }
        user_vectors: dict[str, dict[str, float]] = {}
        course_users: dict[str, set[str]] = {}
        course_ratings: dict[str, list[float]] = {}
        for record in interactions:
            course_code = str(record.get("course_code") or record.get("course") or record.get("code") or "")
            if not course_code and record.get("course_id") is not None:
                course_code = code_by_id.get(str(record.get("course_id")), "")
            if not course_code:
                continue
            employee_key = str(
                record.get("employee_code") or record.get("employee") or record.get("employee_id") or ""
            )
            if not employee_key:
                continue
            score = _interaction_score(record)
            user_vectors.setdefault(employee_key, {})
            user_vectors[employee_key][course_code] = max(
                user_vectors[employee_key].get(course_code, 0.0), score
            )
            course_users.setdefault(course_code, set()).add(employee_key)
            rating = record.get("rating")
            if rating is not None and str(rating).strip() != "":
                try:
                    course_ratings.setdefault(course_code, []).append(float(rating))
                except (TypeError, ValueError):
                    pass

        user_keys = {str(employee.get("code") or ""), str(employee.get("id") or "")}
        user_keys.discard("")
        target_key = next((key for key in user_keys if key in user_vectors), None)
        target_vector = user_vectors.get(target_key, {}) if target_key else {}
        if len(target_vector) < CF_MIN_INTERACTIONS or len(user_vectors) < 2:
            return {
                "active": False,
                "scores": {},
                "ratings": {key: round(float(np.mean(val)), 2) for key, val in course_ratings.items()},
                "counts": {key: len(val) for key, val in course_users.items()},
                "similar_peers": 0,
                "reason": "Cold-start user: not enough interaction history",
            }

        peers: list[tuple[str, float]] = []
        for key, vector in user_vectors.items():
            if key == target_key:
                continue
            similarity = _cosine_dict(target_vector, vector)
            if similarity > 0.05:
                peers.append((key, similarity))
        if not peers:
            return {
                "active": False,
                "scores": {},
                "ratings": {key: round(float(np.mean(val)), 2) for key, val in course_ratings.items()},
                "counts": {key: len(val) for key, val in course_users.items()},
                "similar_peers": 0,
                "reason": "Cold-start peer pool: no similar learners yet",
            }

        item_similarity_scores: dict[str, float] = {}
        for course_code in course_users:
            sims: list[tuple[float, float]] = []
            target_users = course_users.get(course_code, set())
            for other_code, target_score in target_vector.items():
                if other_code == course_code:
                    continue
                other_users = course_users.get(other_code, set())
                if not target_users or not other_users:
                    continue
                union = target_users | other_users
                sim = len(target_users & other_users) / len(union)
                if sim > 0:
                    sims.append((sim, target_score))
            if sims:
                total = sum(sim for sim, _ in sims)
                item_similarity_scores[course_code] = sum(sim * score for sim, score in sims) / total

        scores: dict[str, float] = {}
        counts: dict[str, int] = {}
        for course_code, users in course_users.items():
            peers_with_course = [(key, sim) for key, sim in peers if course_code in user_vectors.get(key, {})]
            counts[course_code] = len(peers_with_course)
            if not peers_with_course:
                continue
            weight_total = sum(sim for _, sim in peers_with_course) or 1.0
            weighted_score = (
                sum(sim * user_vectors[key][course_code] for key, sim in peers_with_course) / weight_total
            )
            confidence = 0.6 + 0.4 * min(1.0, len(peers_with_course) / 2.0)
            peer_cf = weighted_score * confidence
            item_cf = item_similarity_scores.get(course_code, 0.0)
            combined = 0.72 * peer_cf + 0.28 * item_cf if item_cf > 0 else peer_cf
            scores[course_code] = round(float(np.clip(combined, 0.0, 1.0)), 4)

        ratings = {
            key: round(float(np.mean(val)), 2)
            for key, val in course_ratings.items()
            if val
        }
        return {
            "active": True,
            "scores": scores,
            "ratings": ratings,
            "counts": counts,
            "total_course_interactions": {key: len(val) for key, val in course_users.items()},
            "similar_peers": len(peers),
        }

    def recommend(
        self,
        employee: dict[str, Any],
        role: dict[str, Any],
        gap_result: dict[str, Any] | None = None,
        top_k: int = 5,
        courses: list[dict[str, Any]] | None = None,
        interactions: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        if top_k <= 0 or not courses:
            return []
        if gap_result is None:
            gap_result = self.gap_engine.compute(employee, role)
        gaps: list[dict[str, Any]] = gap_result.get("gap_skills", [])
        if not gaps:
            return []

        prepared: list[dict[str, Any]] = []
        documents: list[str] = []
        for course in courses:
            targets = self._targets(course)
            if not targets:
                continue
            copy = dict(course)
            copy["_targets"] = targets
            prepared.append(copy)
            documents.append(self._course_document(course, targets))
        if not prepared:
            return []

        vectorizer = TfidfVectorizer(
            lowercase=True,
            stop_words="english",
            ngram_range=(1, 2),
            sublinear_tf=True,
        )
        try:
            matrix = vectorizer.fit_transform(documents)
            query_vector = vectorizer.transform([self._gap_query(gaps, role)])
            cosine_scores = cosine_similarity(query_vector, matrix)[0]
        except ValueError:
            cosine_scores = np.zeros(len(prepared), dtype=float)

        total_gap_weight = sum(float(gap["weight"]) for gap in gaps) or 1.0
        total_gaps = len(gaps)
        learner_experience = experience_level(employee.get("years_experience"))
        calibration = gap_result.get("calibration") or {}
        weekly_hours = calibration.get("weekly_study_hours")
        weekly_hours = float(weekly_hours) if weekly_hours is not None else None

        role_primary_stack, role_stack_scores = _primary_role_stack(role)
        primary_domain = _primary_role_domain(role)
        collab = self._collaborative_signals(employee, interactions, courses)

        scored: list[dict[str, Any]] = []
        for index, course in enumerate(prepared):
            target_ids = {item["skill_id"] for item in course["_targets"]}
            covered = [gap for gap in gaps if gap["skill_id"] in target_ids]
            if not covered:
                continue

            weighted_share = sum(float(gap["weight"]) for gap in covered) / total_gap_weight
            count_share = len(covered) / total_gaps
            gap_overlap = WEIGHTED_GAP_SHARE * weighted_share + COUNT_GAP_SHARE * count_share

            cosine = float(np.clip(cosine_scores[index], 0.0, 1.0))
            desired_level = desired_course_level(
                [float(gap.get("target_proficiency", 3)) for gap in covered]
            )
            learner_level = 0.5 * learner_experience + 0.5 * desired_level
            course_level = LEVEL_NUMERIC.get(str(course.get("level", "")).strip().lower(), 2.0)
            level_alignment = 1.0 - min(abs(course_level - learner_level) / 2.0, 1.0)
            time_fit = time_fit_score(course.get("duration_hours"), weekly_hours)
            difficulty_time_fit = 0.65 * level_alignment + 0.35 * time_fit

            covered_weight = sum(float(gap["weight"]) for gap in covered) or 1.0
            trend_priority = sum(
                float(gap["weight"]) * float(gap.get("trend_priority_score", 0.5)) for gap in covered
            ) / covered_weight
            trend_priority = float(np.clip(trend_priority, 0.0, 1.0))

            tiers = {str(gap.get("demand_tier") or "core") for gap in covered}
            momentums = {str(gap.get("trend_momentum") or "steady") for gap in covered}
            trend_match = bool(tiers & {"core", "rising"})
            trend_badge: str | None = None
            if trend_match:
                if "rising" in tiers:
                    trend_badge = "Rising demand"
                elif "high_growth" in momentums:
                    trend_badge = "High growth"
                else:
                    trend_badge = "Core skill"

            # Domain-drift penalty: foreign tech stack with no primary-stack overlap.
            course_stacks = {
                family
                for family, members in STACK_FAMILIES.items()
                if target_ids & members
            }
            penalty = 1.0
            if (
                role_primary_stack
                and course_stacks
                and role_primary_stack not in course_stacks
                and not (target_ids & STACK_FAMILIES.get(role_primary_stack, set()))
            ):
                penalty = DOMAIN_CONFLICT_PENALTY

            course_code = str(course.get("code") or "")
            cf_score = float(collab["scores"].get(course_code, 0.0))
            peer_count = int(collab["counts"].get(course_code, 0))
            total_course_interactions = int(collab.get("total_course_interactions", {}).get(course_code, 0))
            peer_rating = collab["ratings"].get(course_code)
            hybrid = bool(
                collab.get("active")
                and peer_count >= 1
                and total_course_interactions >= CF_MIN_INTERACTIONS
                and cf_score > 0.0
            )
            if hybrid:
                mode = HYBRID_MODE
                raw_score = 100.0 * (
                    HYBRID_WEIGHT_GAP * gap_overlap
                    + HYBRID_WEIGHT_COSINE * cosine
                    + HYBRID_WEIGHT_TREND * trend_priority
                    + HYBRID_WEIGHT_FIT * difficulty_time_fit
                    + HYBRID_WEIGHT_CF * cf_score
                )
            else:
                mode = COLD_START_MODE
                cf_score = 0.0
                raw_score = 100.0 * (
                    WEIGHT_GAP_OVERLAP * gap_overlap
                    + WEIGHT_TFIDF_COSINE * cosine
                    + WEIGHT_TREND_PRIORITY * trend_priority
                    + WEIGHT_DIFFICULTY_TIME_FIT * difficulty_time_fit
                )
            match_score = round(float(np.clip(raw_score * penalty, 0.0, 100.0)), 2)

            names = [gap["name"] for gap in covered]
            singular = len(names) == 1
            base_reason = f"Covers {len(names)} gap skill{'s' if not singular else ''}: {', '.join(names)}"
            gap_text = ", ".join(
                f"{gap['name']} (w{gap['weight']})"
                for gap in sorted(covered, key=lambda item: -float(item["weight"]))[:3]
            )
            if hybrid:
                similar_peers = max(1, int(collab.get("similar_peers", 0)))
                peer_pct = int(round(100.0 * min(1.0, peer_count / similar_peers)))
                peer_rating_text = (
                    f" and {peer_pct}% of similar peers engaged with this {peer_rating:.1f}★ course"
                    if peer_rating is not None
                    else f" and {peer_pct}% of similar peers engaged with this course"
                )
                explanation = (
                    f"Suggested because {role.get('title', 'this role')} needs {gap_text}{peer_rating_text}."
                )
                match_reason = f"{base_reason} · {explanation}"
            else:
                explanation = (
                    f"Suggested because {role.get('title', 'this role')} needs {gap_text}; "
                    "content similarity and gap coverage rank it highly."
                )
                match_reason = base_reason
            if penalty < 1.0:
                explanation += " Domain-drift penalty applied for a conflicting tech stack."

            scored.append(
                {
                    "course_id": course.get("id"),
                    "code": course_code,
                    "title": course.get("title"),
                    "provider": course.get("provider"),
                    "level": course.get("level"),
                    "duration_hours": course.get("duration_hours"),
                    "rating": course.get("rating"),
                    "url": course.get("url"),
                    "target_skills": [item["name"] for item in course["_targets"]],
                    "addressed_skills": names,
                    "addressed_gap_skills": names,
                    "addressed_gap_details": [
                        {
                            "skill_id": gap["skill_id"],
                            "name": gap["name"],
                            "weight": gap["weight"],
                            "gap_type": gap["gap_type"],
                            "demand_tier": gap.get("demand_tier", "core"),
                            "trend_momentum": gap.get("trend_momentum", "steady"),
                        }
                        for gap in covered
                    ],
                    "gap_overlap_score": round(gap_overlap, 4),
                    "cosine_similarity": round(cosine, 4),
                    "trend_priority_score": round(trend_priority, 4),
                    "level_alignment": round(level_alignment, 4),
                    "time_fit_score": round(time_fit, 4),
                    "difficulty_time_fit": round(difficulty_time_fit, 4),
                    "match_score": match_score,
                    "relevance_score": match_score,
                    "trend_match": trend_match,
                    "trend_badge": trend_badge,
                    "match_reason": match_reason,
                    "explanation": explanation,
                    "collaborative_score": round(cf_score, 4),
                    "peer_rating": peer_rating,
                    "peer_count": peer_count,
                    "recommendation_mode": mode,
                    "domain_conflict_penalty": penalty,
                    "primary_domain": primary_domain,
                }
            )

        scored.sort(key=lambda item: (-item["match_score"], -float(item.get("rating") or 0), item["title"]))
        return scored[:top_k]

    def build_course_plan(
        self,
        recommendations: list[dict[str, Any]],
        learning_path: list[dict[str, Any]],
        weekly_study_hours: float | None = None,
    ) -> list[dict[str, Any]]:
        """Order recommended courses along the prerequisite learning path by week."""
        basis = float(weekly_study_hours) if weekly_study_hours and weekly_study_hours > 0 else 3.0
        used: set[str] = set()
        elapsed = 0
        plan: list[dict[str, Any]] = []
        for path_item in learning_path:
            skill_id = str(path_item.get("skill_id") or "")
            if not skill_id:
                continue
            match = None
            for rec in recommendations:
                code = str(rec.get("course_id") or rec.get("code") or "")
                if code in used:
                    continue
                addressed = {str(detail.get("skill_id")) for detail in rec.get("addressed_gap_details", [])}
                if skill_id in addressed:
                    match = rec
                    break
            if match is None:
                continue
            identifier = str(match.get("course_id") or match.get("code") or "")
            if identifier in used:
                continue
            used.add(identifier)
            weeks = max(1, int(np.ceil(float(match.get("duration_hours") or 1.0) / basis)))
            start = elapsed + 1
            elapsed += weeks
            week_label = f"Week {start}" if weeks == 1 else f"Weeks {start}-{elapsed}"
            plan.append(
                {
                    "order": len(plan) + 1,
                    "skill_id": skill_id,
                    "skill_name": path_item.get("name", ""),
                    "course_id": match.get("course_id"),
                    "course_code": match.get("code"),
                    "title": match.get("title"),
                    "provider": match.get("provider"),
                    "duration_hours": match.get("duration_hours"),
                    "estimated_weeks": weeks,
                    "week_start": start,
                    "week_end": elapsed,
                    "milestone": f"{week_label}: complete {match.get('title')} for {path_item.get('name', '')}",
                    "match_score": match.get("match_score"),
                    "recommendation_mode": match.get("recommendation_mode", COLD_START_MODE),
                }
            )
        return plan
