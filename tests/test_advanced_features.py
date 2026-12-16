from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.ml.clustering import cluster_employees
from app.ml.evaluator import evaluate_bundled_data
from app.ml.gap_engine import GapEngine
from app.ml.normalizer import SkillNormalizer
from app.ml.proficiency import apply_verification, quiz_score_to_level
from app.ml.recommender import COLD_START_MODE, HYBRID_MODE, CourseRecommender

MANAGER_EMAIL = "engineering.manager@example.com"
MANAGER_PASSWORD = "Manager@123"


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8]}"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register_employee(client: TestClient, name: str = "Advanced User") -> dict:
    email = f"{unique('advanced')}@example.com"
    response = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "StrongPass@123", "role": "employee"},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    payload["_email"] = email
    return payload


def test_taxonomy_domains_prerequisites_and_verification_math() -> None:
    normalizer = SkillNormalizer()
    assert normalizer.get_skill("fastapi")["domain"] == "Backend"
    assert "python" in normalizer.prerequisites("fastapi")
    assert "docker" in normalizer.prerequisites("kubernetes")
    assert normalizer.get_skill("kubernetes")["domain"] == "Cloud & DevOps"
    assert {skill["domain"] for skill in normalizer.skills.values()} >= {
        "Backend",
        "Frontend",
        "Cloud & DevOps",
        "Data & ML",
        "Databases",
        "Testing & QA",
        "Security",
    }

    # Unverified skill keeps the calibrated self score.
    unchanged, badges = apply_verification(4.0, None)
    assert unchanged == 4.0
    assert badges == ["Self + Check-in"]

    # Manager rating shifts 30% toward the manager value.
    manager_only, badges = apply_verification(4.0, {"manager_rating": 5.0})
    assert manager_only == pytest.approx(4.3, abs=0.01)
    assert "Manager Verified" in badges

    # Quiz score maps 0-100 onto a 1-5 scale and blends at 25%.
    assert quiz_score_to_level(0) == 1.0
    assert quiz_score_to_level(100) == 5.0
    assert quiz_score_to_level(60) == pytest.approx(3.4, abs=0.01)
    blended, badges = apply_verification(
        4.0, {"manager_rating": 5.0, "assessment_score": 100.0}
    )
    assert blended == pytest.approx(0.75 * 4.3 + 0.25 * 5.0, abs=0.01)
    assert {"Manager Verified", "Quiz Verified"} <= set(badges)

    # A missing skill can gain proficiency from verified sources.
    missing, badges = apply_verification(0.0, {"assessment_score": 100.0})
    assert missing == 5.0
    assert "Quiz Verified" in badges


