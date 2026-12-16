from __future__ import annotations

import pytest

from app.ml.gap_engine import GapEngine
from app.ml.normalizer import SkillNormalizer
from app.ml.recommender import CourseRecommender


@pytest.fixture(scope="module")
def normalizer() -> SkillNormalizer:
    return SkillNormalizer()


@pytest.fixture(scope="module")
def recommender(normalizer: SkillNormalizer) -> CourseRecommender:
    return CourseRecommender(normalizer)


@pytest.fixture(scope="module")
def role() -> dict:
    return {
        "id": 1,
        "code": "ROLE-TEST",
        "title": "DevOps Engineer",
        "department": "Engineering",
        "seniority_level": "Mid-Level",
        "summary": "Automate releases and run cloud infrastructure.",
        "required_skills": [
            {"skill_id": "docker", "name": "Docker", "category": "Cloud & DevOps", "weight": 5, "target_proficiency": 4},
            {"skill_id": "kubernetes", "name": "Kubernetes", "category": "Cloud & DevOps", "weight": 4, "target_proficiency": 4},
            {"skill_id": "sql", "name": "SQL", "category": "Programming", "weight": 3, "target_proficiency": 3},
        ],
        "preferred_skills": [],
    }


def make_courses(level_for_docker: str = "Intermediate") -> list[dict]:
    return [
        {
            "id": 1, "code": "CRS-DOCKER", "title": "Docker Containers in Practice", "provider": "Lab",
            "level": level_for_docker, "duration_hours": 8, "target_skills": ["Docker"],
            "skill_tags": ["docker", "containers"], "syllabus_keywords": ["images", "containers", "volumes"],
            "description": "Build and ship Docker containers.", "rating": 4.5, "url": None,
        },
        {
            "id": 2, "code": "CRS-K8S", "title": "Kubernetes and Docker for Production", "provider": "Lab",
            "level": "Intermediate", "duration_hours": 14, "target_skills": ["Kubernetes", "Docker"],
            "skill_tags": ["kubernetes", "docker", "containers"], "syllabus_keywords": ["pods", "deployments", "scaling"],
            "description": "Run Docker workloads on Kubernetes clusters.", "rating": 4.7, "url": None,
        },
        {
            "id": 3, "code": "CRS-SQL", "title": "SQL for Analysts", "provider": "Lab", "level": "Beginner",
            "duration_hours": 10, "target_skills": ["SQL"], "skill_tags": ["sql"], "syllabus_keywords": ["select", "joins"],
            "description": "Query relational databases with SQL.", "rating": 4.6, "url": None,
        },
        {
            "id": 4, "code": "CRS-REACT", "title": "React Frontend Bootcamp", "provider": "Lab", "level": "Beginner",
            "duration_hours": 12, "target_skills": ["React"], "skill_tags": ["react"], "syllabus_keywords": ["hooks"],
            "description": "Build user interfaces with React.", "rating": 4.8, "url": None,
        },
    ]


def test_only_gap_courses_are_recommended_and_ranked(recommender: CourseRecommender, role: dict) -> None:
    employee = {"raw_skills": "SQL:4", "years_experience": 4}
    recommendations = recommender.recommend(employee, role, top_k=5, courses=make_courses())

    codes = [item["code"] for item in recommendations]
    assert codes == ["CRS-K8S", "CRS-DOCKER"]
    assert "CRS-SQL" not in codes  # already mastered skill
    assert "CRS-REACT" not in codes  # unrelated skill

    first = recommendations[0]
    assert first["addressed_gap_skills"] == ["Docker", "Kubernetes"]
    assert first["match_reason"] == "Covers 2 gap skills: Docker, Kubernetes"
    assert 0.0 <= first["gap_overlap_score"] <= 1.0
    assert 0.0 <= first["cosine_similarity"] <= 1.0
    assert 0.0 <= first["level_alignment"] <= 1.0
    assert 0.0 <= first["relevance_score"] <= 100.0
    assert first["relevance_score"] >= recommendations[1]["relevance_score"]

    for item in recommendations:
        assert item["match_score"] == item["relevance_score"]
        assert item["addressed_skills"] == item["addressed_gap_skills"]
        assert item["match_score"] == pytest.approx(
            100.0
            * (
                0.55 * item["gap_overlap_score"]
                + 0.20 * item["cosine_similarity"]
                + 0.15 * item["trend_priority_score"]
                + 0.10 * item["difficulty_time_fit"]
            ),
            abs=0.06,
        )
        assert 0.0 <= item["trend_priority_score"] <= 1.0
        assert 0.0 <= item["time_fit_score"] <= 1.0
        assert item["trend_match"] is True
        assert item["trend_badge"] in {"Rising demand", "High growth", "Core skill"}
        assert set(item["addressed_gap_skills"]).issubset({"Docker", "Kubernetes"})
        assert "SQL" not in item["addressed_gap_skills"]
        assert {detail["gap_type"] for detail in item["addressed_gap_details"]} <= {"missing", "proficiency"}
        assert all("demand_tier" in detail for detail in item["addressed_gap_details"])


