from __future__ import annotations

import pytest

from app.ml.normalizer import (
    FUZZY_THRESHOLD,
    SkillNormalizer,
    clean_text,
    parse_proficiency,
    proficiency_label,
)


@pytest.fixture(scope="module")
def normalizer() -> SkillNormalizer:
    return SkillNormalizer()


def test_alias_and_abbreviation_mapping(normalizer: SkillNormalizer) -> None:
    parsed = normalizer.normalize_raw_skills(
        "py:4; postgres:Advanced; k8s; ci/cd:2; js:3; ts:4; tf; ml; rest api; reactjs; postgress:3"
    )
    by_id = {item["skill_id"]: item for item in parsed["skills"]}

    assert parsed["unmatched_skills"] == []
    assert by_id["python"]["proficiency"] == 4.0
    assert by_id["postgresql"]["proficiency"] == 4.0
    assert by_id["postgresql"]["proficiency_level"] == "Advanced"
    assert by_id["kubernetes"]["proficiency"] == 3.0  # default when no level is given
    assert by_id["ci-cd"]["proficiency"] == 2.0
    assert by_id["javascript"]["name"] == "JavaScript"
    assert by_id["typescript"]["name"] == "TypeScript"
    assert by_id["tensorflow"]["name"] == "TensorFlow"
    assert by_id["machine-learning"]["name"] == "Machine Learning"
    assert by_id["rest-apis"]["name"] == "REST APIs"
    assert by_id["react"]["name"] == "React"
    assert by_id["kubernetes"]["match_method"] == "exact"


def test_delimiters_parentheses_and_case(normalizer: SkillNormalizer) -> None:
    parsed = normalizer.normalize_raw_skills("Node.js (Advanced), HTML/CSS:Expert; PYTHON:beginner | pandas")
    by_id = {item["skill_id"]: item for item in parsed["skills"]}

    assert set(by_id) == {"nodejs", "html-css", "python", "pandas"}
    assert by_id["nodejs"]["proficiency"] == 4.0
    assert by_id["html-css"]["proficiency"] == 5.0
    assert by_id["python"]["proficiency"] == 1.0
    assert by_id["pandas"]["proficiency"] == 3.0


def test_fuzzy_matching_corrects_typos_above_strict_threshold(normalizer: SkillNormalizer) -> None:
    skill_id, method, score = normalizer.normalize_name("Kubernetees")
    assert skill_id == "kubernetes"
    assert method == "fuzzy"
    assert score >= FUZZY_THRESHOLD

    parsed = normalizer.normalize_raw_skills("kubernetees:4; terrafrom:3")
    by_id = {item["skill_id"]: item for item in parsed["skills"]}
    assert by_id["kubernetes"]["match_method"] == "fuzzy"
    assert by_id["terraform"]["proficiency"] == 3.0


def test_unrelated_or_distant_terms_do_not_merge(normalizer: SkillNormalizer) -> None:
    for raw in ["pyhton", "React Native", "PowerPoint", "Quantum Basket Weaving", "Rust", "Photoshop"]:
        skill_id, method, _score = normalizer.normalize_name(raw)
        assert skill_id is None, f"{raw!r} should not map to {skill_id!r}"
        assert method == "unmatched"


def test_similar_but_distinct_skills_stay_separate(normalizer: SkillNormalizer) -> None:
    assert normalizer.normalize_name("Java")[0] == "java"
    assert normalizer.normalize_name("JavaScript")[0] == "javascript"
    assert normalizer.normalize_name("SQL")[0] == "sql"
    assert normalizer.normalize_name("MySQL")[0] == "mysql"
    assert normalizer.normalize_name("PostgreSQL")[0] == "postgresql"
    assert normalizer.normalize_name("React")[0] == "react"


def test_duplicate_skills_keep_highest_proficiency(normalizer: SkillNormalizer) -> None:
    parsed = normalizer.normalize_raw_skills("py:2; python:4; Python (Advanced)")
    assert len(parsed["skills"]) == 1
    assert parsed["skills"][0]["proficiency"] == 4.0
    assert parsed["skills"][0]["normalized_proficiency"] == 0.8


def test_unmatched_raw_skills_are_reported(normalizer: SkillNormalizer) -> None:
    parsed = normalizer.normalize_raw_skills("py:3; Quantum Basket Weaving; k8s:4; PowerPoint")
    assert [item["skill_id"] for item in parsed["skills"]] == ["python", "kubernetes"]
    assert parsed["unmatched_skills"] == ["Quantum Basket Weaving", "PowerPoint"]


def test_category_and_proficiency_normalization(normalizer: SkillNormalizer) -> None:
    skill = normalizer.get_skill("python")
    assert skill["category"] == "Programming"
    assert normalizer.get_skill("docker")["category"] == "Cloud & DevOps"

    assert parse_proficiency("Beginner") == 1.0
    assert parse_proficiency("Intermediate") == 3.0
    assert parse_proficiency("Advanced") == 4.0
    assert parse_proficiency("Expert") == 5.0
    assert parse_proficiency("5") == 5.0
    assert parse_proficiency("9") is None
    assert parse_proficiency("guru") is None

    assert proficiency_label(1.0) == "Beginner"
    assert proficiency_label(3.0) == "Intermediate"
    assert proficiency_label(5.0) == "Advanced"

    parsed = normalizer.normalize_raw_skills("Docker:Expert")
    docker = parsed["skills"][0]
    assert 0.0 <= docker["normalized_proficiency"] <= 1.0
    assert docker["normalized_proficiency"] == 1.0
    assert docker["category"] == "Cloud & DevOps"


def test_skill_name_normalization_for_roles_and_courses(normalizer: SkillNormalizer) -> None:
    skills, unmatched = normalizer.normalize_skill_names(["REST APIs", "rest api", "HTML/CSS", "Quantum Basket Weaving"])
    assert [item["skill_id"] for item in skills] == ["rest-apis", "html-css"]
    assert unmatched == ["Quantum Basket Weaving"]


def test_clean_text_is_deterministic() -> None:
    assert clean_text("  CI/CD & Node.js  ") == "ci cd and node js"
    assert clean_text("") == ""