def test_weighted_gap_math_and_domain_conflict_penalty() -> None:
    normalizer = SkillNormalizer()
    engine = GapEngine(normalizer)
    role = {
        "id": 99,
        "code": "ROLE-PY-TEST",
        "title": "Python Backend Engineer",
        "department": "Engineering",
        "seniority_level": "Mid-Level",
        "summary": "Build Python APIs.",
        "required_skills": [
            {"skill_id": "python", "name": "Python", "category": "Programming", "weight": 5, "target_proficiency": 4},
            {"skill_id": "fastapi", "name": "FastAPI", "category": "Backend & APIs", "weight": 4, "target_proficiency": 4},
            {"skill_id": "rest-apis", "name": "REST APIs", "category": "Backend & APIs", "weight": 4, "target_proficiency": 4},
        ],
        "preferred_skills": [],
    }
    employee = {
        "id": 900,
        "code": "EMP-UNIT",
        "name": "Unit User",
        "raw_skills": "Python:4; FastAPI:4",
        "years_experience": 3,
    }
    gap = engine.compute(employee, role)
    # Earned = 5*1.0 + 4*1.0 + 0 = 9 of 13.
    assert gap["readiness_pct"] == pytest.approx(9 / 13 * 100, abs=0.05)
    assert gap["skill_gap_score"] == pytest.approx(gap["gap_score"], abs=0.01)
    assert [item["skill_id"] for item in gap["gap_skills"]] == ["rest-apis"]
    rest_gap = gap["gap_skills"][0]
    assert rest_gap["priority_score"] == 16.0
    assert rest_gap["demand_tier"] in {"core", "rising"}
    assert rest_gap["domain"] == "Backend"

    courses = [
        {
            "id": 1,
            "code": "CRS-PY-API",
            "title": "REST APIs with Python and FastAPI",
            "provider": "Lab",
            "level": "Intermediate",
            "duration_hours": 10,
            "target_skills": ["REST APIs", "Python", "FastAPI"],
            "skill_tags": ["rest api", "python", "fastapi"],
            "syllabus_keywords": ["http", "routing", "openapi"],
            "description": "Design REST APIs with Python and FastAPI.",
            "rating": 4.5,
            "url": None,
        },
        {
            "id": 2,
            "code": "CRS-NODE-API",
            "title": "REST APIs with Node.js and Express",
            "provider": "Lab",
            "level": "Intermediate",
            "duration_hours": 10,
            "target_skills": ["REST APIs", "Node.js"],
            "skill_tags": ["rest api", "nodejs", "express"],
            "syllabus_keywords": ["http", "routing", "middleware"],
            "description": "Design REST APIs with Node.js and Express.",
            "rating": 4.5,
            "url": None,
        },
    ]
    recommendations = CourseRecommender(normalizer).recommend(
        employee, role, gap_result=gap, courses=courses, interactions=None
    )
    by_code = {item["code"]: item for item in recommendations}
    assert by_code["CRS-NODE-API"]["domain_conflict_penalty"] == pytest.approx(0.72)
    assert by_code["CRS-PY-API"]["domain_conflict_penalty"] == pytest.approx(1.0)
    assert by_code["CRS-PY-API"]["match_score"] > by_code["CRS-NODE-API"]["match_score"]
    assert recommendations[0]["code"] == "CRS-PY-API"


def test_kmeans_clustering_has_silhouette_elbow_and_readable_labels() -> None:
    normalizer = SkillNormalizer()
    engine = GapEngine(normalizer)
    roles = [
        {
            "id": 1,
            "code": "ROLE-BE",
            "title": "Backend Engineer",
            "required_skills": [
                {"skill_id": "python", "name": "Python", "category": "Programming", "weight": 5, "target_proficiency": 4},
                {"skill_id": "docker", "name": "Docker", "category": "Cloud & DevOps", "weight": 3, "target_proficiency": 3},
            ],
            "preferred_skills": [],
        }
    ]
    employees = [
        {"id": 1, "code": "E1", "name": "Backend One", "years_experience": 5, "raw_skills": "python:5; fastapi:4; rest api:4; docker:4", "target_role_id": 1},
        {"id": 2, "code": "E2", "name": "Backend Two", "years_experience": 4, "raw_skills": "python:4; django:4; docker:3; sql:4", "target_role_id": 1},
        {"id": 3, "code": "E3", "name": "Backend Three", "years_experience": 6, "raw_skills": "python:5; rest api:4; postgresql:4; docker:2", "target_role_id": 1},
        {"id": 4, "code": "E4", "name": "Frontend One", "years_experience": 2, "raw_skills": "react:5; typescript:4; html css:4; tailwind:4", "target_role_id": None},
        {"id": 5, "code": "E5", "name": "Frontend Two", "years_experience": 3, "raw_skills": "react:4; javascript:4; next js:3; css:4", "target_role_id": None},
        {"id": 6, "code": "E6", "name": "Data One", "years_experience": 3, "raw_skills": "python:4; pandas:4; sql:4; statistics:4", "target_role_id": None},
    ]
    result = cluster_employees(employees, roles, normalizer, engine)
    assert result["n_employees"] == 6
    assert 2 <= result["k"] <= 6
    assert 0.0 <= result["silhouette_score"] <= 1.0
    assert len(result["elbow"]) >= 2
    assert all("k" in row and "inertia" in row and "silhouette" in row for row in result["elbow"])
    assert len(result["assignments"]) == 6
    labels = {row["cluster_label"] for row in result["assignments"]}
    assert all(label.strip() for label in labels)
    assert any(
        ("Heavy" in label) or ("Specialist" in label) or ("Generalist" in label)
        for label in labels
    )
    assert "K-Means" in result["explanation"]


