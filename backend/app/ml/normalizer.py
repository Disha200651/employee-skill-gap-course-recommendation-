"""Skill normalization and taxonomy pipeline.

Maps messy raw skill input to canonical taxonomy skills using exact alias
lookups first and controlled fuzzy matching second. Fuzzy matches must clear a
strict threshold and beat the runner-up skill by a margin, so unrelated skills
do not merge.
"""

from __future__ import annotations

import json
import re
import unicodedata
import weakref
from pathlib import Path
from typing import Any, Iterable

from rapidfuzz import fuzz

from ..config import DATA_DIR

FUZZY_THRESHOLD = 88.0
FUZZY_MIN_LENGTH = 4
FUZZY_MIN_MARGIN = 3.0
DEFAULT_PROFICIENCY = 3.0

DOMAIN_BY_CATEGORY: dict[str, str] = {
    "Programming": "Backend",
    "Backend & APIs": "Backend",
    "Frontend & UI": "Frontend",
    "Data & ML": "Data & ML",
    "Cloud & DevOps": "Cloud & DevOps",
    "Databases": "Databases",
    "Testing & QA": "Testing & QA",
    "Security": "Security",
}
DEFAULT_DOMAINS = ["Backend", "Frontend", "Cloud & DevOps", "Data & ML", "Databases", "Testing & QA", "Security"]


def category_to_domain(category: Any) -> str:
    return DOMAIN_BY_CATEGORY.get(str(category or ""), "Backend")


# Custom skills added by HR are kept in a module-level registry so every
# SkillNormalizer instance (one per router module) sees them at runtime.
_CUSTOM_SKILL_DEFS: dict[str, dict[str, Any]] = {}
_INSTANCES: "weakref.WeakSet[SkillNormalizer]" = weakref.WeakSet()


def sync_custom_skills(skill_defs: Iterable[dict[str, Any]]) -> None:
    """Replace the custom-skill registry (called at startup from the database)."""
    _CUSTOM_SKILL_DEFS.clear()
    for skill_def in skill_defs:
        skill_id = str(skill_def.get("id") or "").strip()
        if skill_id:
            _CUSTOM_SKILL_DEFS[skill_id] = dict(skill_def)
    for instance in list(_INSTANCES):
        for skill_def in _CUSTOM_SKILL_DEFS.values():
            instance._apply_skill_def(skill_def)


def register_custom_skill(skill_def: dict[str, Any]) -> None:
    """Add one custom skill to the registry and every live normalizer instance."""
    skill_id = str(skill_def["id"]).strip()
    _CUSTOM_SKILL_DEFS[skill_id] = dict(skill_def)
    for instance in list(_INSTANCES):
        instance._apply_skill_def(skill_def)


def is_custom_skill(skill_id: str) -> bool:
    return skill_id in _CUSTOM_SKILL_DEFS

PROFICIENCY_ALIASES: dict[str, float] = {
    "beginner": 1.0,
    "basic": 1.0,
    "novice": 1.0,
    "elementary": 2.0,
    "intermediate": 3.0,
    "working knowledge": 3.0,
    "advanced": 4.0,
    "proficient": 4.0,
    "expert": 5.0,
}


def clean_text(value: Any) -> str:
    """Lowercase, normalize Unicode, and replace punctuation with spaces."""
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_proficiency(value: Any) -> float | None:
    """Parse 1-5 numbers or level labels into a proficiency score, else None."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return round(number, 2) if 1.0 <= number <= 5.0 else None
    text = str(value).strip().lower()
    if not text:
        return None
    try:
        number = float(text)
        return round(number, 2) if 1.0 <= number <= 5.0 else None
    except ValueError:
        return PROFICIENCY_ALIASES.get(text)


def proficiency_label(score: float) -> str:
    if score <= 2.0:
        return "Beginner"
    if score < 4.0:
        return "Intermediate"
    return "Advanced"


def split_skill_tokens(raw: Any) -> list[str]:
    """Split raw skill text on common delimiters used in CSV and UI input."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        tokens: list[str] = []
        for item in raw:
            tokens.extend(re.split(r"[;\n|,]+", str(item)))
        return [token.strip() for token in tokens if token.strip()]
    return [token.strip() for token in re.split(r"[;\n|,]+", str(raw)) if token.strip()]


