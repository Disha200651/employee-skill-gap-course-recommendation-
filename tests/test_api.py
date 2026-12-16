from __future__ import annotations

import json
from uuid import uuid4

from fastapi.testclient import TestClient

from conftest import EMPLOYEE_EMAIL, EMPLOYEE_PASSWORD, HR_EMAIL, HR_PASSWORD


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8]}"


def register_employee(client: TestClient, name: str = "New Employee") -> dict:
    email = f"{unique('user')}@example.com"
    response = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "StrongPass@123", "role": "employee"},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    payload["_email"] = email
    return payload


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Health and authentication
# ---------------------------------------------------------------------------
def test_health_and_protected_routes(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    for path in ("/api/employees", "/api/roles", "/api/courses", "/api/auth/me", "/api/evaluation/metrics"):
        response = client.get(path)
        assert response.status_code == 401, path


def test_login_me_refresh_and_logout(client: TestClient, hr_headers: dict) -> None:
    bad = client.post("/api/auth/login", json={"email": HR_EMAIL, "password": "WrongPassword1"})
    assert bad.status_code == 401

    login = client.post("/api/auth/login", json={"email": HR_EMAIL, "password": HR_PASSWORD})
    assert login.status_code == 200
    tokens = login.json()
    assert tokens["token_type"] == "bearer"
    assert tokens["user"]["role"] == "hr_manager"
    assert tokens["user"]["employee_id"] is None

    me = client.get("/api/auth/me", headers=bearer(tokens["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == HR_EMAIL

    # A refresh token is not accepted as an access token.
    wrong_type = client.get("/api/auth/me", headers=bearer(tokens["refresh_token"]))
    assert wrong_type.status_code == 401

    refreshed = client.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]

    invalid_refresh = client.post("/api/auth/refresh", json={"refresh_token": "not-a-real-token"})
    assert invalid_refresh.status_code == 401

    logout = client.post("/api/auth/logout", headers=hr_headers)
    assert logout.status_code == 200

    employee_login = client.post("/api/auth/login", json={"email": EMPLOYEE_EMAIL, "password": EMPLOYEE_PASSWORD})
    assert employee_login.status_code == 200
    assert employee_login.json()["user"]["role"] == "employee"
    assert employee_login.json()["user"]["employee_code"] == "EMP-001"


def test_register_creates_employee_profile_and_rejects_duplicates(client: TestClient) -> None:
    session = register_employee(client, "Asha Rao")
    headers = bearer(session["access_token"])

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["role"] == "employee"
    assert me.json()["employee_id"] is not None

    own = client.get("/api/employees", headers=headers)
    assert own.status_code == 200
    assert len(own.json()) == 1
    profile = own.json()[0]
    assert profile["name"] == "Asha Rao"
    assert profile["target_role_id"] is None
    assert profile["raw_skills"] == ""

    duplicate = client.post(
        "/api/auth/register",
        json={"name": "Asha Again", "email": session["_email"], "password": "StrongPass@123"},
    )
    assert duplicate.status_code == 409

    short_password = client.post(
        "/api/auth/register",
        json={"name": "Short Pass", "email": f"{unique('short')}@example.com", "password": "short"},
    )
    assert short_password.status_code == 422


def test_registration_links_hr_provisioned_employee_profile(client: TestClient, hr_headers: dict) -> None:
    email = f"{unique('provisioned')}@example.com"
    created = client.post(
        "/api/employees",
        headers=hr_headers,
        json={
            "name": "Provisioned Person",
            "email": email,
            "current_role": "Data Analyst",
            "department": "Data",
            "years_experience": 2,
            "qualifications": "B.Sc Statistics",
            "raw_skills": "sql:4; pandas:2",
        },
    )
    assert created.status_code == 201, created.text
    employee_id = created.json()["id"]

    registered = client.post(
        "/api/auth/register",
        json={"name": "Provisioned Person", "email": email, "password": "StrongPass@123", "role": "employee"},
    )
    assert registered.status_code == 201, registered.text
    assert registered.json()["user"]["employee_id"] == employee_id

    own = client.get(f"/api/employees/{employee_id}", headers=bearer(registered.json()["access_token"]))
    assert own.status_code == 200
    assert own.json()["raw_skills"] == "sql:4; pandas:2"


# ---------------------------------------------------------------------------
# Ownership, roles, and employee profile updates
# ---------------------------------------------------------------------------
def test_employee_cannot_access_or_modify_other_records(
    client: TestClient, employee_headers: dict, hr_headers: dict
) -> None:
    listing = client.get("/api/employees", headers=employee_headers)
    assert listing.status_code == 200
    assert [item["code"] for item in listing.json()] == ["EMP-001"]

    hr_me = client.get("/api/auth/me", headers=hr_headers).json()
    assert hr_me["role"] == "hr_manager"

    all_employees = client.get("/api/employees", headers=hr_headers)
    assert all_employees.status_code == 200
    assert len(all_employees.json()) >= 12
    other = all_employees.json()[1]
    assert other["code"] == "EMP-002"

    assert client.get(f"/api/employees/{other['id']}", headers=employee_headers).status_code == 403
    assert (
        client.put(f"/api/employees/{other['id']}", headers=employee_headers, json={"raw_skills": "py:5"}).status_code
        == 403
    )
    assert (
        client.post(
            "/api/gap-analysis/compute",
            headers=employee_headers,
            json={"employee_id": other["id"], "persist": False},
        ).status_code
        == 403
    )

    # Employees cannot use HR-only endpoints.
    role_payload = {
        "title": "Blocked Role",
        "department": "Engineering",
        "seniority_level": "Mid-Level",
        "summary": "Should not be created",
        "required_skills": [{"skill": "Python", "weight": 5, "target_proficiency": 4}],
    }
    assert client.post("/api/roles", headers=employee_headers, json=role_payload).status_code == 403
    course_payload = {
        "title": "Blocked Course",
        "provider": "Nobody",
        "level": "Beginner",
        "duration_hours": 4,
        "target_skills": ["Python"],
    }
    assert client.post("/api/courses", headers=employee_headers, json=course_payload).status_code == 403
    assert client.get("/api/evaluation/metrics", headers=employee_headers).status_code == 403
    assert (
        client.post(
            "/api/datasets/import",
            headers=employee_headers,
            data={"dataset_type": "courses"},
            files={"file": ("x.csv", b"title,provider,level,duration_hours,target_skills\nA,B,Beginner,1,Python\n", "text/csv")},
        ).status_code
        == 403
    )
    assert client.post("/api/employees", headers=employee_headers, json={"name": "X Y", "email": "x@example.com"}).status_code == 403


def test_employee_updates_own_profile_and_live_normalization(client: TestClient, hr_headers: dict) -> None:
    session = register_employee(client, "Profile Editor")
    headers = bearer(session["access_token"])
    employee_id = session["user"]["employee_id"]
    roles = client.get("/api/roles", headers=headers).json()
    backend_role = next(role for role in roles if role["code"] == "ROLE-BE")

    update = client.put(
        f"/api/employees/{employee_id}",
        headers=headers,
        json={
            "current_role": "Junior Backend Developer",
            "department": "Engineering",
            "years_experience": 2.5,
            "qualifications": "B.E. Computer Science",
            "raw_skills": "py:4; postgres:3; rest api:3; docker:2; k8s:1; Quantum Basket Weaving",
            "target_role_id": backend_role["id"],
        },
    )
    assert update.status_code == 200, update.text
    profile = update.json()
    assert profile["target_role_code"] == "ROLE-BE"
    assert profile["years_experience"] == 2.5
    skill_ids = {item["skill_id"] for item in profile["normalized_skills"]}
    assert {"python", "postgresql", "rest-apis", "docker", "kubernetes"} <= skill_ids
    assert profile["unmatched_skills"] == ["Quantum Basket Weaving"]

    normalize = client.post("/api/skills/normalize", headers=headers, json={"raw_skills": "ts:4; k8s; ci/cd:3; ReactJS:Advanced"})
    assert normalize.status_code == 200
    result = normalize.json()
    assert [item["skill_id"] for item in result["skills"]] == ["typescript", "kubernetes", "ci-cd", "react"]
    assert result["unmatched_skills"] == []

    bad_role = client.put(f"/api/employees/{employee_id}", headers=headers, json={"target_role_id": 999999})
    assert bad_role.status_code == 422

    # A user without a target role gets a clear error on gap computation.
    empty_session = register_employee(client, "No Target")
    no_target = client.post(
        "/api/gap-analysis/compute",
        headers=bearer(empty_session["access_token"]),
        json={"employee_id": empty_session["user"]["employee_id"], "persist": False},
    )
    assert no_target.status_code == 400
    assert "target role" in no_target.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Gap analysis and recommendations
# ---------------------------------------------------------------------------
def test_gap_analysis_for_seeded_employee(client: TestClient, hr_headers: dict, employee_headers: dict) -> None:
    employees = client.get("/api/employees", headers=hr_headers).json()
    aarav = next(item for item in employees if item["code"] == "EMP-001")
    roles = client.get("/api/roles", headers=hr_headers).json()
    backend_role = next(role for role in roles if role["code"] == "ROLE-BE")

    response = client.post(
        "/api/gap-analysis/compute",
        headers=employee_headers,
        json={"employee_id": aarav["id"], "target_role_id": backend_role["id"], "top_k": 5},
    )
    assert response.status_code == 200, response.text
    result = response.json()

    assert result["employee_code"] == "EMP-001"
    assert result["target_role_code"] == "ROLE-BE"
    assert result["analysis_id"] is not None
    assert result["readiness_pct"] == 75.86
    assert result["gap_score"] == 24.14
    assert result["stats"]["total_required"] == 8
    assert result["stats"]["matched_count"] == 5
    assert result["stats"]["gap_count"] == 3
    assert result["stats"]["missing_count"] == 2
    assert result["stats"]["below_target_count"] == 1
    assert {item["name"] for item in result["gap_skills"]} == {"FastAPI", "Microservices", "Docker"}
    assert {item["name"] for item in result["matched_skills"]} == {"Python", "REST APIs", "SQL", "PostgreSQL", "Git"}
    assert 0.0 <= result["cosine_similarity"] <= 1.0

    recommendations = result["recommendations"]
    assert 1 <= len(recommendations) <= 5
    assert recommendations[0]["code"] == "CRS-BE-201"
    scores = [item["relevance_score"] for item in recommendations]
    assert scores == sorted(scores, reverse=True)
    gap_names = {item["name"] for item in result["gap_skills"]}
    for item in recommendations:
        assert 0.0 <= item["relevance_score"] <= 100.0
        assert item["match_reason"].startswith("Covers ")
        assert set(item["addressed_gap_skills"]) <= gap_names
        assert len(item["addressed_gap_skills"]) >= 1

    # Performing the same analysis without persistence must not return an analysis id.
    no_persist = client.post(
        "/api/gap-analysis/compute",
        headers=hr_headers,
        json={"employee_id": aarav["id"], "target_role_id": backend_role["id"], "persist": False, "top_k": 3},
    )
    assert no_persist.status_code == 200
    assert no_persist.json()["analysis_id"] is None
    assert len(no_persist.json()["recommendations"]) == 3

    # Using the employee's saved target role works when target_role_id is omitted.
    implicit = client.post(
        "/api/gap-analysis/compute",
        headers=employee_headers,
        json={"employee_id": aarav["id"], "persist": False},
    )
    assert implicit.status_code == 200
    assert implicit.json()["target_role_code"] == "ROLE-BE"


def test_gap_analysis_returns_empty_recommendations_for_fully_ready_employee(
    client: TestClient, hr_headers: dict
) -> None:
    employees = client.get("/api/employees", headers=hr_headers).json()
    neha = next(item for item in employees if item["code"] == "EMP-009")
    response = client.post(
        "/api/gap-analysis/compute",
        headers=hr_headers,
        json={"employee_id": neha["id"], "persist": False},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["readiness_pct"] == 100.0
    assert result["gap_score"] == 0.0
    assert result["gap_skills"] == []
    assert result["recommendations"] == []


# ---------------------------------------------------------------------------
# Evaluation endpoint (placed before mutations to non-benchmark catalog data)
# ---------------------------------------------------------------------------
def test_evaluation_metrics_endpoint(client: TestClient, hr_headers: dict) -> None:
    response = client.get("/api/evaluation/metrics", headers=hr_headers)
    assert response.status_code == 200, response.text
    metrics = response.json()
    assert metrics["cases_count"] == 11
    assert metrics["k_values"] == [3, 5]
    for key in ("precision_at_3", "precision_at_5", "recall_at_3", "recall_at_5", "mrr"):
        assert 0.0 <= metrics[key] <= 1.0
    assert metrics["precision_at_3"] >= 0.7
    assert metrics["mrr"] >= 0.8
    assert len(metrics["cases"]) == 11
    for case in metrics["cases"]:
        assert "recommended_courses" in case and "relevant_courses" in case
        assert "reciprocal_rank" in case and "readiness_pct" in case


# ---------------------------------------------------------------------------
# Catalog management
# ---------------------------------------------------------------------------
def test_hr_creates_updates_roles_and_courses(client: TestClient, hr_headers: dict) -> None:
    role_code = unique("ROLE-API")
    role_payload = {
        "code": role_code,
        "title": "API Test Engineer",
        "department": "Quality",
        "seniority_level": "Mid-Level",
        "summary": "Test APIs and pipelines.",
        "required_skills": [
            {"skill": "rest api", "weight": 5, "target_proficiency": 4},
            {"skill": "k8s", "weight": 3, "target_proficiency": 3},
        ],
        "preferred_skills": ["Docker", "ci/cd"],
    }
    created = client.post("/api/roles", headers=hr_headers, json=role_payload)
    assert created.status_code == 201, created.text
    role = created.json()
    assert role["code"] == role_code.upper()
    assert {item["name"] for item in role["required_skills"]} == {"REST APIs", "Kubernetes"}
    assert {item["name"] for item in role["preferred_skills"]} == {"Docker", "CI/CD"}

    duplicate = client.post("/api/roles", headers=hr_headers, json=role_payload)
    assert duplicate.status_code == 409

    unknown_skill = client.post(
        "/api/roles",
        headers=hr_headers,
        json={**role_payload, "code": unique("ROLE-BAD"), "required_skills": [{"skill": "Quantum Basket Weaving", "weight": 3, "target_proficiency": 3}]},
    )
    assert unknown_skill.status_code == 422

    updated = client.put(
        f"/api/roles/{role['id']}",
        headers=hr_headers,
        json={"title": "Senior API Test Engineer", "preferred_skills": ["Docker"]},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Senior API Test Engineer"
    assert [item["name"] for item in updated.json()["preferred_skills"]] == ["Docker"]

    course_code = unique("CRS-API")
    course_payload = {
        "code": course_code,
        "title": "Kubernetes API Testing Lab",
        "provider": "Test Provider",
        "level": "Intermediate",
        "duration_hours": 6,
        "target_skills": ["REST APIs", "k8s"],
        "skill_tags": ["api", "kubernetes"],
        "syllabus_keywords": ["postman", "pods"],
        "description": "Short practical lab.",
        "rating": 4.4,
    }
    created_course = client.post("/api/courses", headers=hr_headers, json=course_payload)
    assert created_course.status_code == 201, created_course.text
    course = created_course.json()
    assert course["target_skills"] == ["REST APIs", "Kubernetes"]

    bad_course = client.post(
        "/api/courses",
        headers=hr_headers,
        json={**course_payload, "code": unique("CRS-BAD"), "target_skills": ["Quantum Basket Weaving"]},
    )
    assert bad_course.status_code == 422

    duplicate_course = client.post("/api/courses", headers=hr_headers, json=course_payload)
    assert duplicate_course.status_code == 409

    updated_course = client.put(
        f"/api/courses/{course['id']}", headers=hr_headers, json={"level": "Advanced", "rating": 4.8}
    )
    assert updated_course.status_code == 200
    assert updated_course.json()["level"] == "Advanced"
    assert updated_course.json()["rating"] == 4.8

    # Both lists are readable by employees.
    employee_login = client.post("/api/auth/login", json={"email": EMPLOYEE_EMAIL, "password": EMPLOYEE_PASSWORD}).json()
    headers = bearer(employee_login["access_token"])
    assert any(item["id"] == role["id"] for item in client.get("/api/roles", headers=headers).json())
    assert any(item["id"] == course["id"] for item in client.get("/api/courses", headers=headers).json())


# ---------------------------------------------------------------------------
# Dataset import validation
# ---------------------------------------------------------------------------
def test_import_employees_validation_duplicates_and_upsert(client: TestClient, hr_headers: dict) -> None:
    email_a = f"{unique('import-a')}@example.com"
    email_b = f"{unique('import-b')}@example.com"
    csv_body = (
        "employee_id,name,email,current_role,department,years_experience,qualifications,raw_skills,target_role\n"
        f",Imported One,{email_a},Data Analyst,Data,2,B.Sc Statistics,sql:4; pandas:3,ROLE-DA\n"
        f",Bad Row,not-an-email,Data Analyst,Data,abc,B.Sc,sql:2,ROLE-DA\n"
        f",Imported One Updated,{email_a},Data Analyst,Data,3,B.Sc Statistics,sql:4; pandas:4; py:3,ROLE-DA\n"
    )
    response = client.post(
        "/api/datasets/import",
        headers=hr_headers,
        data={"dataset_type": "employees", "upsert": "true"},
        files={"file": ("employees_import.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["dataset_type"] == "employees"
    assert result["rows_total"] == 3
    assert result["created"] == 1
    assert result["updated"] == 1
    assert result["skipped"] == 1
    bad_row_errors = [error for error in result["errors"] if error["row"] == 3]
    assert len(bad_row_errors) == 2
    assert {error["field"] for error in bad_row_errors} == {"email", "years_experience"}

    employees = client.get("/api/employees", headers=hr_headers).json()
    imported = next(item for item in employees if item["email"] == email_a)
    assert imported["name"] == "Imported One Updated"
    assert imported["years_experience"] == 3.0
    assert imported["target_role_code"] == "ROLE-DA"
    assert any(skill["skill_id"] == "pandas" and skill["proficiency"] == 4.0 for skill in imported["normalized_skills"])

    # Same email with upsert=false is skipped, not overwritten.
    skip_body = (
        "employee_id,name,email,current_role,department,years_experience,qualifications,raw_skills,target_role\n"
        f",Should Not Replace,{email_a},Analyst,Data,1,B.Sc,sql:1,ROLE-DA\n"
    )
    skipped = client.post(
        "/api/datasets/import",
        headers=hr_headers,
        data={"dataset_type": "employees", "upsert": "false"},
        files={"file": ("duplicate.csv", skip_body.encode("utf-8"), "text/csv")},
    )
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["created"] == 0
    assert skipped.json()["updated"] == 0
    assert skipped.json()["skipped"] == 1
    assert skipped.json()["errors"] == []
    employees = client.get("/api/employees", headers=hr_headers).json()
    assert next(item for item in employees if item["email"] == email_a)["name"] == "Imported One Updated"

    # JSON list import for another employee.
    json_body = json.dumps(
        {
            "items": [
                {
                    "name": "JSON Imported",
                    "email": email_b,
                    "current_role": "QA Analyst",
                    "department": "Quality",
                    "years_experience": 2,
                    "qualifications": "B.Sc",
                    "raw_skills": "test automation:3; playwright:2; api testing:3",
                    "target_role": "ROLE-QA",
                }
            ]
        }
    )
    json_import = client.post(
        "/api/datasets/import",
        headers=hr_headers,
        data={"dataset_type": "employees"},
        files={"file": ("employees.json", json_body.encode("utf-8"), "application/json")},
    )
    assert json_import.status_code == 200, json_import.text
    assert json_import.json()["created"] == 1

    # Missing header column -> 422 with details.
    missing_column = client.post(
        "/api/datasets/import",
        headers=hr_headers,
        data={"dataset_type": "employees"},
        files={"file": ("bad_headers.csv", f"name,email\nA,{email_b}\n".encode("utf-8"), "text/csv")},
    )
    assert missing_column.status_code == 422
    detail = missing_column.json()["detail"]
    assert "raw_skills" in detail["missing_columns"]

    # All rows invalid -> 422 with row errors.
    all_invalid = client.post(
        "/api/datasets/import",
        headers=hr_headers,
        data={"dataset_type": "employees"},
        files={
            "file": (
                "all_invalid.csv",
                b"name,email,current_role,years_experience,qualifications,raw_skills\n,missing-at,Analyst,2,B.Sc,sql:3\n",
                "text/csv",
            )
        },
    )
    assert all_invalid.status_code == 422
    assert "errors" in all_invalid.json()["detail"]
    assert len(all_invalid.json()["detail"]["errors"]) >= 2

    # Unsupported type and extension -> 422.
    assert (
        client.post(
            "/api/datasets/import",
            headers=hr_headers,
            data={"dataset_type": "unknown"},
            files={"file": ("x.csv", b"a\n1\n", "text/csv")},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/datasets/import",
            headers=hr_headers,
            data={"dataset_type": "courses"},
            files={"file": ("x.txt", b"hello", "text/plain")},
        ).status_code
        == 422
    )


def test_import_roles_and_courses_csv_and_json(client: TestClient, hr_headers: dict) -> None:
    role_code = unique("ROLE-IMP")
    role_csv = (
        "role_id,title,department,seniority_level,required_skills,preferred_skills,summary\n"
        f'{role_code},Imported Role,Security,Senior,"Application Security:5:4; SAST:4:3",OWASP; Docker,Imported role summary\n'
        f'{unique("ROLE-BAD")},Bad Role,Security,Wizard,"Python:9:4",,Bad row\n'
    )
    role_result = client.post(
        "/api/datasets/import",
        headers=hr_headers,
        data={"dataset_type": "job_roles"},
        files={"file": ("roles.csv", role_csv.encode("utf-8"), "text/csv")},
    )
    assert role_result.status_code == 200, role_result.text
    payload = role_result.json()
    assert payload["created"] == 1
    assert payload["skipped"] == 1
    assert payload["errors"][0]["row"] == 3
    roles = client.get("/api/roles", headers=hr_headers).json()
    imported_role = next(item for item in roles if item["code"] == role_code.upper())
    assert {item["name"] for item in imported_role["required_skills"]} == {"Application Security", "SAST"}
    assert {item["name"] for item in imported_role["preferred_skills"]} == {"Docker", "Application Security"}

    course_code = unique("CRS-IMP")
    course_json = {
        "items": [
            {
                "course_id": course_code,
                "title": "Imported Course",
                "provider": "Import Academy",
                "level": "Intermediate",
                "duration_hours": 7.5,
                "target_skills": ["Python", "k8s"],
                "skill_tags": ["python", "kubernetes"],
                "syllabus_keywords": ["pytest", "helm"],
                "description": "Imported course description",
                "rating": 4.2,
            }
        ]
    }
    course_result = client.post(
        "/api/datasets/import",
        headers=hr_headers,
        data={"dataset_type": "courses"},
        files={"file": ("courses.json", json.dumps(course_json).encode("utf-8"), "application/json")},
    )
    assert course_result.status_code == 200, course_result.text
    assert course_result.json()["created"] == 1
    courses = client.get("/api/courses", headers=hr_headers).json()
    imported_course = next(item for item in courses if item["code"] == course_code.upper())
    assert imported_course["target_skills"] == ["Python", "Kubernetes"]
    assert imported_course["duration_hours"] == 7.5

    bad_course = (
        "title,provider,level,duration_hours,target_skills\n"
        "Bad Course,Provider,Expert,5,Python\n"
        "Bad Skills,Provider,Beginner,5,Quantum Basket Weaving\n"
    )
    bad_result = client.post(
        "/api/datasets/import",
        headers=hr_headers,
        data={"dataset_type": "courses"},
        files={"file": ("bad_courses.csv", bad_course.encode("utf-8"), "text/csv")},
    )
    assert bad_result.status_code == 422
    errors = bad_result.json()["detail"]["errors"]
    assert len(errors) == 2
    assert {error["field"] for error in errors} == {"level", "target_skills"}