def test_hybrid_recommendation_evaluation_and_cold_start_fallback() -> None:
    benchmark = evaluate_bundled_data()
    comparison = benchmark["comparison"]
    hybrid = comparison["hybrid"]
    content_only = comparison["content_only"]
    popular = comparison["most_popular"]
    for metrics in (hybrid, content_only, popular):
        for key in ("precision_at_3", "precision_at_5", "recall_at_5", "ndcg_at_5", "mrr"):
            assert 0.0 <= metrics[key] <= 1.0
    assert hybrid["precision_at_3"] > popular["precision_at_3"]
    assert hybrid["precision_at_5"] > popular["precision_at_5"]
    assert hybrid["recall_at_5"] > popular["recall_at_5"]
    assert hybrid["ndcg_at_5"] > popular["ndcg_at_5"]
    assert hybrid["ndcg_at_5"] >= content_only["ndcg_at_5"]
    assert benchmark["ndcg_at_5"] == pytest.approx(hybrid["ndcg_at_5"])

    normalizer = SkillNormalizer()
    role = {
        "id": 1,
        "code": "ROLE-COLD",
        "title": "DevOps Engineer",
        "required_skills": [
            {"skill_id": "docker", "name": "Docker", "category": "Cloud & DevOps", "weight": 5, "target_proficiency": 4},
            {"skill_id": "sql", "name": "SQL", "category": "Programming", "weight": 3, "target_proficiency": 3},
        ],
        "preferred_skills": [],
    }
    courses = [
        {
            "id": 1, "code": "CRS-DOCKER", "title": "Docker Containers in Practice", "provider": "Lab",
            "level": "Intermediate", "duration_hours": 8, "target_skills": ["Docker"],
            "skill_tags": ["docker"], "syllabus_keywords": ["images"], "description": "Docker containers",
            "rating": 4.5, "url": None,
        },
        {
            "id": 2, "code": "CRS-SQL", "title": "SQL for Analysts", "provider": "Lab",
            "level": "Beginner", "duration_hours": 8, "target_skills": ["SQL"],
            "skill_tags": ["sql"], "syllabus_keywords": ["select"], "description": "SQL queries",
            "rating": 4.5, "url": None,
        },
    ]
    employee = {"id": 1, "code": "EMP-A", "raw_skills": "SQL:1", "years_experience": 3}
    cold = CourseRecommender(normalizer).recommend(employee, role, courses=courses, interactions=None)
    assert cold
    assert all(item["recommendation_mode"] == COLD_START_MODE for item in cold)

    interactions = [
        {"employee_code": "EMP-A", "course_code": "CRS-SQL", "status": "completed", "rating": 5},
        {"employee_code": "EMP-A", "course_code": "CRS-DOCKER", "status": "completed", "rating": 5},
        {"employee_code": "EMP-B", "course_code": "CRS-SQL", "status": "completed", "rating": 5},
        {"employee_code": "EMP-B", "course_code": "CRS-DOCKER", "status": "completed", "rating": 5},
        {"employee_code": "EMP-C", "course_code": "CRS-DOCKER", "status": "completed", "rating": 4.5},
    ]
    hybrid_recs = CourseRecommender(normalizer).recommend(
        employee, role, courses=courses, interactions=interactions
    )
    docker_rec = next(item for item in hybrid_recs if item["code"] == "CRS-DOCKER")
    assert docker_rec["recommendation_mode"] == HYBRID_MODE
    assert docker_rec["collaborative_score"] > 0
    assert docker_rec["explanation"].startswith("Suggested because")
    assert "Peer" in docker_rec["match_reason"] or "peers" in docker_rec["explanation"]


