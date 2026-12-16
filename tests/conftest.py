"""Shared pytest fixtures. The test database is isolated from the app database."""

from __future__ import annotations

import os
from pathlib import Path

TEST_DB = Path(__file__).resolve().parent / "_test_skillgap.db"
if TEST_DB.exists():
    TEST_DB.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["JWT_SECRET"] = "test-only-secret-4f8b2c1d9e7a6f3051b8c2d4"
os.environ["ACCESS_TOKEN_MINUTES"] = "30"

import pytest
from fastapi.testclient import TestClient

from app.database import engine
from app.main import app

HR_EMAIL = "hr.manager@example.com"
HR_PASSWORD = "HRManager@123"
EMPLOYEE_EMAIL = "aarav.sharma@example.com"
EMPLOYEE_PASSWORD = "Employee@123"


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()
    try:
        TEST_DB.unlink()
    except OSError:
        pass


def _login(client: TestClient, email: str, password: str) -> dict:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture(scope="session")
def hr_session(client: TestClient) -> dict:
    return _login(client, HR_EMAIL, HR_PASSWORD)


@pytest.fixture(scope="session")
def employee_session(client: TestClient) -> dict:
    return _login(client, EMPLOYEE_EMAIL, EMPLOYEE_PASSWORD)


@pytest.fixture(scope="session")
def hr_headers(hr_session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {hr_session['access_token']}"}


@pytest.fixture(scope="session")
def employee_headers(employee_session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {employee_session['access_token']}"}
