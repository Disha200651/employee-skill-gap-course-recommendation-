from __future__ import annotations

import io
import sys

import pytest
from docx import Document
from pypdf import PdfWriter

from app.ml.normalizer import SkillNormalizer
from app.ml.resume_parser import (
    ResumeParseError,
    extract_text_from_file,
    parse_resume_text,
)

SAMPLE_RESUME = """
JANE DOE
Backend Engineer | jane@example.com

SUMMARY
Backend developer with 5+ years of experience building services with Python and FastAPI.
Expert in PostgreSQL and Docker. Advanced Kubernetes and CI/CD. Worked with REST APIs, SQL,
Playwright, Machine Learning, NLP and Git.

EXPERIENCE
Backend Engineer, Acme Corp   Jan 2020 - Present
- Built REST APIs with Python and FastAPI for payments.
- Deployed containers with Docker and Kubernetes.

EDUCATION
B.Tech in Computer Science, Example University, 2019
"""


@pytest.fixture(scope="module")
def normalizer() -> SkillNormalizer:
    return SkillNormalizer()


def test_resume_text_extracts_canonical_skills_experience_and_education(normalizer: SkillNormalizer) -> None:
    result = parse_resume_text(SAMPLE_RESUME, normalizer, source_name="jane.txt")
    ids = {item["skill_id"] for item in result["skills"]}
    expected = {
        "python", "fastapi", "postgresql", "docker", "kubernetes", "ci-cd",
        "rest-apis", "sql", "playwright", "machine-learning", "nlp", "git",
    }
    assert expected <= ids
    assert result["years_experience"] == 5.0
    assert any("B.Tech" in item for item in result["qualifications"])
    assert result["source_name"] == "jane.txt"
    for skill in result["skills"]:
        assert 1.0 <= skill["proficiency"] <= 5.0
        assert skill["match_method"] == "resume_alias"
        assert skill["proficiency_level"] in {"Beginner", "Intermediate", "Advanced"}


def test_resume_without_explicit_years_estimates_from_experience_dates(normalizer: SkillNormalizer) -> None:
    text = """
    Alex Carter
    EXPERIENCE
    Software Engineer 2018 - 2021
    Senior Developer 2021 - Present
    SKILLS
    Python, SQL, Docker
    """
    result = parse_resume_text(text, normalizer)
    assert result["years_experience"] is not None
    assert 6.0 <= result["years_experience"] <= 9.0
    assert {"python", "sql", "docker"} <= {item["skill_id"] for item in result["skills"]}


def test_compact_skills_line_accepts_short_aliases(normalizer: SkillNormalizer) -> None:
    text = (
        "Senior Backend Developer. Skills: py, postgres, Docker, k8s, ci/cd, FastAPI. "
        "5 years of experience. B.Tech in Computer Science."
    )
    result = parse_resume_text(text, normalizer)
    ids = {item["skill_id"] for item in result["skills"]}
    assert {"python", "postgresql", "docker", "kubernetes", "ci-cd", "fastapi"} <= ids
    python = next(item for item in result["skills"] if item["skill_id"] == "python")
    assert python["match_method"] == "resume_exact"
    assert result["years_experience"] == 5.0


def test_empty_or_skillless_resume_is_clear(normalizer: SkillNormalizer) -> None:
    with pytest.raises(ResumeParseError):
        parse_resume_text("   ", normalizer)
    result = parse_resume_text("This is a short note about teamwork and communication.", normalizer)
    assert result["skills"] == []
    assert result["years_experience"] is None
    assert result["warnings"]


def test_txt_docx_and_pdf_extraction_paths() -> None:
    assert "Python" in extract_text_from_file("resume.txt", SAMPLE_RESUME.encode("utf-8"))

    document = Document()
    document.add_paragraph("Jane Doe")
    document.add_paragraph("Skills: Python, Docker, FastAPI")
    buffer = io.BytesIO()
    document.save(buffer)
    docx_text = extract_text_from_file("resume.docx", buffer.getvalue())
    assert "Python" in docx_text and "Docker" in docx_text

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    pdf_buffer = io.BytesIO()
    writer.write(pdf_buffer)
    with pytest.raises(ResumeParseError, match="No selectable text"):
        extract_text_from_file("blank.pdf", pdf_buffer.getvalue())

    with pytest.raises(ResumeParseError, match="Unsupported file type"):
        extract_text_from_file("resume.exe", b"MZ")
    with pytest.raises(ResumeParseError, match="valid PDF"):
        extract_text_from_file("broken.pdf", b"not a pdf")


def test_missing_pdf_library_returns_actionable_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "pypdf", None)
    with pytest.raises(ResumeParseError) as excinfo:
        extract_text_from_file("resume.pdf", b"%PDF-1.4\nfake")
    message = str(excinfo.value)
    assert "pypdf" in message
    assert "paste" in message.lower()
