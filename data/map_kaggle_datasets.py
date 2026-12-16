"""Map the recommended Kaggle datasets into SkillLens-ready catalog files.

Sources:
- Jobnity IT Job Roles Skills Taxonomy Clean Resumes
  https://www.kaggle.com/datasets/simplynidhi/jobnity-it-job-roles-skills-taxonomy-clean-resumes
- Multi-Platform Online Courses Dataset
  https://www.kaggle.com/datasets/everydaycodings/multi-platform-online-courses-dataset

Outputs (in data/):
- kaggle_roles.csv       New roles mapped from Jobnity role skills.
- kaggle_courses.csv     Courses mapped from Udemy + Coursera rows to canonical skills.
- kaggle_mapping_report.json  Provenance, counts, and mapping notes.

Usage:
    backend/.venv/Scripts/python.exe data/map_kaggle_datasets.py
    backend/.venv/Scripts/python.exe data/map_kaggle_datasets.py --jobnity-dir PATH --courses-dir PATH
"""

from __future__ import annotations

import argparse
import ast
import csv
import io
import json
import re
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.ml.normalizer import SkillNormalizer  # noqa: E402
from app.ml.resume_parser import _skill_patterns  # noqa: E402

DATA_DIR = PROJECT_ROOT / "data"
JOB_INTY_URL = "https://www.kaggle.com/api/v1/datasets/download/simplynidhi/jobnity-it-job-roles-skills-taxonomy-clean-resumes"
COURSES_URL = "https://www.kaggle.com/api/v1/datasets/download/everydaycodings/multi-platform-online-courses-dataset"

CANDIDATE_ROLES = ["R005", "R006", "R028", "R029", "R031", "R032", "R034", "R036", "R039", "R040"]
SKIP_SKILL_CATEGORIES = {"Soft Skills", "CS Fundamentals", "IT Fundamentals", "Networking"}
LEVEL_TO_PROFICIENCY = {"Beginner": 3.0, "Intermediate": 4.0, "Advanced": 5.0}
EXPERIENCE_LEVEL_MAP = {
    "beginner": 1.0,
    "intermediate": 2.0,
    "advanced": 3.0,
}
COURSE_LEVEL_MAP = {
    "beginner": "Beginner",
    "beginner ": "Beginner",
    "all levels": "Intermediate",
    "intermediate": "Intermediate",
    "intermediate ": "Intermediate",
    "mixed": "Intermediate",
    "mixed ": "Intermediate",
    "expert": "Advanced",
    "advanced": "Advanced",
    "advanced ": "Advanced",
    "introductory": "Beginner",
}
COURSERA_DURATION_HOURS = {
    "less than 2 hours": 2.0,
    "1 - 4 weeks": 8.0,
    "1 - 3 months": 24.0,
    "3 - 6 months": 48.0,
    "6 - 12 months": 96.0,
}
STOPWORDS = {
    "with", "from", "that", "this", "your", "learn", "using", "course", "complete",
    "guide", "step", "build", "building", "master", "mastering", "the", "and", "for",
    "you", "are", "will", "how", "into", "get", "all", "new", "best", "top", "hands",
}


def _download_and_extract(url: str, workdir: Path) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    archive = workdir / "dataset.zip"
    if not archive.exists():
        request = urllib.request.Request(url, headers={"User-Agent": "SkillLens-Kaggle-Mapper/1.0"})
        with urllib.request.urlopen(request, timeout=120) as response:
            archive.write_bytes(response.read())
    target = workdir / "files"
    if not target.exists():
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as zip_handle:
            zip_handle.extractall(target)
    return target


def _role_seniority(experience_level: str) -> str:
    text = str(experience_level or "").lower()
    if "lead" in text or "architect" in text:
        return "Lead"
    if text.startswith("senior"):
        return "Senior"
    return "Mid-Level"


def _role_department(category: str) -> str:
    category = str(category or "").strip()
    if category in {"AI/ML", "Data Science"}:
        return "Data"
    if category == "Cloud":
        return "Cloud"
    if category == "Cybersecurity":
        return "Security"
    return "Engineering"


