"""Shared domain helpers that convert raw role/course input into canonical records."""

from __future__ import annotations

import re
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from .audit import log_audit
from .ml.normalizer import DOMAIN_BY_CATEGORY, SkillNormalizer, clean_text, register_custom_skill
from .models import CustomSkill, User

AUTO_SKILL_CATEGORY = "General"


def _skill_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:60] or "skill"


def create_skill_from_role(
    db: Session,
    normalizer: SkillNormalizer,
    raw_name: Any,
    *,
    category: str = AUTO_SKILL_CATEGORY,
    domain: str = "",
    actor: User | None = None,
) -> dict[str, Any] | None:
    """Add an unknown role skill to the taxonomy so HR can type new skills directly."""
    name = " ".join(str(raw_name or "").split())
    if len(name) < 2:
        return None
    existing = normalizer.alias_lookup.get(clean_text(name))
    if existing:
        return normalizer.skills.get(existing)
    category = " ".join(str(category or "").split()) or AUTO_SKILL_CATEGORY
    domain = " ".join(str(domain or "").split()) or DOMAIN_BY_CATEGORY.get(category) or category

    base_id = _skill_slug(name)
    skill_id = base_id
    suffix = 2
    while (
        skill_id in normalizer.skills
        or db.scalar(select(CustomSkill.id).where(CustomSkill.skill_id == skill_id)) is not None
    ):
        skill_id = f"{base_id}-{suffix}"
        suffix += 1

    db.add(
        CustomSkill(
            skill_id=skill_id,
            name=name,
            category=category,
            domain=domain,
            aliases_json=[],
            created_by=actor.id if actor is not None else None,
        )
    )
    db.flush()
    register_custom_skill(
        {
            "id": skill_id,
            "name": name,
            "category": category,
            "domain": domain,
            "prerequisite_skill_ids": [],
            "aliases": [],
        }
    )
    log_audit(
        db,
        actor,
        "skill.create",
        "skill",
        skill_id,
        {"name": name, "category": category, "domain": domain, "aliases": [], "auto_created": True},
    )
    return normalizer.skills.get(skill_id)


