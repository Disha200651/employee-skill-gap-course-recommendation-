from __future__ import annotations

import pytest

from app.ml.gap_engine import GapEngine
from app.ml.normalizer import SkillNormalizer
from app.ml.questionnaire import QuestionnaireCatalog, pacing_for
from app.ml.trends import TrendCatalog, trend_multiplier

BACKEND_ROLE = {
    "id": 1,
    "code": "ROLE-BE",
    "title": "Backend Engineer",
    "department": "Engineering",
    "seniority_level": "Mid-Level",
    "summary": "Build reliable APIs and backend services.",
    "required_skills": [
        {"skill_id": "python", "name": "Python", "category": "Programming", "weight": 5, "target_proficiency": 4},
        {"skill_id": "rest-apis", "name": "REST APIs", "category": "Backend & APIs", "weight": 5, "target_proficiency": 4},
        {"skill_id": "sql", "name": "SQL", "category": "Programming", "weight": 4, "target_proficiency": 3},
        {"skill_id": "postgresql", "name": "PostgreSQL", "category": "Databases", "weight": 4, "target_proficiency": 3},
        {"skill_id": "docker", "name": "Docker", "category": "Cloud & DevOps", "weight": 3, "target_proficiency": 3},
        {"skill_id": "fastapi", "name": "FastAPI", "category": "Backend & APIs", "weight": 3, "target_proficiency": 3},
        {"skill_id": "microservices", "name": "Microservices", "category": "Backend & APIs", "weight": 3, "target_proficiency": 3},
        {"skill_id": "git", "name": "Git", "category": "Cloud & DevOps", "weight": 2, "target_proficiency": 3},
    ],
    "preferred_skills": [
        {"skill_id": "redis", "name": "Redis", "category": "Databases"},
        {"skill_id": "kafka", "name": "Kafka", "category": "Backend & APIs"},
    ],
}

AARAV = {
    "id": 1,
    "code": "EMP-001",
    "name": "Aarav Sharma",
    "current_role": "Backend Developer",
    "qualifications": "B.Tech in Computer Science",
    "years_experience": 4,
    "raw_skills": "py:4; postgres:3; rest api:4; docker:2; git:4; sql:3; redis:2; k8s:1",
}


@pytest.fixture(scope="module")
def normalizer() -> SkillNormalizer:
    return SkillNormalizer()


@pytest.fixture(scope="module")
def engine(normalizer: SkillNormalizer) -> GapEngine:
    return GapEngine(normalizer)


def test_baseline_gap_unchanged_and_trends_annotated(engine: GapEngine) -> None:
    result = engine.compute(AARAV, BACKEND_ROLE)
    assert result["readiness_pct"] == 75.86
    assert result["calibration"]["applied"] is False
    assert [gap["skill_id"] for gap in result["gap_skills"]] == ["fastapi", "microservices", "docker"]
    trends_by_id = {row["skill_id"]: row for row in result["trends"]["skills"]}
    assert trends_by_id["fastapi"]["demand_tier_label"] == "Rising / High-Demand"
    assert trends_by_id["fastapi"]["trend_momentum_label"] == "High Growth"
    assert trends_by_id["python"]["demand_tier_label"] == "Core Requirement"
    assert trends_by_id["redis"]["demand_tier_label"] == "Nice-to-Have"
    assert {gap["skill_id"] for gap in result["high_priority_trend_gaps"]} == {"fastapi", "microservices", "docker"}
    assert result["trending_gap_count"] == 3


def test_questionnaire_catalog_validates_and_resolves_answers(normalizer: SkillNormalizer) -> None:
    catalog = QuestionnaireCatalog(normalizer=normalizer)
    metadata = catalog.for_role(BACKEND_ROLE)
    assert 4 <= len(metadata["questions"]) <= 6
    assert len(metadata["weekly_hours_options"]) == 4
    assert all(question["options"] for question in metadata["questions"])

    resolved = catalog.resolve(
        BACKEND_ROLE,
        {"be_api": "shipped", "be_python": "owned", "be_containers": "none"},
        weekly_study_hours=6,
    )
    assert resolved["applied"] is True
    assert resolved["answered_count"] == 3
    assert resolved["practice_index"] == pytest.approx((2 / 3 + 1 + 0) / 3 * 100, abs=0.1)
    assert resolved["skill_evidence"]["python"] == pytest.approx(1.0)
    # FastAPI is mapped by both be_api (shipped, 2/3) and be_python (owned, 1.0).
    assert resolved["skill_evidence"]["fastapi"] == pytest.approx((2 / 3 + 1.0) / 2, abs=1e-4)
    assert resolved["skill_evidence"]["docker"] == 0.0
    assert resolved["pacing"]["key"] == "focused"
    assert resolved["weekly_study_hours"] == 6

    with pytest.raises(ValueError, match="Unknown question"):
        catalog.validate_answers(BACKEND_ROLE, {"missing_question": "none"})
    with pytest.raises(ValueError, match="Unknown option"):
        catalog.validate_answers(BACKEND_ROLE, {"be_api": "not-an-option"})