def map_roles(jobnity_dir: Path, normalizer: SkillNormalizer) -> tuple[list[dict[str, str]], list[dict]]:
    import pandas as pd

    roles = pd.read_csv(jobnity_dir / "job_roles_dataset.csv")
    role_skills = pd.read_csv(jobnity_dir / "role_skills_dataset.csv")
    role_by_id = {str(row.role_id): row for row in roles.itertuples(index=False)}

    mapped_rows: list[dict[str, str]] = []
    mapping_log: list[dict] = []

    for source_role_id in CANDIDATE_ROLES:
        role = role_by_id.get(source_role_id)
        if role is None:
            continue
        rows = role_skills[role_skills["role_id"] == source_role_id]
        mapped: dict[str, dict] = {}
        for row in rows.itertuples(index=False):
            category = str(getattr(row, "skill_category", "") or "")
            if category in SKIP_SKILL_CATEGORIES:
                continue
            raw_skill = str(getattr(row, "skill", "") or "").strip()
            if not raw_skill:
                continue
            skill_id, _method, _score = normalizer.normalize_name(raw_skill)
            if not skill_id:
                continue
            skill = normalizer.get_skill(skill_id)
            priority = float(getattr(row, "priority", 3) or 3)
            importance = str(getattr(row, "importance", "Required") or "Required")
            minimum_level = str(getattr(row, "minimum_level", "Intermediate") or "Intermediate")
            entry = {
                "skill_id": skill_id,
                "name": skill["name"],
                "category": skill["category"],
                "priority": int(max(1, min(5, round(priority)))),
                "is_required": importance.lower() == "required",
                "target": LEVEL_TO_PROFICIENCY.get(minimum_level, 4.0),
                "source_skill": raw_skill,
            }
            existing = mapped.get(skill_id)
            if existing is None or entry["priority"] > existing["priority"]:
                mapped[skill_id] = entry

        required = sorted(
            [item for item in mapped.values() if item["is_required"]],
            key=lambda item: (-item["priority"], item["name"]),
        )[:9]
        preferred = sorted(
            [item for item in mapped.values() if not item["is_required"]],
            key=lambda item: (-item["priority"], item["name"]),
        )[:5]
        if len(required) < 4:
            continue
        code = f"KG-{source_role_id}"
        title = str(role.job_role).strip()
        summary = str(getattr(role, "role_description", "") or "").strip()
        if len(summary) > 260:
            summary = summary[:257].rstrip() + "..."
        mapped_rows.append(
            {
                "role_id": code,
                "title": title,
                "department": _role_department(getattr(role, "category", "")),
                "seniority_level": _role_seniority(getattr(role, "experience_level", "")),
                "required_skills": "; ".join(
                    f"{item['name']}:{item['priority']}:{item['target']:g}" for item in required
                ),
                "preferred_skills": "; ".join(item["name"] for item in preferred),
                "summary": summary,
            }
        )
        mapping_log.append(
            {
                "source_role_id": source_role_id,
                "source_title": title,
                "app_role_code": code,
                "app_title": title,
                "seniority_level": _role_seniority(getattr(role, "experience_level", "")),
                "required_skills": [item["name"] for item in required],
                "preferred_skills": [item["name"] for item in preferred],
                "source_url": str(getattr(role, "source_url", "") or ""),
            }
        )
    return mapped_rows, mapping_log


def _extract_skill_scores(text: str, patterns: list[tuple[re.Pattern[str], str]], bonus: int, counter: Counter) -> None:
    for pattern, skill_id in patterns:
        count = len(pattern.findall(text))
        if count:
            counter[skill_id] += count * bonus


def _map_course_skills(
    title: str, text: str, patterns: list[tuple[re.Pattern[str], str]], normalizer: SkillNormalizer
) -> tuple[list[dict], set[str]]:
    title_counter: Counter = Counter()
    _extract_skill_scores(title, patterns, 1, title_counter)
    counter: Counter = Counter()
    _extract_skill_scores(title, patterns, 4, counter)
    _extract_skill_scores(text, patterns, 1, counter)
    ranked = sorted(counter.items(), key=lambda pair: (-pair[1], normalizer.skills[pair[0]]["name"]))
    result: list[dict] = []
    for skill_id, score in ranked[:4]:
        skill = normalizer.get_skill(skill_id)
        result.append({"skill_id": skill_id, "name": skill["name"], "score": int(score)})
    return result, set(title_counter.keys())