def test_rbac_manager_hr_governance_and_audit_trail(
    client: TestClient, employee_headers: dict, hr_headers: dict
) -> None:
    manager_login = client.post("/api/auth/login", json={"email": MANAGER_EMAIL, "password": MANAGER_PASSWORD})
    assert manager_login.status_code == 200, manager_login.text
    manager_session = manager_login.json()
    assert manager_session["user"]["role"] == "manager"
    manager_headers = bearer(manager_session["access_token"])

    # Employees are blocked from manager/HR/governance endpoints.
    assert client.get("/api/manager/team-analytics", headers=employee_headers).status_code == 403
    assert client.get("/api/hr/build-vs-hire", headers=employee_headers).status_code == 403
    assert client.get("/api/admin/audit-logs", headers=employee_headers).status_code == 403
    assert client.get("/api/evaluation/metrics", headers=employee_headers).status_code == 403
    # Managers are blocked from HR-only governance/benchmark endpoints.
    assert client.get("/api/hr/build-vs-hire", headers=manager_headers).status_code == 403
    assert client.get("/api/admin/audit-logs", headers=manager_headers).status_code == 403

    team = client.get("/api/manager/team-analytics", headers=manager_headers)
    assert team.status_code == 200, team.text
    team_payload = team.json()
    assert team_payload["department"] == "Engineering"
    assert team_payload["team_size"] >= 1
    assert team_payload["critical_skills"]
    assert isinstance(team_payload["spofs"], list)
    assert team_payload["members"][0]["skills"]

    # New employee in Engineering for manager endorsement.
    session = register_employee(client, "Endorse Target")
    employee_id = session["user"]["employee_id"]
    headers = bearer(session["access_token"])
    updated = client.put(
        f"/api/employees/{employee_id}",
        headers=headers,
        json={"department": "Engineering", "raw_skills": "py:3; docker:2", "years_experience": 2},
    )
    assert updated.status_code == 200, updated.text
    endorsement = client.put(
        f"/api/manager/employees/{employee_id}/skills/docker",
        headers=manager_headers,
        json={"manager_rating": 5, "note": "Hands-on container work"},
    )
    assert endorsement.status_code == 200, endorsement.text
    endorsed = endorsement.json()
    assert endorsed["manager_rating"] == 5.0
    assert "Manager Verified" in endorsed["verification_badges"]
    assert endorsed["verified_effective_proficiency"] > 2.0

    # Cross-department manager endorsement is blocked.
    data_employee = client.get("/api/employees", headers=hr_headers).json()
    other_department = next(item for item in data_employee if item["department"] == "Data")
    blocked = client.put(
        f"/api/manager/employees/{other_department['id']}/skills/python",
        headers=manager_headers,
        json={"manager_rating": 5},
    )
    assert blocked.status_code == 403

    roles = client.get("/api/roles", headers=hr_headers).json()
    backend_role = next(role for role in roles if role["code"] == "ROLE-BE")
    build = client.get(
        f"/api/hr/build-vs-hire?role_id={backend_role['id']}", headers=hr_headers
    )
    assert build.status_code == 200, build.text
    build_payload = build.json()
    assert build_payload["role"]["code"] == "ROLE-BE"
    assert len(build_payload["candidates"]) >= 12
    assert build_payload["recommendation"] in {"Build Internally", "Hire Externally"}
    assert build_payload["reason"]
    readiness_values = [row["readiness_pct"] for row in build_payload["candidates"]]
    assert readiness_values == sorted(readiness_values, reverse=True)

    logs = client.get("/api/admin/audit-logs?limit=200", headers=hr_headers)
    assert logs.status_code == 200, logs.text
    actions = {entry["action"] for entry in logs.json()}
    assert "manager.team_analytics_view" in actions
    assert "manager.skill_endorsed" in actions
    assert "hr.build_vs_hire_view" in actions
    # The audit-log view itself is recorded too.
    logs_again = client.get("/api/admin/audit-logs?limit=200", headers=hr_headers).json()
    assert "admin.audit_log_view" in {entry["action"] for entry in logs_again}


