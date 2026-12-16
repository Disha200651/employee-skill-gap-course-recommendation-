from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from app.ml.gap_engine import GapEngine
from app.ml.normalizer import SkillNormalizer
from app.ml.resume_parser import parse_resume_text
from app.ml.role_matcher import recommend_roles

DATA_RESUME = """
PRIYA SAMPLE
Data Analyst with 3 years of experience.

SKILLS
SQL, Python, pandas, statistics, data visualization, data analysis

EDUCATION
B.Sc. in Statistics, Example University
"""


def _role(role_id: int, code: str, title: str, seniority: str, skills: list[tuple[str, str, str, int, int]]) -> dict:
    return {
        "id": role_id,
        "code": code,
        "title": title,
        "department": "Data" if "Data" in title else "Engineering",
        "seniority_level": seniority,
        "summary": f"Work as a {title}.",
        "required_skills": [
            {
                "skill_id": skill_id,
                "name": name,
                "category": category,
                "weight": weight,
                "target_proficiency": target,
            }
            for skill_id, name, category, weight, target in skills
        ],
        "preferred_skills": [],
    }


def test_resume_and_profile_merge_recommends_matching_role() -> None:
    normalizer = SkillNormalizer()
    parsed = parse_resume_text(DATA_RESUME, normalizer)
    assert parsed["skills"]

    roles = [
        _role(
            1,
            "ROLE-BE",
            "Backend Engineer",
            "Mid-Level",
            [
                ("python", "Python", "Programming", 5, 4),
                ("fastapi", "FastAPI", "Backend & APIs", 5, 4),
                ("rest-apis", "REST APIs", "Backend & APIs", 5, 4),
                ("docker", "Docker", "Cloud & DevOps", 4, 3),
            ],
        ),
        _role(
            2,
            "ROLE-DA",
            "Data Analyst",
            "Junior",
            [
                ("sql", "SQL", "Databases", 5, 4),
                ("data-analysis", "Data Analysis", "Data & Analytics", 5, 4),
                ("data-visualization", "Data Visualization", "Data & Analytics", 4, 3),
                ("statistics", "Statistics", "Data & Analytics", 4, 3),
                ("python", "Python", "Programming", 3, 3),
                ("pandas", "pandas", "Data & Analytics", 3, 3),
            ],
        ),
    ]
    employee = {
        "id": 1,
        "code": "EMP-TEST",
        "name": "Priya Sample",
        "current_role": "Data Analyst",
        "department": "Data",
        "years_experience": 3,
        "qualifications": "B.Sc. in Statistics",
        # Profile has SQL only; resume adds pandas, statistics, Python, and data visualization.
        "raw_skills": "sql:4",
    }
    result = recommend_roles(
        employee,
        roles,
        normalizer=normalizer,
        gap_engine=GapEngine(normalizer),
        resume_skills=parsed["skills"],
        resume_text=DATA_RESUME,
        resume_source="priya.txt",
        resume_used=True,
        top_k=2,
    )
    assert result["resume_used"] is True
    assert result["resume_source"] == "priya.txt"
    assert result["profile_skills_found"] == 1
    assert result["resume_skills_found"] >= 5
    assert result["total_skills_used"] >= 6
    assert result["best_fit_role"] is not None
    assert result["best_fit_role"]["role_code"] == "ROLE-DA"
    assert result["best_fit_role"]["fit_score"] > result["recommendations"][1]["fit_score"]
    assert result["best_fit_role"]["title_alignment"] == "exact"
    assert any("pandas" in skill.lower() for skill in result["best_fit_role"]["matched_skills"])
    assert result["best_fit_role"]["reasons"]
    assert result["top_domains"]


def _register_employee(client: TestClient) -> dict:
    email = f"jobmatch-{uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/auth/register",
        json={"name": "Job Match User", "email": email, "password": "StrongPass@123", "role": "employee"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_job_match_api_uses_profile_and_pasted_resume(client: TestClient, employee_headers: dict) -> None:
    own = client.post(
        "/api/job-match/recommend",
        headers=employee_headers,
        data={"employee_id": "1", "top_k": "5"},
    )
    assert own.status_code == 200, own.text
    payload = own.json()
    assert payload["employee_id"] == 1
    assert payload["resume_used"] is False
    assert payload["best_fit_role"] is not None
    assert len(payload["recommendations"]) == 5
    scores = [item["fit_score"] for item in payload["recommendations"]]
    assert scores == sorted(scores, reverse=True)
    for item in payload["recommendations"]:
        assert 0.0 <= item["fit_score"] <= 100.0
        assert item["reason"]
        assert item["required_count"] >= 1

    # Override profile details and add resume text; the best role should follow the resume.
    resume_call = client.post(
        "/api/job-match/recommend",
        headers=employee_headers,
        data={
            "employee_id": "1",
            "current_role": "Data Analyst",
            "department": "Data",
            "years_experience": "3",
            "qualifications": "B.Sc. in Statistics",
            "raw_skills": "",
            "text": DATA_RESUME,
            "top_k": "5",
        },
    )
    assert resume_call.status_code == 200, resume_call.text
    resume_payload = resume_call.json()
    assert resume_payload["resume_used"] is True
    assert resume_payload["resume_source"] == "pasted text"
    assert resume_payload["resume_skills_found"] >= 5
    assert resume_payload["best_fit_role"]["role_title"] == "Data Analyst"
    assert resume_payload["best_fit_role"]["fit_label"] in {
        "Strong match",
        "Good match",
        "Possible match",
        "Stretch match",
    }


def test_job_match_api_enforces_access_and_requires_profile_data(client: TestClient, employee_headers: dict) -> None:
    registered = _register_employee(client)
    headers = {"Authorization": f"Bearer {registered['access_token']}"}

    forbidden = client.post(
        "/api/job-match/recommend",
        headers=headers,
        data={"employee_id": "1"},
    )
    assert forbidden.status_code == 403, forbidden.text

    empty = client.post(
        "/api/job-match/recommend",
        headers=headers,
        data={"employee_id": str(registered["user"]["employee_id"])},
    )
    assert empty.status_code == 422, empty.text

    invalid_resume = client.post(
        "/api/job-match/recommend",
        headers=headers,
        data={
            "employee_id": str(registered["user"]["employee_id"]),
            "raw_skills": "Python:4; SQL:3",
        },
        files={"file": ("resume.exe", b"MZ", "application/octet-stream")},
    )
    assert invalid_resume.status_code == 422, invalid_resume.text
    assert "Unsupported file type" in invalid_resume.json()["detail"]
