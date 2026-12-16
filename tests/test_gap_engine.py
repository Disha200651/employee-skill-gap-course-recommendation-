from __future__ import annotations

import pytest

from app.ml.gap_engine import GapEngine, tfidf_pairwise_cosine
from app.ml.normalizer import SkillNormalizer


@pytest.fixture(scope="module")
def normalizer() -> SkillNormalizer:
    return SkillNormalizer()


@pytest.fixture(scope="module")
def engine(normalizer: SkillNormalizer) -> GapEngine:
    return GapEngine(normalizer)


def make_role(normalizer: SkillNormalizer) -> dict:
    return {
        "id": 1,
        "code": "ROLE-TEST",
        "title": "Platform Engineer",
        "department": "Engineering",
        "seniority_level": "Mid-Level",
        "summary": "Build Python services and run containers.",
        "required_skills": [
            {"skill_id": "python", "name": "Python", "category": "Programming", "weight": 5, "target_proficiency": 4},
            {"skill_id": "docker", "name": "Docker", "category": "Cloud & DevOps", "weight": 3, "target_proficiency": 3},
            {"skill_id": "sql", "name": "SQL", "category": "Programming", "weight": 2, "target_proficiency": 3},
        ],
        "preferred_skills": [
            {"skill_id": "redis", "name": "Redis", "category": "Databases"},
            {"skill_id": "kafka", "name": "Kafka", "category": "Backend & APIs"},
        ],
    }


def test_weighted_readiness_gap_and_ranking(engine: GapEngine, normalizer: SkillNormalizer) -> None:
    employee = {
        "id": 1,
        "code": "EMP-TEST",
        "name": "Test User",
        "current_role": "Backend Developer",
        "qualifications": "B.Tech Computer Science",
        "years_experience": 4,
        "raw_skills": "py:4; docker:2; redis:3",
    }
    result = engine.compute(employee, make_role(normalizer))

    # Earned weight = 5 * 1.0 (Python) + 3 * (2/3) (Docker) + 0 (SQL) = 7 of 10.
    assert result["readiness_pct"] == 70.0
    assert result["gap_score"] == 30.0
    assert result["weighted_coverage"] == 0.7
    assert 0.0 <= result["cosine_similarity"] <= 1.0

    assert [item["skill_id"] for item in result["matched_skills"]] == ["python"]
    gaps_by_id = {item["skill_id"]: item for item in result["gap_skills"]}
    assert set(gaps_by_id) == {"docker", "sql"}
    assert gaps_by_id["docker"]["gap_type"] == "proficiency"
    assert gaps_by_id["docker"]["gap_levels"] == 1.0
    assert gaps_by_id["docker"]["current_proficiency"] == 2.0
    assert gaps_by_id["sql"]["gap_type"] == "missing"
    assert gaps_by_id["sql"]["current_proficiency"] == 0.0
    # Trend-weighted urgency places the missing foundational SQL gap first.
    assert result["gap_skills"][0]["skill_id"] == "sql"
    assert gaps_by_id["sql"]["urgency_score"] > gaps_by_id["docker"]["urgency_score"]
    assert gaps_by_id["sql"]["learning_phase"] == "Foundation"
    assert gaps_by_id["sql"]["estimated_hours"] >= 6
    assert result["preferred_matches"] == ["Redis"]
    assert result["trends"]["role_code"] == "ROLE-TEST"
    assert {item["demand_tier"] for item in result["trends"]["skills"]} <= {"core", "rising", "nice"}
    assert [item["order"] for item in result["learning_path"]] == list(range(1, len(result["gap_skills"]) + 1))
    assert result["calibration"]["applied"] is False

    assert result["stats"] == {
        "total_required": 3,
        "matched_count": 1,
        "gap_count": 2,
        "missing_count": 1,
        "below_target_count": 1,
    }


def test_proficiency_equal_to_target_counts_as_matched(engine: GapEngine, normalizer: SkillNormalizer) -> None:
    employee = {"raw_skills": "Python:4; docker:3; sql:3", "years_experience": 5}
    result = engine.compute(employee, make_role(normalizer))
    assert result["readiness_pct"] == 100.0
    assert result["gap_score"] == 0.0
    assert result["gap_skills"] == []
    assert result["stats"]["matched_count"] == 3
    assert result["stats"]["gap_count"] == 0


def test_empty_profile_has_full_gap(engine: GapEngine, normalizer: SkillNormalizer) -> None:
    result = engine.compute({"raw_skills": "", "years_experience": 0}, make_role(normalizer))
    assert result["readiness_pct"] == 0.0
    assert result["gap_score"] == 100.0
    assert result["matched_skills"] == []
    assert len(result["gap_skills"]) == 3
    assert all(item["gap_type"] == "missing" for item in result["gap_skills"])
    # Missing skills are ordered by weight first: Python (5), Docker (3), SQL (2).
    assert [item["skill_id"] for item in result["gap_skills"]] == ["python", "docker", "sql"]
    assert result["normalized_skills"] == []


def test_gap_types_and_priority_scores(engine: GapEngine, normalizer: SkillNormalizer) -> None:
    employee = {"raw_skills": "py:1; docker:1", "years_experience": 2}
    result = engine.compute(employee, make_role(normalizer))
    by_id = {item["skill_id"]: item for item in result["gap_skills"]}

    assert by_id["python"]["gap_type"] == "proficiency"
    assert by_id["python"]["priority_score"] == 15.0  # weight 5 * deficit 3
    assert by_id["docker"]["priority_score"] == 6.0  # weight 3 * deficit 2
    assert by_id["sql"]["gap_type"] == "missing"
    assert by_id["sql"]["priority_score"] == 6.0  # weight 2 * target 3
    assert result["gap_skills"][0]["skill_id"] == "python"
    assert by_id["python"]["urgency_score"] > by_id["docker"]["urgency_score"]
    assert by_id["python"]["urgency"] == "Critical"
    for gap in result["gap_skills"]:
        assert gap["demand_tier"] in {"core", "rising", "nice"}
        assert gap["trend_momentum"] in {"high_growth", "steady", "foundational"}
        assert gap["urgency_score"] >= gap["priority_score"]

    # Readiness = (5*0.25 + 3*(1/3) + 0) / 10 = 22.5%.
    assert result["readiness_pct"] == 22.5
    assert result["gap_score"] == 77.5


def test_tfidf_cosine_bounds_and_edge_cases() -> None:
    identical = tfidf_pairwise_cosine("python docker kubernetes", "python docker kubernetes")
    assert identical == pytest.approx(1.0)
    partial = tfidf_pairwise_cosine("python docker kubernetes", "python sql")
    assert 0.0 <= partial <= 1.0
    unrelated = tfidf_pairwise_cosine("react css frontend", "terraform kubernetes cloud")
    assert 0.0 <= unrelated <= 1.0
    assert tfidf_pairwise_cosine("", "python") == 0.0
    assert tfidf_pairwise_cosine("python", "   ") == 0.0


def test_similarity_is_symmetric(normalizer: SkillNormalizer) -> None:
    left = "Python FastAPI REST APIs PostgreSQL Docker"
    right = "Backend Engineer Python REST APIs FastAPI SQL"
    first = tfidf_pairwise_cosine(left, right)
    second = tfidf_pairwise_cosine(right, left)
    assert first == pytest.approx(second, abs=1e-6)
    assert 0.0 <= first <= 1.0