def _parse_reviews(value) -> float:
    text = str(value or "").strip().lower().replace(",", "")
    if not text or text == "nan":
        return 0.0
    multiplier = 1.0
    if text.endswith("k"):
        multiplier = 1000.0
        text = text[:-1]
    elif text.endswith("m"):
        multiplier = 1_000_000.0
        text = text[:-1]
    try:
        return float(text) * multiplier
    except ValueError:
        return 0.0


NON_ENGLISH_TITLE = re.compile(
    r"\b(?:de|do|da|em|para|con|del|la|el|suporte|ciberseguridad|gesti[oó]n|fundamentos|introducci[oó]n|aprendizaje|an[aá]lisis|ferramentas|projetos|dados|seguran[cç]a)\b",
    re.IGNORECASE,
)


def _is_english_title(title: str) -> bool:
    return title.isascii() and not NON_ENGLISH_TITLE.search(title)


def _clean_description(value: str, limit: int = 260) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) > limit:
        text = text[: limit - 3].rstrip() + "..."
    return text


def _keywords(title: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9+#./-]{2,}", title.lower())
    result: list[str] = []
    for word in words:
        if word in STOPWORDS or len(word) < 4 or word in result:
            continue
        result.append(word)
        if len(result) >= 5:
            break
    return result


def collect_courses(
    courses_dir: Path,
    normalizer: SkillNormalizer,
    target_skill_ids: list[str],
    max_courses: int = 64,
) -> tuple[list[dict], dict]:
    import pandas as pd

    patterns = _skill_patterns(normalizer)
    candidates: list[dict] = []

    # --- Udemy ------------------------------------------------------------
    udemy_path = courses_dir / "Udemy.csv"
    if udemy_path.exists():
        udemy = pd.read_csv(udemy_path)
        for row in udemy.itertuples(index=False):
            try:
                rating = float(getattr(row, "rating", 0) or 0)
                reviews = float(getattr(row, "reviewcount", 0) or 0)
            except (TypeError, ValueError):
                continue
            if rating < 4.4 or reviews < 300:
                continue
            title = str(getattr(row, "title", "") or "").strip()
            description = str(getattr(row, "description", "") or "").strip()
            level = COURSE_LEVEL_MAP.get(str(getattr(row, "level", "") or "").strip().lower())
            if not title or not level or not _is_english_title(title):
                continue
            duration_match = re.match(r"\s*([\d.]+)", str(getattr(row, "duration", "") or ""))
            if not duration_match:
                continue
            duration = float(duration_match.group(1))
            if duration <= 0 or duration > 500:
                continue
            mapped, title_skill_ids = _map_course_skills(
                title, f"{description} {getattr(row, 'instructor', '')}", patterns, normalizer
            )
            # Keep courses whose title names at least one canonical skill.
            if not mapped or not title_skill_ids:
                continue
            candidates.append(
                {
                    "source": "Udemy",
                    "code_prefix": "KG-UD",
                    "title": title,
                    "provider": "Udemy",
                    "level": level,
                    "duration_hours": round(duration, 1),
                    "mapped": mapped,
                    "description": _clean_description(description),
                    "rating": round(min(5.0, max(0.0, rating)), 2),
                    "reviews": reviews,
                    "url": "https://www.udemy.com/",
                }
            )

    # --- Coursera ---------------------------------------------------------
    coursera_path = courses_dir / "Coursera.csv"
    if coursera_path.exists():
        coursera = pd.read_csv(coursera_path)
        for row in coursera.itertuples(index=False):
            title = str(getattr(row, "course", "") or "").strip()
            if not title or not _is_english_title(title):
                continue
            try:
                rating = float(getattr(row, "rating", 0) or 0)
            except (TypeError, ValueError):
                continue
            reviews = _parse_reviews(getattr(row, "reviewcount", 0))
            if rating < 4.5 or reviews < 500:
                continue
            raw_level = str(getattr(row, "level", "") or "").strip().lower()
            level = COURSE_LEVEL_MAP.get(raw_level)
            if not level:
                continue
            duration = COURSERA_DURATION_HOURS.get(str(getattr(row, "duration", "") or "").strip().lower())
            if duration is None:
                continue
            raw_skills = str(getattr(row, "skills", "") or "")
            try:
                parsed = ast.literal_eval(raw_skills) if raw_skills.strip().startswith("{") else set()
                skills_text = " ".join(str(item) for item in parsed)
            except (ValueError, SyntaxError):
                skills_text = raw_skills
            mapped, title_skill_ids = _map_course_skills(title, skills_text, patterns, normalizer)
            # Keep courses whose title names a mapped skill or that explicitly list at least 3 mapped skills.
            if not mapped or (not title_skill_ids and len(mapped) < 3):
                continue
            partner = str(getattr(row, "partner", "") or "Coursera").strip() or "Coursera"
            candidates.append(
                {
                    "source": "Coursera",
                    "code_prefix": "KG-CR",
                    "title": title,
                    "provider": partner if partner.lower() != "coursera" else "Coursera",
                    "level": level,
                    "duration_hours": round(duration, 1),
                    "mapped": mapped,
                    "description": _clean_description("Skills: " + ", ".join(item["name"] for item in mapped)),
                    "rating": round(min(5.0, max(0.0, rating)), 2),
                    "reviews": reviews,
                    "url": "https://www.coursera.org/",
                }
            )

    # Deduplicate by title + provider.
    unique: dict[tuple[str, str], dict] = {}
    for item in candidates:
        key = (item["title"].lower(), item["provider"].lower())
        existing = unique.get(key)
        if existing is None or (item["rating"], item["reviews"]) > (existing["rating"], existing["reviews"]):
            unique[key] = item
    candidates = list(unique.values())
    candidates.sort(key=lambda item: (-item["rating"], -item["reviews"], item["title"]))

    selected: list[dict] = []
    selected_keys: set[tuple[str, str]] = set()

    def add_course(item: dict) -> bool:
        key = (item["title"].lower(), item["provider"].lower())
        if key in selected_keys or len(selected) >= max_courses:
            return False
        selected_keys.add(key)
        selected.append(item)
        return True

    # First pass: up to two highly rated courses per in-demand canonical skill.
    for skill_id in target_skill_ids:
        per_skill = 0
        for item in candidates:
            if per_skill >= 2 or len(selected) >= max_courses:
                break
            if any(mapped["skill_id"] == skill_id for mapped in item["mapped"]):
                if add_course(item):
                    per_skill += 1

    # Second pass: fill remaining slots with high-quality multi-skill courses.
    for item in candidates:
        if len(selected) >= max_courses:
            break
        if len(item["mapped"]) >= 2 and item["rating"] >= 4.6 and item["reviews"] >= 2000:
            add_course(item)

    # Sort final selection by provider then title for stable codes.
    selected.sort(key=lambda item: (item["source"], item["title"].lower()))
    provider_counters: Counter = Counter()
    rows: list[dict] = []
    for item in selected:
        provider_counters[item["code_prefix"]] += 1
        code = f"{item['code_prefix']}-{provider_counters[item['code_prefix']]:04d}"
        rows.append(
            {
                "course_id": code,
                "title": item["title"],
                "provider": item["provider"],
                "level": item["level"],
                "duration_hours": item["duration_hours"],
                "target_skills": "; ".join(mapped["name"] for mapped in item["mapped"]),
                "skill_tags": "; ".join(mapped["skill_id"] for mapped in item["mapped"]),
                "syllabus_keywords": "; ".join(_keywords(item["title"])),
                "description": item["description"],
                "rating": item["rating"],
                "url": item["url"],
                "_mapped_ids": [mapped["skill_id"] for mapped in item["mapped"]],
                "_source": item["source"],
            }
        )
    stats = {
        "candidates_considered": len(candidates),
        "selected_total": len(rows),
        "by_provider": dict(Counter(row["provider"] for row in rows)),
        "by_source": dict(Counter(row["_source"] for row in rows)),
        "distinct_skills_covered": len({skill_id for row in rows for skill_id in row["_mapped_ids"]}),
    }
    return rows, stats


def _target_skill_order(role_rows: list[dict[str, str]], normalizer: SkillNormalizer) -> list[str]:
    """All canonical skills used by bundled + Kaggle roles, most frequent first."""
    counts: Counter = Counter()
    for path in (DATA_DIR / "job_roles.csv",):
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                for field in ("required_skills", "preferred_skills"):
                    for part in str(row.get(field, "")).split(";"):
                        token = part.split(":")[0].strip()
                        if not token:
                            continue
                        skill_id, _method, _score = normalizer.normalize_name(token)
                        if skill_id:
                            counts[skill_id] += 2 if field == "required_skills" else 1
    for row in role_rows:
        for field in ("required_skills", "preferred_skills"):
            for part in str(row.get(field, "")).split(";"):
                token = part.split(":")[0].strip()
                if not token:
                    continue
                skill_id, _method, _score = normalizer.normalize_name(token)
                if skill_id:
                    counts[skill_id] += 2 if field == "required_skills" else 1
    for skill_id in normalizer.skills:
        counts.setdefault(skill_id, 0)
    return [skill_id for skill_id, _count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))]


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Map Kaggle Jobnity + course datasets into SkillLens data files.")
    parser.add_argument("--jobnity-dir", type=Path, default=None, help="Extracted Jobnity dataset directory.")
    parser.add_argument("--courses-dir", type=Path, default=None, help="Extracted Multi-Platform courses directory.")
    parser.add_argument("--out-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--max-courses", type=int, default=64)
    args = parser.parse_args()

    normalizer = SkillNormalizer()
    temp_root: Path | None = None
    try:
        if args.jobnity_dir is None:
            temp_root = Path(tempfile.mkdtemp(prefix="skilllens_kaggle_"))
            jobnity_dir = _download_and_extract(JOB_INTY_URL, temp_root / "jobnity")
        else:
            jobnity_dir = args.jobnity_dir
        if args.courses_dir is None:
            if temp_root is None:
                temp_root = Path(tempfile.mkdtemp(prefix="skilllens_kaggle_"))
            courses_dir = _download_and_extract(COURSES_URL, temp_root / "courses")
        else:
            courses_dir = args.courses_dir

        role_rows, role_log = map_roles(jobnity_dir, normalizer)
        target_skill_ids = _target_skill_order(role_rows, normalizer)
        course_rows, course_stats = collect_courses(courses_dir, normalizer, target_skill_ids, args.max_courses)

        out_dir = args.out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        _write_csv(
            out_dir / "kaggle_roles.csv",
            role_rows,
            ["role_id", "title", "department", "seniority_level", "required_skills", "preferred_skills", "summary"],
        )
        _write_csv(
            out_dir / "kaggle_courses.csv",
            course_rows,
            [
                "course_id", "title", "provider", "level", "duration_hours", "target_skills",
                "skill_tags", "syllabus_keywords", "description", "rating", "url",
            ],
        )

        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "sources": {
                "job_roles_and_skills": {
                    "name": "Jobnity IT Job Roles Skills Taxonomy Clean Resumes",
                    "url": "https://www.kaggle.com/datasets/simplynidhi/jobnity-it-job-roles-skills-taxonomy-clean-resumes",
                    "download_url": JOB_INTY_URL,
                },
                "courses": {
                    "name": "Multi-Platform Online Courses Dataset",
                    "url": "https://www.kaggle.com/datasets/everydaycodings/multi-platform-online-courses-dataset",
                    "download_url": COURSES_URL,
                    "used_files": ["Udemy.csv", "Coursera.csv"],
                },
            },
            "role_mapping": {
                "source_roles_selected": len(role_rows),
                "source_roles_available": 52,
                "mapped_roles": role_log,
            },
            "course_mapping": {
                **course_stats,
                "target_skill_order": target_skill_ids[:30],
                "level_mapping": {
                    "Udemy All Levels": "Intermediate",
                    "Udemy Expert": "Advanced",
                    "Coursera Mixed": "Intermediate",
                    "Duration buckets": COURSERA_DURATION_HOURS,
                },
            },
            "output_files": ["kaggle_roles.csv", "kaggle_courses.csv", "kaggle_mapping_report.json"],
        }
        (out_dir / "kaggle_mapping_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps({
            "roles_mapped": len(role_rows),
            "courses_mapped": len(course_rows),
            "distinct_course_skills": course_stats["distinct_skills_covered"],
            "by_provider": course_stats["by_provider"],
        }, indent=2))
    finally:
        if temp_root is not None:
            shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    main()