def test_level_alignment_prefers_matching_step_up(recommender: CourseRecommender, role: dict) -> None:
    employee = {"raw_skills": "SQL:4", "years_experience": 3}
    courses = [course for course in make_courses() if course["code"] == "CRS-DOCKER"]
    intermediate = recommender.recommend(employee, role, courses=courses)[0]

    courses[0]["level"] = "Advanced"
    advanced = recommender.recommend(employee, role, courses=courses)[0]

    courses[0]["level"] = "Beginner"
    beginner = recommender.recommend(employee, role, courses=courses)[0]

    assert intermediate["level_alignment"] > advanced["level_alignment"]
    assert intermediate["level_alignment"] > beginner["level_alignment"]
    assert intermediate["relevance_score"] > advanced["relevance_score"]
    assert intermediate["match_score"] > beginner["match_score"]


def test_time_budget_changes_time_fit_and_match_score(recommender: CourseRecommender, role: dict) -> None:
    employee = {"raw_skills": "SQL:4", "years_experience": 3}
    course = next(item for item in make_courses() if item["code"] == "CRS-DOCKER")
    gap = GapEngine().compute(employee, role)
    gap["calibration"]["weekly_study_hours"] = 1.0
    low_time = recommender.recommend(employee, role, gap_result=gap, courses=[course])[0]
    gap["calibration"]["weekly_study_hours"] = 8.0
    high_time = recommender.recommend(employee, role, gap_result=gap, courses=[course])[0]
    # 8-hour course: about 8 weeks at 1 h/week (far from 4) vs 1 week at 8 h/week.
    assert high_time["time_fit_score"] > low_time["time_fit_score"]
    assert high_time["match_score"] > low_time["match_score"]
    assert low_time["trend_match"] is True


def test_no_gaps_returns_empty_recommendations(recommender: CourseRecommender, role: dict) -> None:
    employee = {"raw_skills": "Docker:4; Kubernetes:4; SQL:3", "years_experience": 5}
    assert recommender.recommend(employee, role, courses=make_courses()) == []


def test_top_k_and_empty_inputs(recommender: CourseRecommender, role: dict) -> None:
    employee = {"raw_skills": "", "years_experience": 2}
    recommendations = recommender.recommend(employee, role, top_k=1, courses=make_courses())
    assert len(recommendations) == 1
    assert recommendations[0]["code"] == "CRS-K8S"
    assert recommender.recommend(employee, role, courses=[]) == []
    assert recommender.recommend(employee, role, top_k=0, courses=make_courses()) == []


def test_gap_overlap_is_weighted_toward_high_priority_skills(recommender: CourseRecommender, role: dict) -> None:
    employee = {"raw_skills": "SQL:3; Docker:1", "years_experience": 4}
    gap_result = GapEngine().compute(employee, role)
    recommendations = recommender.recommend(employee, role, gap_result=gap_result, courses=make_courses())
    by_code = {item["code"]: item for item in recommendations}

    # Kubernetes is missing (weight 4). Docker is below target (weight 5).
    assert set(by_code) == {"CRS-DOCKER", "CRS-K8S"}
    assert by_code["CRS-K8S"]["gap_overlap_score"] > by_code["CRS-DOCKER"]["gap_overlap_score"]
    assert recommendations[0]["code"] == "CRS-K8S"


def test_recommender_reads_canonical_names_and_ignores_unknown_targets(recommender: CourseRecommender, role: dict) -> None:
    employee = {"raw_skills": "SQL:4", "years_experience": 4}
    courses = [
        {
            "id": 99, "code": "CRS-UNKNOWN", "title": "Mystery Course", "provider": "Lab", "level": "Beginner",
            "duration_hours": 4, "target_skills": ["Quantum Basket Weaving"], "skill_tags": [], "syllabus_keywords": [],
            "description": "", "rating": 5.0, "url": None,
        }
    ]
    assert recommender.recommend(employee, role, courses=courses) == []
