"""Multi-source skill proficiency verification and quick skill checks.

Effective proficiency combines the self-reported level (already calibrated by
role check-in answers) with an optional manager endorsement and an optional
quiz score mapped from 0-100 onto the 1-5 proficiency scale.
"""

from __future__ import annotations

import random
from typing import Any

import numpy as np

from .normalizer import SkillNormalizer, category_to_domain

QUIZ_LENGTH = 4
QUIZ_PASS_SCORE = 60
QUIZ_MIN_PASS = 60


def quiz_score_to_level(score: float | None) -> float:
    """Map an assessment score (0-100) onto a 1-5 proficiency scale."""
    if score is None:
        return 0.0
    clamped = float(np.clip(float(score), 0.0, 100.0))
    return round(1.0 + 4.0 * clamped / 100.0, 2)


def verification_badges(base: float, verification: dict[str, Any] | None) -> list[str]:
    badges: list[str] = []
    if base > 0:
        badges.append("Self + Check-in")
    if verification:
        if verification.get("manager_rating") is not None:
            badges.append("Manager Verified")
        if verification.get("assessment_score") is not None:
            badges.append("Quiz Verified")
    return badges


def apply_verification(
    base_proficiency: float, verification: dict[str, Any] | None
) -> tuple[float, list[str]]:
    """Blend self/check-in proficiency with manager and quiz signals.

    - No verification record: return the calibrated self score unchanged.
    - Skill missing from the resume: verified sources set the level directly so
      a passed quiz or manager endorsement can close part of the gap.
    - Existing skill: manager endorsement shifts 30% toward the manager rating;
      quiz score shifts 25% toward the quiz-implied level.
    """
    base = round(max(0.0, min(5.0, float(base_proficiency or 0.0))), 2)
    if not verification:
        return base, verification_badges(base, None)

    manager = verification.get("manager_rating")
    assessment = verification.get("assessment_score")
    manager_value = round(max(1.0, min(5.0, float(manager))), 2) if manager is not None else None
    quiz_value = quiz_score_to_level(assessment) if assessment is not None else None

    if base <= 0:
        sources: list[tuple[float, float]] = []
        if manager_value is not None:
            sources.append((manager_value, 0.5))
        if quiz_value is not None:
            sources.append((quiz_value, 0.5))
        if not sources:
            return base, verification_badges(base, verification)
        total_weight = sum(weight for _, weight in sources)
        effective = sum(value * weight for value, weight in sources) / total_weight
    else:
        effective = base
        if manager_value is not None:
            effective = 0.70 * effective + 0.30 * manager_value
        if quiz_value is not None:
            effective = 0.75 * effective + 0.25 * quiz_value

    effective = round(float(np.clip(effective, 0.0, 5.0)), 2)
    return effective, verification_badges(base, verification)


def serialize_verification(
    employee_id: int,
    skill_id: str,
    verification: dict[str, Any] | None,
    normalizer: SkillNormalizer,
    base_proficiency: float | None = None,
) -> dict[str, Any]:
    skill = normalizer.skills.get(skill_id, {})
    base = float(base_proficiency or 0.0)
    if base_proficiency is None and verification and verification.get("self_rating") is not None:
        base = float(verification["self_rating"])
    effective, badges = apply_verification(base, verification)
    record = verification or {}
    return {
        "employee_id": employee_id,
        "skill_id": skill_id,
        "skill_name": skill.get("name", skill_id),
        "category": skill.get("category", ""),
        "domain": skill.get("domain") or category_to_domain(skill.get("category")),
        "self_rating": record.get("self_rating"),
        "manager_rating": record.get("manager_rating"),
        "assessment_score": record.get("assessment_score"),
        "quiz_attempts": int(record.get("quiz_attempts") or 0),
        "note": record.get("note") or "",
        "verified_effective_proficiency": effective if verification else None,
        "verification_badges": badges if verification else [],
        "updated_at": record.get("updated_at"),
    }


def _shuffle_with_answer(options: list[str], answer: str, rng: random.Random) -> tuple[list[str], int]:
    unique: list[str] = []
    for option in options:
        text = str(option).strip()
        if text and text not in unique:
            unique.append(text)
    if answer not in unique:
        unique.append(answer)
    unique = unique[:4]
    if answer not in unique:
        unique[-1] = answer
    rng.shuffle(unique)
    return unique, unique.index(answer)