def test_answers_calibrate_theoretical_claims_and_missing_hands_on_credit(engine: GapEngine) -> None:
    base = engine.compute(AARAV, BACKEND_ROLE)
    theoretical = engine.compute(
        AARAV,
        BACKEND_ROLE,
        answers={"be_api": "none", "be_python": "none", "be_db": "none", "be_containers": "none", "be_scale": "none"},
        weekly_study_hours=3,
    )
    assert theoretical["calibration"]["applied"] is True
    assert theoretical["readiness_pct"] < base["readiness_pct"]
    python = next(item for item in theoretical["gap_skills"] if item["skill_id"] == "python")
    assert python["base_proficiency"] == 4.0
    assert python["effective_proficiency"] == pytest.approx(2.8, abs=0.01)
    assert python["gap_type"] == "proficiency"
    assert theoretical["calibration"]["theory_discounts"]
    # Docker is in the resume but the user answered "not yet" for container work -> discounted.
    docker_gap = next(item for item in theoretical["gap_skills"] if item["skill_id"] == "docker")
    assert docker_gap["current_proficiency"] == pytest.approx(1.4, abs=0.01)
    assert docker_gap["gap_type"] == "proficiency"

    hands_on = engine.compute(
        AARAV,
        BACKEND_ROLE,
        answers={"be_api": "owned", "be_python": "owned", "be_db": "shipped", "be_containers": "shipped", "be_scale": "shipped"},
        weekly_study_hours=10,
    )
    assert hands_on["readiness_pct"] > base["readiness_pct"]
    fastapi_gap = next(item for item in hands_on["gap_skills"] if item["skill_id"] == "fastapi")
    # No resume mention, but high hands-on evidence gives partial credit (not full target).
    assert fastapi_gap["gap_type"] == "proficiency"
    assert 2.0 <= fastapi_gap["current_proficiency"] < fastapi_gap["target_proficiency"]
    assert hands_on["calibration"]["partial_credit"]
    assert hands_on["calibration"]["pacing"]["key"] == "intensive"


def test_low_weekly_hours_prioritizes_foundation_gaps_in_learning_path(engine: GapEngine) -> None:
    light = engine.compute(
        AARAV,
        BACKEND_ROLE,
        answers={"be_api": "none", "be_python": "shipped"},
        weekly_study_hours=1,
    )
    assert light["calibration"]["pacing"]["key"] == "light"
    assert light["learning_path"][0]["phase"] == "Foundation"
    assert light["learning_path"][0]["weekly_hours_basis"] == 1.0
    weeks = [item["estimated_weeks"] for item in light["learning_path"]]
    assert all(week >= 1 for week in weeks)
    assert light["learning_path"][-1]["cumulative_weeks"] == sum(weeks)

    focused = engine.compute(
        AARAV,
        BACKEND_ROLE,
        answers={"be_api": "none", "be_python": "shipped"},
        weekly_study_hours=10,
    )
    assert focused["learning_path"][0]["order"] == 1
    assert focused["learning_path"][0]["weekly_hours_basis"] == 10.0
    assert focused["learning_path"][-1]["cumulative_weeks"] <= light["learning_path"][-1]["cumulative_weeks"]


def test_trend_catalog_fallback_and_helpers(normalizer: SkillNormalizer) -> None:
    catalog = TrendCatalog()
    custom_role = {
        "id": 99,
        "code": "ROLE-CUSTOM",
        "title": "Custom Role",
        "required_skills": [
            {"skill_id": "fastapi", "name": "FastAPI", "category": "Backend & APIs", "weight": 5, "target_proficiency": 4},
            {"skill_id": "sql", "name": "SQL", "category": "Programming", "weight": 3, "target_proficiency": 3},
        ],
        "preferred_skills": [{"skill_id": "docker", "name": "Docker", "category": "Cloud & DevOps"}],
    }
    trends = catalog.build_role_trends(custom_role)
    by_id = {row["skill_id"]: row for row in trends["skills"]}
    assert by_id["fastapi"]["demand_tier"] == "core"
    assert by_id["fastapi"]["trend_momentum"] == "high_growth"
    assert by_id["sql"]["demand_tier"] == "rising"
    assert by_id["docker"]["demand_tier"] == "nice"

    assert trend_multiplier("rising", "high_growth") > trend_multiplier("nice", "steady")
    assert pacing_for(None)["key"] == "unset"
    assert pacing_for(1)["key"] == "light"
    assert pacing_for(3)["key"] == "steady"
    assert pacing_for(6)["key"] == "focused"
    assert pacing_for(12)["key"] == "intensive"