def split_field(value: Any) -> list[str]:
    """Split semicolon/pipe/newline lists from CSV or forms."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [part.strip() for part in re.split(r"[;|\n]+", str(value)) if part.strip()]


def _resolve_skill(raw: Any, normalizer: SkillNormalizer) -> dict[str, Any] | None:
    text = str(raw or "").strip()
    if not text:
        return None
    skill_id, _method, _score = normalizer.normalize_name(text)
    if not skill_id:
        return None
    return normalizer.get_skill(skill_id)


def normalize_required_text(text: Any, normalizer: SkillNormalizer) -> list[dict[str, Any]]:
    """Parse 'Skill:weight:target; ...' into canonical weighted requirements."""
    parts = split_field(text)
    if not parts:
        raise ValueError("At least one required skill is needed in Skill:weight:target format")
    return build_required_skills(
        [_parse_required_part(part) for part in parts],
        normalizer,
    )


def _parse_required_part(part: str) -> dict[str, Any]:
    bits = [bit.strip() for bit in part.split(":")]
    if len(bits) != 3 or not bits[0]:
        raise ValueError(f"'{part}' must use Skill:weight:target format (for example Python:5:4)")
    name, weight_text, target_text = bits
    try:
        weight_float = float(weight_text)
        target = float(target_text)
    except ValueError as exc:
        raise ValueError(f"'{part}' has a non-numeric weight or target proficiency") from exc
    if not weight_float.is_integer() or not 1 <= weight_float <= 5:
        raise ValueError(f"Weight for '{name}' must be an integer from 1 to 5")
    if not 1 <= target <= 5:
        raise ValueError(f"Target proficiency for '{name}' must be from 1 to 5")
    return {"skill": name, "weight": int(weight_float), "target_proficiency": round(target, 2)}


def build_required_skills(
    items: Iterable[Any],
    normalizer: SkillNormalizer,
    *,
    skill_creator: Any = None,
) -> list[dict[str, Any]]:
    """Resolve API/import items: [{skill, weight, target_proficiency}] or already canonical dicts.

    When skill_creator is given, unknown skill names are passed to it so they can be
    added to the taxonomy on the fly (used by HR role creation).
    """
    parsed: list[tuple[str, Any, float, float]] = []
    for raw_item in items:
        item = raw_item.model_dump() if hasattr(raw_item, "model_dump") else raw_item
        if not isinstance(item, dict):
            raise ValueError("Each required skill must be an object with skill, weight, and target_proficiency")
        label = str(item.get("skill") or item.get("name") or item.get("skill_id") or "").strip()
        if not label:
            raise ValueError("Each required skill needs a skill name")
        try:
            weight_float = float(item.get("weight", 3))
            target = float(item.get("target_proficiency", 3))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Weight and target proficiency for '{label}' must be numeric") from exc
        if not weight_float.is_integer() or not 1 <= weight_float <= 5:
            raise ValueError(f"Weight for '{label}' must be an integer from 1 to 5")
        if not 1 <= target <= 5:
            raise ValueError(f"Target proficiency for '{label}' must be from 1 to 5")
        parsed.append((label, item.get("skill_id"), int(weight_float), target))

    if not parsed:
        raise ValueError("At least one required skill is needed")

    def resolve(label: str, explicit_id: Any) -> dict[str, Any] | None:
        if explicit_id and explicit_id in normalizer.skills:
            return normalizer.get_skill(explicit_id)
        return _resolve_skill(label, normalizer)

    resolved = [(label, resolve(label, explicit_id), weight, target) for label, explicit_id, weight, target in parsed]
    missing = [label for label, skill, _weight, _target in resolved if skill is None]
    if missing and skill_creator is not None:
        for label in dict.fromkeys(missing):
            skill_creator(label)
        resolved = [
            (label, resolve(label, explicit_id), weight, target)
            for label, explicit_id, weight, target in parsed
        ]

    required: list[dict[str, Any]] = []
    seen: set[str] = set()
    for label, skill, weight, target in resolved:
        if not skill:
            raise ValueError(f"Unknown skill '{label}'. Use a skill from the taxonomy.")
        skill_id = skill["id"]
        if skill_id in seen:
            raise ValueError(f"Duplicate required skill '{skill['name']}'")
        seen.add(skill_id)
        required.append(
            {
                "skill_id": skill_id,
                "name": skill["name"],
                "category": skill["category"],
                "weight": weight,
                "target_proficiency": round(target, 2),
            }
        )
    return required


def build_preferred_skills(
    names: Iterable[Any],
    normalizer: SkillNormalizer,
    *,
    skill_creator: Any = None,
) -> list[dict[str, Any]]:
    preferred: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_name in names or []:
        if isinstance(raw_name, dict):
            raw_name = raw_name.get("name") or raw_name.get("skill") or ""
        text = str(raw_name).strip()
        if not text:
            continue
        skill = _resolve_skill(text, normalizer)
        if not skill and skill_creator is not None:
            skill_creator(text)
            skill = _resolve_skill(text, normalizer)
        if not skill:
            raise ValueError(f"Unknown preferred skill '{text}'. Use a skill from the taxonomy.")
        if skill["id"] in seen:
            continue
        seen.add(skill["id"])
        preferred.append({"skill_id": skill["id"], "name": skill["name"], "category": skill["category"]})
    return preferred


def build_course_targets(names: Iterable[Any], normalizer: SkillNormalizer) -> list[str]:
    """Resolve course target skills to canonical names; reject unknown skills."""
    targets: list[str] = []
    seen: set[str] = set()
    for raw_name in names or []:
        text = str(raw_name).strip()
        if not text:
            continue
        skill = _resolve_skill(text, normalizer)
        if not skill:
            raise ValueError(f"Unknown target skill '{text}'. Use a skill from the taxonomy.")
        if skill["id"] in seen:
            continue
        seen.add(skill["id"])
        targets.append(skill["name"])
    if not targets:
        raise ValueError("At least one target skill is needed")
    return targets


def sanitize_code(value: Any) -> str | None:
    """Normalize a user-supplied code to uppercase hyphenated form."""
    cleaned = re.sub(r"[^A-Z0-9]+", "-", str(value or "").strip().upper()).strip("-")
    return cleaned[:40] or None


def generate_unique_code(db: Session, model: Any, prefix: str, base: str | None = None) -> str:
    """Generate a unique human-readable code such as ROLE-009 or CRS-PY-009."""
    column = model.code
    if base:
        cleaned = re.sub(r"[^A-Z0-9]+", "-", str(base).upper()).strip("-")[:30] or prefix
        candidate = cleaned
        suffix = 2
        while db.scalar(select(model.id).where(column == candidate)) is not None:
            candidate = f"{cleaned[:26]}-{suffix}"
            suffix += 1
        return candidate

    numbers = db.scalars(select(column)).all()
    counter = 1
    existing = set(numbers)
    while True:
        candidate = f"{prefix}-{counter:03d}"
        if candidate not in existing:
            return candidate
        counter += 1
