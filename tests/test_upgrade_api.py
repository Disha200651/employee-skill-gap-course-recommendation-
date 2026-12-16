from __future__ import annotations

import io
from uuid import uuid4

from docx import Document
from fastapi.testclient import TestClient


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8]}"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


RESUME_TEXT = """
Jordan Lee
Backend Engineer with 6+ years of experience.
Skills: Python, FastAPI, Django, PostgreSQL, Docker, Kubernetes, CI/CD, REST APIs, Playwright, NLP, Machine Learning.
EDUCATION
B.Tech in Computer Science
"""


def test_public_registration_cannot_create_hr_account(client: TestClient) -> None:
    email = f"{unique('wannabe-hr')}@example.com"
    response = client.post(
        "/api/auth/register",
        json={"name": "Not HR", "email": email, "password": "StrongPass@123", "role": "hr_manager"},
    )
    assert response.status_code == 403
    assert "employee accounts only" in response.json()["detail"].lower()
    login = client.post("/api/auth/login", json={"email": email, "password": "StrongPass@123"})
    assert login.status_code == 401


def test_resume_parse_endpoint_txt_paste_and_docx(client: TestClient, employee_headers: dict) -> None:
    upload = client.post(
        "/api/resume/parse",
        headers=employee_headers,
        files={"file": ("jordan_resume.txt", RESUME_TEXT.encode("utf-8"), "text/plain")},
    )
    assert upload.status_code == 200, upload.text
    payload = upload.json()
    ids = {item["skill_id"] for item in payload["skills"]}
    assert {"python", "fastapi", "django", "postgresql", "docker", "kubernetes", "ci-cd", "rest-apis", "playwright", "nlp", "machine-learning"} <= ids
    assert payload["years_experience"] == 6.0
    assert any("B.Tech" in item for item in payload["qualifications"])
    assert payload["source_name"] == "jordan_resume.txt"

    pasted = client.post(
        "/api/resume/parse",
        headers=employee_headers,
        data={"text": "Skills: py, k8s, ci/cd, postgresql. 3 years of experience. B.Sc in Statistics."},
    )
    assert pasted.status_code == 200, pasted.text
    pasted_payload = pasted.json()
    assert {"python", "kubernetes", "ci-cd", "postgresql"} <= {item["skill_id"] for item in pasted_payload["skills"]}
    assert pasted_payload["years_experience"] == 3.0
    assert pasted_payload["source_name"] == "pasted text"

    document = Document()
    document.add_paragraph("Jordan Lee")
    document.add_paragraph("Skills: Docker, Kubernetes, Python, FastAPI")
    buffer = io.BytesIO()
    document.save(buffer)
    docx_resp = client.post(
        "/api/resume/parse",
        headers=employee_headers,
        files={"file": ("jordan.docx", buffer.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert docx_resp.status_code == 200, docx_resp.text
    assert {"docker", "kubernetes", "python", "fastapi"} <= {item["skill_id"] for item in docx_resp.json()["skills"]}

    empty = client.post("/api/resume/parse", headers=employee_headers, data={"text": "   "})
    assert empty.status_code == 422
    unsupported = client.post(
        "/api/resume/parse",
        headers=employee_headers,
        files={"file": ("virus.exe", b"MZ", "application/octet-stream")},
    )
    assert unsupported.status_code == 422
    unauthenticated = client.post("/api/resume/parse", data={"text": "Python"})
    assert unauthenticated.status_code == 401


def _register_employee(client: TestClient, name: str = "Question User") -> dict:
    email = f"{unique('question')}@example.com"
    response = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "StrongPass@123", "role": "employee"},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    payload["_email"] = email
    return payload


def test_questionnaire_persistence_live_calibration_and_ownership(
    client: TestClient, employee_headers: dict, hr_headers: dict
) -> None:
    session = _register_employee(client, "Question User")
    headers = bearer(session["access_token"])
    employee_id = session["user"]["employee_id"]
    roles = client.get("/api/roles", headers=hr_headers).json()
    backend_role = next(role for role in roles if role["code"] == "ROLE-BE")
    role_id = backend_role["id"]

    # Baseline analysis with no saved answers.
    update = client.put(
        f"/api/employees/{employee_id}",
        headers=headers,
        json={
            "current_role": "Backend Developer",
            "raw_skills": "py:4; postgres:3; rest api:4; docker:2; git:4; sql:3; redis:2; k8s:1",
            "target_role_id": role_id,
            "years_experience": 4,
        },
    )
    assert update.status_code == 200, update.text
    baseline = client.post(
        "/api/gap-analysis/compute",
        headers=headers,
        json={"employee_id": employee_id, "target_role_id": role_id, "persist": False, "top_k": 5},
    )
    assert baseline.status_code == 200, baseline.text
    assert baseline.json()["calibration"]["applied"] is False
    assert baseline.json()["readiness_pct"] == 75.86

    questionnaire = client.get(f"/api/roles/{role_id}/questionnaire", headers=headers)
    assert questionnaire.status_code == 200, questionnaire.text
    meta = questionnaire.json()
    assert meta["role_code"] == "ROLE-BE"
    assert 4 <= len(meta["questions"]) <= 6
    assert len(meta["weekly_hours_options"]) == 4
    assert meta["answers"] == {}
    assert all(question["skill_names"] for question in meta["questions"])
    assert all(len(question["options"]) >= 3 for question in meta["questions"])

    answers = {
        "be_api": "none",
        "be_python": "course",
        "be_db": "shipped",
        "be_containers": "none",
        "be_scale": "none",
    }
    saved = client.post(
        "/api/roles/questionnaire",
        headers=headers,
        json={"employee_id": employee_id, "role_id": role_id, "answers": answers, "weekly_study_hours": 1},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["answers"] == answers
    assert saved.json()["weekly_study_hours"] == 1.0
    reloaded = client.get(f"/api/roles/{role_id}/questionnaire", headers=headers).json()
    assert reloaded["answers"] == answers
    assert reloaded["weekly_study_hours"] == 1.0

    # Gap compute uses saved answers automatically when payload has no new answers.
    with_saved = client.post(
        "/api/gap-analysis/compute",
        headers=headers,
        json={"employee_id": employee_id, "target_role_id": role_id, "persist": True, "top_k": 5},
    )
    assert with_saved.status_code == 200, with_saved.text
    saved_result = with_saved.json()
    assert saved_result["calibration"]["applied"] is True
    assert saved_result["calibration"]["weekly_study_hours"] == 1.0
    assert saved_result["calibration"]["pacing"]["key"] == "light"
    assert saved_result["calibration"]["answers_source"] == "saved"
    assert saved_result["calibration"]["answered_count"] == 5
    assert saved_result["readiness_pct"] != baseline.json()["readiness_pct"]
    assert saved_result["trends"]["role_code"] == "ROLE-BE"
    assert {gap["skill_id"] for gap in saved_result["high_priority_trend_gaps"]} == {"fastapi", "microservices", "docker"}
    assert saved_result["learning_path"][0]["phase"] == "Foundation"
    assert len(saved_result["recommendations"]) >= 1
    first_rec = saved_result["recommendations"][0]
    assert {"addressed_skills", "match_score", "trend_priority_score", "time_fit_score"} <= set(first_rec)

    # Ad hoc answers update the live result immediately without persisting when persist=false.
    live = client.post(
        "/api/gap-analysis/compute",
        headers=headers,
        json={
            "employee_id": employee_id,
            "target_role_id": role_id,
            "persist": False,
            "answers": {
                "be_api": "owned",
                "be_python": "owned",
                "be_db": "owned",
                "be_containers": "owned",
                "be_scale": "owned",
            },
            "weekly_study_hours": 10,
        },
    )
    assert live.status_code == 200, live.text
    live_result = live.json()
    assert live_result["calibration"]["answers_source"] == "request"
    assert live_result["calibration"]["pacing"]["key"] == "intensive"
    assert live_result["calibration"]["theory_discounts"] == []
    assert live_result["readiness_pct"] > saved_result["readiness_pct"]
    # Saved answers remain unchanged after the ad hoc compute.
    still_saved = client.get(f"/api/roles/{role_id}/questionnaire", headers=headers).json()
    assert still_saved["answers"] == answers
    assert still_saved["weekly_study_hours"] == 1.0

    invalid_question = client.post(
        "/api/roles/questionnaire",
        headers=headers,
        json={"employee_id": employee_id, "role_id": role_id, "answers": {"nope": "none"}},
    )
    assert invalid_question.status_code == 422
    invalid_option = client.post(
        "/api/roles/questionnaire",
        headers=headers,
        json={"employee_id": employee_id, "role_id": role_id, "answers": {"be_api": "guru"}},
    )
    assert invalid_option.status_code == 422

    # Ownership checks: another employee cannot read or write these answers.
    employees = client.get("/api/employees", headers=hr_headers).json()
    other = next(item for item in employees if item["code"] == "EMP-002")
    assert client.get(f"/api/roles/{role_id}/questionnaire?employee_id={other['id']}", headers=headers).status_code == 403
    assert (
        client.post(
            "/api/roles/questionnaire",
            headers=headers,
            json={"employee_id": other["id"], "role_id": role_id, "answers": {}},
        ).status_code
        == 403
    )
    # HR can read another employee's saved answers.
    hr_view = client.get(f"/api/roles/{role_id}/questionnaire?employee_id={employee_id}", headers=hr_headers)
    assert hr_view.status_code == 200
    assert hr_view.json()["answers"] == answers


def test_trends_endpoint_roles_and_employee_annotation(
    client: TestClient, hr_headers: dict, employee_headers: dict
) -> None:
    roles = client.get("/api/roles", headers=hr_headers).json()
    backend_role = next(role for role in roles if role["code"] == "ROLE-BE")
    employees = client.get("/api/employees", headers=hr_headers).json()
    aarav = next(item for item in employees if item["code"] == "EMP-001")
    other = next(item for item in employees if item["code"] == "EMP-002")

    role_trends = client.get(f"/api/trends/roles/{backend_role['id']}", headers=hr_headers)
    assert role_trends.status_code == 200, role_trends.text
    trends = role_trends.json()
    assert trends["role_code"] == "ROLE-BE"
    assert trends["outlook"]
    assert trends["market_growth_pct"] > 0
    by_name = {row["name"]: row for row in trends["skills"]}
    assert by_name["FastAPI"]["demand_tier_label"] == "Rising / High-Demand"
    assert by_name["FastAPI"]["trend_momentum_label"] == "High Growth"
    assert by_name["Python"]["demand_tier_label"] == "Core Requirement"
    assert by_name["Redis"]["demand_tier_label"] == "Nice-to-Have"
    assert trends["tier_counts"]["core"] > 0
    assert trends["momentum_counts"]["high_growth"] > 0

    annotated = client.get(f"/api/trends/roles/{backend_role['id']}?employee_id={aarav['id']}", headers=employee_headers)
    assert annotated.status_code == 200, annotated.text
    annotated_payload = annotated.json()
    assert {gap["name"] for gap in annotated_payload["high_priority_trend_gaps"]} == {"FastAPI", "Microservices", "Docker"}
    fastapi_row = next(row for row in annotated_payload["skills"] if row["name"] == "FastAPI")
    assert fastapi_row["is_gap"] is True and fastapi_row["status"] == "gap"

    forbidden = client.get(f"/api/trends/roles/{backend_role['id']}?employee_id={other['id']}", headers=employee_headers)
    assert forbidden.status_code == 403
    assert client.get(f"/api/trends/roles/{backend_role['id']}").status_code == 401
    assert client.get("/api/trends/roles/999999", headers=hr_headers).status_code == 404


def test_kaggle_mapped_catalog_is_seeded_and_analyzable(client: TestClient, hr_headers: dict, employee_headers: dict) -> None:
    roles = client.get("/api/roles", headers=hr_headers).json()
    courses = client.get("/api/courses", headers=hr_headers).json()
    role_codes = {role["code"] for role in roles}
    course_codes = {course["code"] for course in courses}
    assert {"KG-R005", "KG-R006", "KG-R028", "KG-R029"} <= role_codes
    assert len(roles) >= 15
    assert len(courses) >= 100
    assert any(code.startswith("KG-UD-") for code in course_codes)
    assert any(code.startswith("KG-CR-") for code in course_codes)

    data_scientist = next(role for role in roles if role["code"] == "KG-R028")
    assert len(data_scientist["required_skills"]) >= 4
    mapped_course = next(course for course in courses if course["code"].startswith("KG-UD-"))
    assert mapped_course["target_skills"]

    employees = client.get("/api/employees", headers=hr_headers).json()
    aarav = next(item for item in employees if item["code"] == "EMP-001")
    analysis = client.post(
        "/api/gap-analysis/compute",
        headers=employee_headers,
        json={"employee_id": aarav["id"], "target_role_id": data_scientist["id"], "persist": False, "top_k": 5},
    )
    assert analysis.status_code == 200, analysis.text
    result = analysis.json()
    assert result["target_role_code"] == "KG-R028"
    assert 0 <= result["readiness_pct"] <= 100
    assert result["trends"]["role_code"] == "KG-R028"
    assert len(result["trends"]["skills"]) >= len(data_scientist["required_skills"])
    if result["recommendations"]:
        assert result["recommendations"][0]["match_reason"].startswith("Covers ")