def test_quiz_feedback_simulator_clusters_and_verification_update_gap(
    client: TestClient, hr_headers: dict
) -> None:
    session = register_employee(client, "Quiz Explorer")
    headers = bearer(session["access_token"])
    employee_id = session["user"]["employee_id"]
    roles = client.get("/api/roles", headers=hr_headers).json()
    backend_role = next(role for role in roles if role["code"] == "ROLE-BE")
    update = client.put(
        f"/api/employees/{employee_id}",
        headers=headers,
        json={
            "department": "Engineering",
            "current_role": "Backend Developer",
            "years_experience": 3,
            "qualifications": "B.Tech Computer Science",
            "raw_skills": "python:3; sql:2",
            "target_role_id": backend_role["id"],
        },
    )
    assert update.status_code == 200, update.text

    baseline = client.post(
        "/api/gap-analysis/compute",
        headers=headers,
        json={"employee_id": employee_id, "target_role_id": backend_role["id"], "persist": False, "top_k": 5},
    )
    assert baseline.status_code == 200, baseline.text
    baseline_payload = baseline.json()
    assert baseline_payload["recommendations"]
    assert all("recommendation_mode" in rec for rec in baseline_payload["recommendations"])
    assert baseline_payload["paced_course_plan"]
    assert "prerequisite_skill_ids" in baseline_payload["learning_path"][0]
    assert "milestone" in baseline_payload["learning_path"][0]
    # A new user with no feedback history gets the cold-start fallback label.
    assert all(rec["recommendation_mode"] == COLD_START_MODE for rec in baseline_payload["recommendations"])
    baseline_readiness = baseline_payload["readiness_pct"]

    # Quick skill quiz for Python: answers come from the generated quiz.
    quiz = client.get("/api/skills/python/quiz", headers=headers)
    assert quiz.status_code == 200, quiz.text
    quiz_payload = quiz.json()
    assert quiz_payload["skill_name"] == "Python"
    assert len(quiz_payload["questions"]) >= 3
    answers = [int(question["answer_index"]) for question in quiz_payload["questions"]]
    submitted = client.post(
        "/api/skills/python/quiz/submit",
        headers=headers,
        json={"employee_id": employee_id, "skill_id": "python", "answers": answers},
    )
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["score"] == 100
    assert result["passed"] is True
    assert result["verification"]["assessment_score"] == 100.0
    assert "Quiz Verified" in result["verification"]["verification_badges"]

    verified = client.get(f"/api/skills/verifications?employee_id={employee_id}", headers=headers)
    assert verified.status_code == 200
    assert any(row["skill_id"] == "python" for row in verified.json())
    after_quiz = client.post(
        "/api/gap-analysis/compute",
        headers=headers,
        json={"employee_id": employee_id, "target_role_id": backend_role["id"], "persist": False, "top_k": 5},
    )
    assert after_quiz.status_code == 200
    assert after_quiz.json()["readiness_pct"] > baseline_readiness

    # Course feedback with post-course skill boost, plus a second interaction so
    # collaborative filtering has enough history for hybrid recommendations.
    courses = client.get("/api/courses", headers=hr_headers).json()
    docker_course = next(course for course in courses if course["code"] == "CRS-DEV-101")
    fastapi_course = next(course for course in courses if course["code"] == "CRS-PY-201")
    feedback = client.post(
        f"/api/courses/{docker_course['id']}/feedback",
        headers=headers,
        json={
            "employee_id": employee_id,
            "status": "completed",
            "rating": 5,
            "skill_boost": {"Docker": 4},
        },
    )
    assert feedback.status_code == 200, feedback.text
    interaction = feedback.json()
    assert interaction["status"] == "completed"
    assert interaction["rating"] == 5.0
    assert interaction["skill_boost"]["docker"] == 4.0
    second_feedback = client.post(
        f"/api/courses/{fastapi_course['id']}/feedback",
        headers=headers,
        json={"employee_id": employee_id, "status": "completed", "rating": 5},
    )
    assert second_feedback.status_code == 200, second_feedback.text
    listed = client.get(f"/api/courses/interactions?employee_id={employee_id}", headers=headers)
    assert listed.status_code == 200
    assert any(row["course_id"] == docker_course["id"] for row in listed.json())
    profile_after = client.get(f"/api/employees/{employee_id}", headers=headers).json()
    assert any(
        skill["skill_id"] == "docker" and skill["proficiency"] >= 4.0
        for skill in profile_after["normalized_skills"]
    )
    reranked = client.post(
        "/api/gap-analysis/compute",
        headers=headers,
        json={"employee_id": employee_id, "target_role_id": backend_role["id"], "persist": False, "top_k": 5},
    )
    assert reranked.status_code == 200, reranked.text
    reranked_payload = reranked.json()
    assert len(reranked_payload["interactions"]) == 2
    assert any(rec["recommendation_mode"] == HYBRID_MODE for rec in reranked_payload["recommendations"])

    # Clusters endpoint returns diagnostics and the employee's archetype.
    clusters = client.get("/api/ml/clusters", headers=headers)
    assert clusters.status_code == 200, clusters.text
    cluster_payload = clusters.json()
    assert cluster_payload["n_employees"] >= 12
    assert 2 <= cluster_payload["k"] <= 6
    assert 0.0 <= cluster_payload["silhouette_score"] <= 1.0
    assert cluster_payload["elbow"]
    assignment = next(
        row for row in cluster_payload["assignments"] if row["employee_id"] == employee_id
    )
    assert assignment["cluster_label"]
    assert assignment["features"]

    # Career simulator compares all roles and projects readiness after a course.
    harness = client.post(
        "/api/simulator/career-path",
        headers=headers,
        json={"employee_id": employee_id, "course_ids": [docker_course["id"]], "weekly_study_hours": 4},
    )
    assert harness.status_code == 200, harness.text
    sim = harness.json()
    assert len(sim["roles"]) >= 8
    assert sim["current_cluster"]
    assert sim["projected_cluster"]
    assert sim["simulated_courses"][0]["code"] == "CRS-DEV-101"
    backend_row = next(row for row in sim["roles"] if row["role_code"] == "ROLE-BE")
    assert backend_row["projected_readiness_pct"] >= backend_row["readiness_pct"]
    assert backend_row["target_cluster"]
    assert sim["best_fit_role"] is not None
    assert any(
        row["projected_readiness_pct"] > row["readiness_pct"] for row in sim["roles"]
    )