class SkillNormalizer:
    """Canonical skill lookup loaded from data/skill_taxonomy.json."""

    def __init__(self, taxonomy_path: str | Path | None = None, fuzzy_threshold: float = FUZZY_THRESHOLD):
        self.taxonomy_path = Path(taxonomy_path) if taxonomy_path else DATA_DIR / "skill_taxonomy.json"
        self.fuzzy_threshold = float(fuzzy_threshold)
        payload = json.loads(self.taxonomy_path.read_text(encoding="utf-8"))
        self.categories: list[str] = list(payload.get("categories", []))
        self.domains: list[str] = list(payload.get("domains", DEFAULT_DOMAINS)) or list(DEFAULT_DOMAINS)
        self.skills: dict[str, dict[str, Any]] = {}
        self.alias_lookup: dict[str, str] = {}
        self._search_keys: dict[str, list[str]] = {}

        for item in payload.get("skills", []):
            self._add_skill(item)
        for skill_def in _CUSTOM_SKILL_DEFS.values():
            self._apply_skill_def(skill_def)
        _INSTANCES.add(self)

    def _add_skill(
        self,
        item: dict[str, Any],
        *,
        strict: bool = True,
        allow_new_category: bool = False,
    ) -> None:
        skill_id = str(item["id"]).strip()
        if skill_id in self.skills:
            if strict:
                raise ValueError(f"Duplicate skill id in taxonomy: {skill_id}")
            return
        category = str(item["category"]).strip()
        if category not in self.categories:
            if allow_new_category:
                self.categories.append(category)
            else:
                raise ValueError(f"Skill '{skill_id}' uses unknown category '{category}'")
        domain = str(item.get("domain") or item.get("occupational_domain") or category_to_domain(category)).strip()
        if domain and domain not in self.domains:
            self.domains.append(domain)
        prereqs = [
            str(pre).strip()
            for pre in item.get("prerequisite_skill_ids", [])
            if str(pre).strip() and str(pre).strip() != skill_id
        ]
        skill = {
            "id": skill_id,
            "name": str(item["name"]).strip(),
            "category": category,
            "domain": domain,
            "occupational_domain": domain,
            "prerequisite_skill_ids": prereqs,
            "aliases": [str(alias).strip() for alias in item.get("aliases", []) if str(alias).strip()],
        }
        keys: set[str] = set()
        for label in [skill["name"], *skill["aliases"]]:
            cleaned = clean_text(label)
            if not cleaned:
                continue
            existing = self.alias_lookup.get(cleaned)
            if existing and existing != skill_id:
                if strict:
                    raise ValueError(
                        f"Alias '{label}' collides between taxonomy skills '{existing}' and '{skill_id}'"
                    )
                continue
            self.alias_lookup[cleaned] = skill_id
            keys.add(cleaned)
        if not keys:
            if strict:
                raise ValueError(f"Skill '{skill_id}' needs a name or alias")
            return
        self.skills[skill_id] = skill
        self._search_keys[skill_id] = sorted(keys)

    def _apply_skill_def(self, skill_def: dict[str, Any]) -> None:
        """Add a custom skill definition without raising on existing ids/aliases."""
        if str(skill_def.get("id") or "").strip() in self.skills:
            return
        try:
            self._add_skill(skill_def, strict=False, allow_new_category=True)
        except (ValueError, KeyError):
            return

    def get_skill(self, skill_id: str) -> dict[str, Any]:
        if skill_id not in self.skills:
            raise KeyError(f"Unknown canonical skill id: {skill_id}")
        return self.skills[skill_id]

    def skill_domain(self, skill_id: str) -> str:
        skill = self.skills.get(skill_id)
        if skill is None:
            return "Backend"
        return str(skill.get("domain") or category_to_domain(skill.get("category")))

    def prerequisites(self, skill_id: str) -> list[str]:
        skill = self.skills.get(skill_id)
        return list(skill.get("prerequisite_skill_ids", [])) if skill else []

    def normalize_name(self, raw: Any) -> tuple[str | None, str, float]:
        """Return (skill_id, method, score) for one raw skill label."""
        cleaned = clean_text(raw)
        if not cleaned:
            return None, "unmatched", 0.0

        exact = self.alias_lookup.get(cleaned)
        if exact:
            return exact, "exact", 100.0

        if len(cleaned) < FUZZY_MIN_LENGTH:
            return None, "unmatched", 0.0

        scores: dict[str, float] = {}
        for skill_id, keys in self._search_keys.items():
            best_for_skill = max(float(fuzz.token_sort_ratio(cleaned, key)) for key in keys)
            scores[skill_id] = best_for_skill

        if not scores:
            return None, "unmatched", 0.0
        ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
        best_id, best_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        if best_score >= self.fuzzy_threshold and (best_score - second_score) >= FUZZY_MIN_MARGIN:
            return best_id, "fuzzy", round(best_score, 2)
        return None, "unmatched", round(best_score, 2)

    @staticmethod
    def _split_level(token: str) -> tuple[str, str | None]:
        token = token.strip()
        parenthesized = re.match(r"^(.*?)\s*\(\s*([^)]+?)\s*\)\s*$", token)
        if parenthesized and parse_proficiency(parenthesized.group(2)) is not None:
            return parenthesized.group(1).strip(), parenthesized.group(2).strip()
        if ":" in token:
            name, level = token.rsplit(":", 1)
            if not level.strip() or parse_proficiency(level) is not None:
                return name.strip(), level.strip() or None
        return token, None

    def normalize_raw_skills(self, raw_skills: Any) -> dict[str, list]:
        """Normalize 'skill:level; skill' raw text into canonical skill entries."""
        entries: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        unmatched: list[str] = []

        for token in split_skill_tokens(raw_skills):
            name_part, level_part = self._split_level(token)
            if not name_part:
                continue
            skill_id, method, score = self.normalize_name(name_part)
            if not skill_id:
                unmatched.append(name_part.strip())
                continue
            skill = self.skills[skill_id]
            proficiency = parse_proficiency(level_part) if level_part is not None else None
            if proficiency is None:
                proficiency = DEFAULT_PROFICIENCY
            entry = {
                "skill_id": skill_id,
                "name": skill["name"],
                "category": skill["category"],
                "domain": skill.get("domain") or category_to_domain(skill["category"]),
                "proficiency": round(float(proficiency), 2),
                "normalized_proficiency": round(float(proficiency) / 5.0, 4),
                "proficiency_level": proficiency_label(float(proficiency)),
                "raw": token,
                "match_method": method,
                "match_score": round(float(score), 2),
            }
            existing = entries.get(skill_id)
            if existing is None:
                entries[skill_id] = entry
                order.append(skill_id)
            elif entry["proficiency"] > existing["proficiency"]:
                entries[skill_id] = entry

        return {"skills": [entries[skill_id] for skill_id in order], "unmatched_skills": unmatched}

    def parse_raw_skills(self, raw_skills: Any) -> list[dict[str, Any]]:
        return self.normalize_raw_skills(raw_skills)["skills"]

    def normalize_skill_names(self, values: Any) -> tuple[list[dict[str, Any]], list[str]]:
        """Normalize a list of skill names (no proficiency levels) without fuzzy pollution."""
        if values is None:
            items: list[str] = []
        elif isinstance(values, str):
            items = [part.strip() for part in re.split(r"[;|\n]+", values) if part.strip()]
        else:
            items = [str(item).strip() for item in values if str(item).strip()]

        normalized: list[dict[str, Any]] = []
        unmatched: list[str] = []
        seen: set[str] = set()
        for item in items:
            skill_id, _method, _score = self.normalize_name(item)
            if not skill_id:
                unmatched.append(item)
                continue
            if skill_id in seen:
                continue
            seen.add(skill_id)
            skill = self.skills[skill_id]
            normalized.append(
                {
                    "skill_id": skill_id,
                    "name": skill["name"],
                    "category": skill["category"],
                    "domain": skill.get("domain") or category_to_domain(skill["category"]),
                }
            )
        return normalized, unmatched
