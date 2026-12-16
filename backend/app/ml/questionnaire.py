"""Role-specific readiness questions, answer validation, and skill calibration."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from ..config import DATA_DIR
from .normalizer import SkillNormalizer

GENERIC_OPTIONS = [
    {"id": "none", "label": "Not yet", "value": 0},
    {"id": "course", "label": "Course or practice", "value": 1},
    {"id": "shipped", "label": "Hands-on in a project", "value": 2},
    {"id": "owned", "label": "Owned independently", "value": 3},
]

DEFAULT_WEEKLY_HOURS = 3.0


def pacing_for(hours: float | None) -> dict[str, Any]:
    if hours is None:
        return {
            "key": "unset",
            "label": "Not set",
            "hours_per_week": None,
            "default_hours": DEFAULT_WEEKLY_HOURS,
            "advice": "Set weekly study time to pace your learning path.",
        }
    hours = max(0.0, float(hours))
    if hours < 2:
        return {
            "key": "light",
            "label": "Light",
            "hours_per_week": hours,
            "default_hours": DEFAULT_WEEKLY_HOURS,
            "advice": "Short blocks first. Close foundation gaps before stretching skills.",
        }
    if hours < 5:
        return {
            "key": "steady",
            "label": "Steady",
            "hours_per_week": hours,
            "default_hours": DEFAULT_WEEKLY_HOURS,
            "advice": "Balance foundation gaps with one rising skill.",
        }
    if hours < 8:
        return {
            "key": "focused",
            "label": "Focused",
            "hours_per_week": hours,
            "default_hours": DEFAULT_WEEKLY_HOURS,
            "advice": "Mix core and rising skills while they are fresh.",
        }
    return {
        "key": "intensive",
        "label": "Intensive",
        "hours_per_week": hours,
        "default_hours": DEFAULT_WEEKLY_HOURS,
        "advice": "Sprint on the highest-urgency core and rising gaps first.",
    }


class QuestionnaireCatalog:
    """Loads role-specific questions and resolves answer evidence."""

    def __init__(
        self,
        questionnaire_path: str | Path | None = None,
        normalizer: SkillNormalizer | None = None,
    ):
        self.path = Path(questionnaire_path) if questionnaire_path else DATA_DIR / "role_questionnaires.json"
        self.normalizer = normalizer or SkillNormalizer()
        payload: dict[str, Any] = {}
        if self.path.exists():
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.weekly_hours_options = list(payload.get("weekly_hours_options", []))
        if not self.weekly_hours_options:
            self.weekly_hours_options = [
                {"id": "light", "label": "Under 2 h / week", "hours": 1},
                {"id": "steady", "label": "2–4 h / week", "hours": 3},
                {"id": "focused", "label": "5–7 h / week", "hours": 6},
                {"id": "intensive", "label": "8+ h / week", "hours": 10},
            ]
        self.roles: dict[str, list[dict[str, Any]]] = dict(payload.get("roles", {}))

    @staticmethod
    def _role_code(role: dict[str, Any]) -> str:
        return str(role.get("code") or role.get("role_code") or "")

    def _generic_questions(self, role: dict[str, Any]) -> list[dict[str, Any]]:
        questions: list[dict[str, Any]] = []
        for requirement in (role.get("required_skills") or [])[:5]:
            skill_id = str(requirement.get("skill_id") or "")
            if not skill_id:
                continue
            name = str(requirement.get("name") or skill_id)
            questions.append(
                {
                    "id": f"role_{skill_id}",
                    "prompt": f"Hands-on experience with {name}",
                    "skill_ids": [skill_id],
                    "options": [dict(option) for option in GENERIC_OPTIONS],
                }
            )
        if not questions:
            questions.append(
                {
                    "id": "role_general",
                    "prompt": "Hands-on experience with the core role skills",
                    "skill_ids": [],
                    "options": [dict(option) for option in GENERIC_OPTIONS],
                }
            )
        return questions

    def for_role(self, role: dict[str, Any]) -> dict[str, Any]:
        code = self._role_code(role)
        questions = self.roles.get(code) or self._generic_questions(role)
        serialized: list[dict[str, Any]] = []
        for question in questions:
            skill_ids = [str(skill_id) for skill_id in question.get("skill_ids", [])]
            skill_names: list[str] = []
            for skill_id in skill_ids:
                if skill_id in self.normalizer.skills:
                    skill_names.append(self.normalizer.get_skill(skill_id)["name"])
                else:
                    skill_names.append(skill_id)
            serialized.append(
                {
                    "id": str(question["id"]),
                    "prompt": str(question["prompt"]),
                    "skill_ids": skill_ids,
                    "skill_names": skill_names,
                    "options": [
                        {
                            "id": str(option["id"]),
                            "label": str(option["label"]),
                            "value": int(option["value"]),
                        }
                        for option in question.get("options", [])
                    ],
                }
            )
        return {
            "role_id": role.get("id"),
            "role_code": code,
            "role_title": role.get("title", ""),
            "questions": serialized,
            "weekly_hours_options": [dict(option) for option in self.weekly_hours_options],
        }

    def validate_answers(self, role: dict[str, Any], answers: dict[str, str] | None) -> dict[str, str]:
        """Return only known answers, raising ValueError for unknown question or option ids."""
        if not answers:
            return {}
        metadata = self.for_role(role)
        by_question = {question["id"]: question for question in metadata["questions"]}
        cleaned: dict[str, str] = {}
        for question_id, option_id in answers.items():
            question = by_question.get(str(question_id))
            if question is None:
                raise ValueError(f"Unknown question '{question_id}' for this role")
            valid_options = {option["id"]: option for option in question["options"]}
            option = valid_options.get(str(option_id))
            if option is None:
                raise ValueError(f"Unknown option '{option_id}' for question '{question_id}'")
            cleaned[str(question_id)] = str(option_id)
        return cleaned

    def resolve(
        self,
        role: dict[str, Any],
        answers: dict[str, str] | None = None,
        weekly_study_hours: float | None = None,
    ) -> dict[str, Any]:
        """Turn raw answers into per-skill evidence (0-1) and a calibration summary."""
        metadata = self.for_role(role)
        cleaned = self.validate_answers(role, answers)

        evidence_lists: dict[str, list[float]] = {}
        answered_values: list[float] = []
        for question in metadata["questions"]:
            option_id = cleaned.get(question["id"])
            if option_id is None:
                continue
            option = next((item for item in question["options"] if item["id"] == option_id), None)
            if option is None:
                continue
            normalized = max(0.0, min(1.0, float(option["value"]) / 3.0))
            answered_values.append(normalized)
            for skill_id in question["skill_ids"]:
                evidence_lists.setdefault(skill_id, []).append(normalized)

        skill_evidence = {
            skill_id: round(sum(values) / len(values), 4)
            for skill_id, values in evidence_lists.items()
            if values
        }
        answered_count = len(answered_values)
        total_questions = max(1, len(metadata["questions"]))
        practice_index = (
            round(sum(answered_values) / len(answered_values) * 100.0, 1) if answered_values else None
        )
        hours = round(float(weekly_study_hours), 2) if weekly_study_hours is not None else None
        return {
            "applied": answered_count > 0,
            "answered_count": answered_count,
            "total_questions": total_questions,
            "practice_index": practice_index,
            "answers": cleaned,
            "weekly_study_hours": hours,
            "pacing": pacing_for(hours),
            "skill_evidence": skill_evidence,
        }

    def calibrate_skills(
        self, skills: list[dict[str, Any]], skill_evidence: dict[str, float]
    ) -> list[dict[str, Any]]:
        """Calibrate resume proficiency using hands-on evidence from role questions.

        - evidence 0.0 (not yet): resume claim discounted to 70% (theory-only).
        - evidence up to 2/3 (coursework -> shipped): linear recovery to 100%.
        - evidence above 2/3 (owned): up to +0.5 level, capped at 5.
        - skill missing from resume but hands-on evidence > 0: partial credit
          (0.75 + 1.5 * evidence), which can reduce but not fully erase the gap.
        """
        calibrated: list[dict[str, Any]] = []
        for skill in skills:
            item = dict(skill)
            skill_id = str(item.get("skill_id") or "")
            base = float(item.get("proficiency", 0.0))
            evidence = skill_evidence.get(skill_id)
            effective = base
            if evidence is not None:
                if base > 0:
                    if evidence <= 2.0 / 3.0:
                        effective = base * (0.70 + 0.45 * evidence)
                    else:
                        boost = 0.5 * ((evidence - (2.0 / 3.0)) / (1.0 / 3.0))
                        effective = min(base + 0.5, base + boost)
                elif evidence > 0:
                    effective = 0.75 + 1.5 * evidence
            effective = round(max(0.0, min(5.0, effective)), 2)
            item["effective_proficiency"] = effective
            item["base_proficiency"] = round(base, 2)
            item["calibration_delta"] = round(effective - base, 2)
            if evidence is not None:
                item["evidence_score"] = round(float(evidence), 4)
            calibrated.append(item)
        return calibrated

    def estimated_weeks(self, estimated_hours: float, weekly_study_hours: float | None) -> tuple[int, float]:
        hours = float(weekly_study_hours) if weekly_study_hours and weekly_study_hours > 0 else DEFAULT_WEEKLY_HOURS
        weeks = max(1, int(math.ceil(float(estimated_hours) / hours)))
        return weeks, hours