def test_hr_workforce_analytics(client: TestClient, hr_headers: dict, employee_headers: dict) -> None:
    # Only HR can read workforce analytics.
    assert client.get("/api/hr/workforce-analytics", headers=employee_headers).status_code == 403

    response = client.get("/api/hr/workforce-analytics", headers=hr_headers)
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["total_employees"] >= 12
    catalog_roles = client.get("/api/roles", headers=hr_headers).json()
    assert data["total_roles"] == len(catalog_roles)
    assert data["total_departments"] == len(data["by_department"])
    assert sum(row["employees"] for row in data["by_department"]) == data["total_employees"]
    assert all(
        row["avg_readiness"] is None or 0 <= row["avg_readiness"] <= 100
        for row in data["by_department"]
    )
    assert sum(row["count"] for row in data["experience_bands"]) == data["total_employees"]
    assert sum(row["count"] for row in data["readiness_bands"]) == data["readiness_evaluated"]
    assert sum(row["count"] for row in data["by_current_role"]) == data["total_employees"]
    assert 0 <= data["avg_readiness"] <= 100
    assert data["total_skill_holdings"] > 0
    assert len(data["top_skills"]) > 0
    counts = [row["employee_count"] for row in data["top_skills"]]
    assert counts == sorted(counts, reverse=True)
    assert data["top_domains"]

    # The analytics view is recorded in the audit log.
    logs = client.get("/api/admin/audit-logs?limit=200", headers=hr_headers)
    assert "hr.workforce_analytics_view" in {entry["action"] for entry in logs.json()}


def test_hr_can_add_custom_skill_and_use_it_in_a_role(
    client: TestClient, hr_headers: dict, employee_headers: dict
) -> None:
    payload = {
        "name": "Editorial Calendar Planning",
        "category": "Content & Marketing",
        "domain": "Marketing",
        "aliases": ["Content Calendar"],
    }
    # Only HR can extend the taxonomy.
    assert client.post("/api/skills", headers=employee_headers, json=payload).status_code == 403

    created = client.post("/api/skills", headers=hr_headers, json=payload)
    assert created.status_code == 201, created.text
    skill = created.json()
    assert skill["id"] == "editorial-calendar-planning"
    assert skill["domain"] == "Marketing"
    assert skill["is_custom"] is True

    # Duplicate names and alias collisions are rejected.
    assert client.post("/api/skills", headers=hr_headers, json=payload).status_code == 409
    alias_conflict = {
        "name": "Editorial Planning Basics",
        "category": "Content & Marketing",
        "aliases": ["Python"],
    }
    assert client.post("/api/skills", headers=hr_headers, json=alias_conflict).status_code == 409

    # The new skill appears in the taxonomy and normalizes from raw text.
    taxonomy = client.get("/api/skills/taxonomy", headers=hr_headers).json()
    assert any(item["id"] == skill["id"] and item["is_custom"] for item in taxonomy["skills"])
    assert "Content & Marketing" in taxonomy["categories"]
    assert "Marketing" in taxonomy["domains"]
    normalized = client.post(
        "/api/skills/normalize", headers=hr_headers, json={"raw_skills": "Content Calendar:4"}
    ).json()
    assert normalized["skills"][0]["skill_id"] == skill["id"]
    assert normalized["skills"][0]["proficiency"] == 4.0

    # HR can create a role that uses the custom skill.
    role_payload = {
        "title": "Editorial Operations Lead",
        "department": "Marketing",
        "seniority_level": "Mid-Level",
        "summary": "Owns the editorial calendar.",
        "required_skills": [
            {"skill": "Editorial Calendar Planning", "weight": 5, "target_proficiency": 4}
        ],
        "preferred_skills": [],
    }
    role = client.post("/api/roles", headers=hr_headers, json=role_payload)
    assert role.status_code == 201, role.text
    role_data = role.json()
    assert role_data["required_skills"][0]["skill_id"] == skill["id"]
    assert role_data["required_skills"][0]["category"] == "Content & Marketing"

    logs = client.get("/api/admin/audit-logs?limit=200", headers=hr_headers).json()
    assert "skill.create" in {entry["action"] for entry in logs}