def build_skill_quiz(skill_id: str, normalizer: SkillNormalizer) -> dict[str, Any]:
    """Deterministic quick skill check generated from taxonomy metadata."""
    skill = normalizer.get_skill(skill_id)
    rng = random.Random(f"skilllens-quiz-{skill_id}")
    categories = list(normalizer.categories)
    domains = list(normalizer.domains)
    same_category = sorted(
        other["name"]
        for other in normalizer.skills.values()
        if other["id"] != skill_id and other["category"] == skill["category"]
    )
    other_skills = sorted(
        other["name"] for other in normalizer.skills.values() if other["id"] != skill_id
    )
    prereqs = normalizer.prerequisites(skill_id)
    prereq_names = [normalizer.get_skill(pre_id)["name"] for pre_id in prereqs if pre_id in normalizer.skills]

    questions: list[dict[str, Any]] = []

    def add(prompt: str, answer: str, distractors: list[str], explanation: str) -> None:
        options = [answer]
        for item in distractors:
            if item and item != answer and item not in options:
                options.append(item)
        while len(options) < 4:
            fallback = rng.choice(categories + domains + other_skills)
            if fallback not in options:
                options.append(fallback)
        options, answer_index = _shuffle_with_answer(options, answer, rng)
        questions.append(
            {
                "id": f"q{len(questions) + 1}",
                "prompt": prompt,
                "options": options,
                "answer_index": answer_index,
                "explanation": explanation,
            }
        )

    domain_answer = skill.get("domain") or category_to_domain(skill["category"])
    add(
        f"Which occupational domain does {skill['name']} belong to?",
        domain_answer,
        [item for item in domains if item != domain_answer][:3],
        f"{skill['name']} is mapped to the {domain_answer} domain in the ESCO/O*NET-aligned taxonomy.",
    )
    add(
        f"Which taxonomy category best matches {skill['name']}?",
        skill["category"],
        [item for item in categories if item != skill["category"]][:3],
        f"{skill['name']} belongs to {skill['category']}.",
    )
    if prereq_names:
        add(
            f"Which skill is a recommended prerequisite for {skill['name']}?",
            prereq_names[0],
            other_skills[:3],
            f"{prereq_names[0]} is listed as a prerequisite before {skill['name']} in the learning graph.",
        )
    else:
        add(
            f"Which statement is true about {skill['name']} in the SkillLens prerequisite graph?",
            "It has no prerequisite skills",
            [
                "It requires Kubernetes first",
                "It requires Machine Learning first",
                "It is only a preferred skill and never required",
            ],
            f"{skill['name']} is a foundational entry in its category and has no prerequisite skills.",
        )
    related_answer = same_category[0] if same_category else (other_skills[0] if other_skills else "Python")
    distractors = [item for item in other_skills if item != related_answer][:3]
    add(
        f"Which skill is most closely related to {skill['name']} in the taxonomy?",
        related_answer,
        distractors,
        f"{related_answer} appears near {skill['name']} in the canonical taxonomy.",
    )
    return {
        "skill_id": skill_id,
        "skill_name": skill["name"],
        "category": skill["category"],
        "domain": domain_answer,
        "pass_score": QUIZ_PASS_SCORE,
        "questions": questions,
    }


def grade_skill_quiz(
    skill_id: str, answers: list[int], normalizer: SkillNormalizer
) -> dict[str, Any]:
    quiz = build_skill_quiz(skill_id, normalizer)
    questions = quiz["questions"]
    correct = 0
    for index, question in enumerate(questions):
        selected = answers[index] if index < len(answers) else None
        if isinstance(selected, int) and selected == int(question["answer_index"]):
            correct += 1
    total = len(questions)
    score = int(round(100.0 * correct / total)) if total else 0
    return {
        "skill_id": skill_id,
        "skill_name": quiz["skill_name"],
        "correct": correct,
        "total": total,
        "score": score,
        "passed": score >= QUIZ_PASS_SCORE,
    }