def test_role_creation_auto_adds_unknown_skills(
    client: TestClient, hr_headers: dict, employee_headers: dict
) -> None:
    role_payload = {
        "title": "Content Strategist",
        "department": "Content Marketing",
        "seniority_level": "Mid-Level",
        "summary": "Plans brand content.",
        "required_skills": [
            {"skill": "Brand Voice Guidelines", "weight": 5, "target_proficiency": 4},
            {"skill": "Campaign Attribution", "weight": 4, "target_proficiency": 3},
            {"skill": "Python", "weight": 2, "target_proficiency": 3},
        ],
        "preferred_skills": ["Lifecycle Messaging"],
    }
    # Employees still cannot create roles or skills.
    assert client.post("/api/roles", headers=employee_headers, json=role_payload).status_code == 403

    response = client.post("/api/roles", headers=hr_headers, json=role_payload)
    assert response.status_code == 201, response.text
    role = response.json()
    required_ids = {item["skill_id"]: item for item in role["required_skills"]}
    assert required_ids["brand-voice-guidelines"]["category"] == "General"
    assert required_ids["campaign-attribution"]["weight"] == 4
    assert "python" in required_ids
    assert role["preferred_skills"][0]["skill_id"] == "lifecycle-messaging"

    # The new skills are now in the taxonomy and can be reused without retyping them.
    taxonomy = client.get("/api/skills/taxonomy", headers=hr_headers).json()
    custom = {item["id"]: item for item in taxonomy["skills"] if item["is_custom"]}
    assert "brand-voice-guidelines" in custom
    assert custom["brand-voice-guidelines"]["domain"] == "Content Marketing"
    assert "lifecycle-messaging" in custom
    assert "General" in taxonomy["categories"]

    # Reusing an auto-created skill in a second role does not duplicate it.
    second = client.post(
        "/api/roles",
        headers=hr_headers,
        json={
            **role_payload,
            "title": "Senior Content Strategist",
            "required_skills": [
                {"skill": "Brand Voice Guidelines", "weight": 5, "target_proficiency": 5}
            ],
            "preferred_skills": [],
        },
    )
    assert second.status_code == 201, second.text
    assert second.json()["required_skills"][0]["skill_id"] == "brand-voice-guidelines"

    # Invalid weights do not create stray skills.
    bad = client.post(
        "/api/roles",
        headers=hr_headers,
        json={
            **role_payload,
            "title": "Bad Role",
            "required_skills": [
                {"skill": "Ghost Skill Name", "weight": 9, "target_proficiency": 4}
            ],
            "preferred_skills": [],
        },
    )
    assert bad.status_code == 422
    taxonomy_after = client.get("/api/skills/taxonomy", headers=hr_headers).json()
    assert not any(item["id"] == "ghost-skill-name" for item in taxonomy_after["skills"])

    logs = client.get("/api/admin/audit-logs?limit=200", headers=hr_headers).json()
    auto_logs = [
        entry
        for entry in logs
        if entry["action"] == "skill.create"
        and entry["details"].get("auto_created")
        and entry["resource_id"] == "brand-voice-guidelines"
    ]
    assert auto_logs
