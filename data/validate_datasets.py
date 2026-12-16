"""Validate bundled CSV and JSON datasets without third-party dependencies.

Usage (from the project root):
    python data/validate_datasets.py
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent
CATEGORIES = {
    "Programming",
    "Backend & APIs",
    "Frontend & UI",
    "Data & ML",
    "Cloud & DevOps",
    "Databases",
    "Testing & QA",
    "Security",
}
ROLE_LEVELS = {"Junior", "Mid-Level", "Senior", "Lead"}
COURSE_LEVELS = {"Beginner", "Intermediate", "Advanced"}


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(text).lower())).strip()


def read_csv(name: str) -> tuple[list[str], list[dict[str, str]]]:
    path = DATA_DIR / name
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = [header.strip() for header in (reader.fieldnames or [])]
        rows = [
            {(key or "").strip(): (value or "").strip() for key, value in row.items()}
            for row in reader
        ]
    return headers, rows


def split_list(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[;|]", value or "") if part.strip()]


def load_taxonomy(errors: list[str]) -> tuple[dict[str, dict], dict[str, str]]:
    path = DATA_DIR / "skill_taxonomy.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"skill_taxonomy.json: cannot read file ({exc})")
        return {}, {}

    if set(payload.get("categories", [])) != CATEGORIES:
        errors.append("skill_taxonomy.json: categories do not match the expected eight categories")

    domains = set(payload.get("domains", []))
    if len(domains) < 7:
        errors.append("skill_taxonomy.json: expected occupational domain tags")

    by_id: dict[str, dict] = {}
    alias_lookup: dict[str, str] = {}
    for skill in payload.get("skills", []):
        skill_id = skill.get("id", "")
        if not skill_id or skill_id in by_id:
            errors.append(f"skill_taxonomy.json: missing or duplicate skill id '{skill_id}'")
            continue
        if skill.get("category") not in CATEGORIES:
            errors.append(f"skill_taxonomy.json: skill '{skill_id}' has invalid category")
        if domains and skill.get("domain") not in domains:
            errors.append(f"skill_taxonomy.json: skill '{skill_id}' has invalid domain")
        by_id[skill_id] = skill
        for label in [skill.get("name", ""), *skill.get("aliases", [])]:
            key = clean(label)
            if not key:
                errors.append(f"skill_taxonomy.json: empty alias for '{skill_id}'")
                continue
            if key in alias_lookup and alias_lookup[key] != skill_id:
                errors.append(
                    f"skill_taxonomy.json: alias '{label}' maps to both "
                    f"'{alias_lookup[key]}' and '{skill_id}'"
                )
            alias_lookup[key] = skill_id
    for skill_id, skill in by_id.items():
        for prereq in skill.get("prerequisite_skill_ids", []):
            if prereq not in by_id:
                errors.append(f"skill_taxonomy.json: skill '{skill_id}' has unknown prerequisite '{prereq}'")
            if prereq == skill_id:
                errors.append(f"skill_taxonomy.json: skill '{skill_id}' lists itself as prerequisite")
    return by_id, alias_lookup


def validate_required_header(name: str, headers: list[str], required: set[str], errors: list[str]) -> None:
    missing = sorted(required - set(headers))
    if missing:
        errors.append(f"{name}: missing required columns: {', '.join(missing)}")


def check_unique(name: str, rows: list[dict[str, str]], key: str, errors: list[str]) -> None:
    counts = Counter(row.get(key, "") for row in rows)
    for value, count in counts.items():
        if count > 1:
            errors.append(f"{name}: duplicate {key} '{value}' appears {count} times")


def parse_required_skills(raw: str, alias_lookup: dict[str, str], label: str, errors: list[str]) -> None:
    parts = split_list(raw)
    if not parts:
        errors.append(f"{label}: required_skills is empty")
    for part in parts:
        bits = [bit.strip() for bit in part.split(":")]
        if len(bits) != 3:
            errors.append(f"{label}: '{part}' must use Skill:weight:target format")
            continue
        skill_name, weight, target = bits
        if clean(skill_name) not in alias_lookup:
            errors.append(f"{label}: unknown required skill '{skill_name}'")
        if not weight.isdigit() or not 1 <= int(weight) <= 5:
            errors.append(f"{label}: weight for '{skill_name}' must be 1-5")
        if not target.isdigit() or not 1 <= int(target) <= 5:
            errors.append(f"{label}: target proficiency for '{skill_name}' must be 1-5")


def main() -> int:
    errors: list[str] = []
    by_id, alias_lookup = load_taxonomy(errors)
    print(f"Taxonomy: {len(by_id)} canonical skills and {len(alias_lookup)} lookup labels")

    role_headers, roles = read_csv("job_roles.csv")
    validate_required_header(
        "job_roles.csv",
        role_headers,
        {"role_id", "title", "department", "seniority_level", "required_skills", "preferred_skills", "summary"},
        errors,
    )
    check_unique("job_roles.csv", roles, "role_id", errors)
    role_codes: set[str] = set()
    for index, row in enumerate(roles, start=2):
        label = f"job_roles.csv line {index}"
        role_codes.add(row.get("role_id", ""))
        for field in ("role_id", "title", "department", "seniority_level", "required_skills", "summary"):
            if not row.get(field):
                errors.append(f"{label}: missing value for '{field}'")
        if row.get("seniority_level") and row["seniority_level"] not in ROLE_LEVELS:
            errors.append(f"{label}: invalid seniority_level '{row['seniority_level']}'")
        parse_required_skills(row.get("required_skills", ""), alias_lookup, label, errors)
        for skill_name in split_list(row.get("preferred_skills", "")):
            if clean(skill_name) not in alias_lookup:
                errors.append(f"{label}: unknown preferred skill '{skill_name}'")

    kaggle_role_headers, kaggle_roles = [], []
    if (DATA_DIR / "kaggle_roles.csv").exists():
        kaggle_role_headers, kaggle_roles = read_csv("kaggle_roles.csv")
        validate_required_header(
            "kaggle_roles.csv",
            kaggle_role_headers,
            {"role_id", "title", "department", "seniority_level", "required_skills", "preferred_skills", "summary"},
            errors,
        )
        kaggle_role_codes = {row.get("role_id", "") for row in kaggle_roles}
        for code in sorted(kaggle_role_codes & role_codes):
            errors.append(f"kaggle_roles.csv: role_id '{code}' duplicates job_roles.csv")
        check_unique("kaggle_roles.csv", kaggle_roles, "role_id", errors)
        for index, row in enumerate(kaggle_roles, start=2):
            label = f"kaggle_roles.csv line {index}"
            role_codes.add(row.get("role_id", ""))
            for field in ("role_id", "title", "department", "seniority_level", "required_skills", "summary"):
                if not row.get(field):
                    errors.append(f"{label}: missing value for '{field}'")
            if row.get("seniority_level") and row["seniority_level"] not in ROLE_LEVELS:
                errors.append(f"{label}: invalid seniority_level '{row['seniority_level']}'")
            parse_required_skills(row.get("required_skills", ""), alias_lookup, label, errors)
            for skill_name in split_list(row.get("preferred_skills", "")):
                if clean(skill_name) not in alias_lookup:
                    errors.append(f"{label}: unknown preferred skill '{skill_name}'")

    employee_headers, employees = read_csv("employees.csv")
    validate_required_header(
        "employees.csv",
        employee_headers,
        {
            "employee_id",
            "name",
            "email",
            "current_role",
            "department",
            "years_experience",
            "qualifications",
            "raw_skills",
            "target_role",
        },
        errors,
    )
    check_unique("employees.csv", employees, "employee_id", errors)
    check_unique("employees.csv", employees, "email", errors)
    email_pattern = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    for index, row in enumerate(employees, start=2):
        label = f"employees.csv line {index}"
        for field in ("employee_id", "name", "email", "current_role", "years_experience", "qualifications", "raw_skills"):
            if not row.get(field):
                errors.append(f"{label}: missing value for '{field}'")
        if row.get("email") and not email_pattern.match(row["email"]):
            errors.append(f"{label}: invalid email '{row['email']}'")
        try:
            years = float(row.get("years_experience", "0"))
            if years < 0 or years > 60:
                errors.append(f"{label}: years_experience must be 0-60")
        except ValueError:
            errors.append(f"{label}: years_experience is not numeric")
        if row.get("target_role") and row["target_role"] not in role_codes:
            errors.append(f"{label}: unknown target_role '{row['target_role']}'")
        for part in split_list(row.get("raw_skills", "")):
            skill_name = part.split(":", 1)[0].strip()
            if clean(skill_name) not in alias_lookup:
                errors.append(f"{label}: raw skill '{skill_name}' is not in the taxonomy aliases")

    course_headers, courses = read_csv("courses.csv")
    required_course_columns = {
        "course_id",
        "title",
        "provider",
        "level",
        "duration_hours",
        "target_skills",
        "skill_tags",
        "syllabus_keywords",
        "description",
        "rating",
    }
    validate_required_header("courses.csv", course_headers, required_course_columns, errors)
    check_unique("courses.csv", courses, "course_id", errors)

    kaggle_courses: list[dict[str, str]] = []
    if (DATA_DIR / "kaggle_courses.csv").exists():
        kaggle_course_headers, kaggle_courses = read_csv("kaggle_courses.csv")
        validate_required_header(
            "kaggle_courses.csv", kaggle_course_headers, required_course_columns, errors
        )
        check_unique("kaggle_courses.csv", kaggle_courses, "course_id", errors)
        curated_course_ids = {row.get("course_id", "") for row in courses}
        for code in sorted(curated_course_ids & {row.get("course_id", "") for row in kaggle_courses}):
            errors.append(f"kaggle_courses.csv: course_id '{code}' duplicates courses.csv")

    covered_skills: set[str] = set()
    for source_name, source_rows in (
        ("courses.csv", courses),
        ("kaggle_courses.csv", kaggle_courses),
    ):
        for index, row in enumerate(source_rows, start=2):
            label = f"{source_name} line {index}"
            for field in ("course_id", "title", "provider", "level", "duration_hours", "target_skills", "description"):
                if not row.get(field):
                    errors.append(f"{label}: missing value for '{field}'")
            if row.get("level") and row["level"] not in COURSE_LEVELS:
                errors.append(f"{label}: invalid level '{row['level']}'")
            try:
                if float(row.get("duration_hours", "0")) <= 0:
                    errors.append(f"{label}: duration_hours must be positive")
            except ValueError:
                errors.append(f"{label}: duration_hours is not numeric")
            try:
                rating = float(row.get("rating", "0"))
                if not 0 <= rating <= 5:
                    errors.append(f"{label}: rating must be 0-5")
            except ValueError:
                errors.append(f"{label}: rating is not numeric")
            targets = split_list(row.get("target_skills", ""))
            if not targets:
                errors.append(f"{label}: target_skills is empty")
            for skill_name in targets:
                skill_id = alias_lookup.get(clean(skill_name))
                if not skill_id:
                    errors.append(f"{label}: unknown target skill '{skill_name}'")
                else:
                    covered_skills.add(skill_id)
    all_courses = [*courses, *kaggle_courses]

    interaction_count = 0
    known_employee_ids = {row.get("employee_id") for row in employees}
    known_course_ids = {row.get("course_id") for row in all_courses}
    if (DATA_DIR / "course_interactions.csv").exists():
        interaction_headers, interactions = read_csv("course_interactions.csv")
        validate_required_header(
            "course_interactions.csv",
            interaction_headers,
            {"employee_code", "course_code", "status", "rating"},
            errors,
        )
        seen_pairs: set[tuple[str, str]] = set()
        interaction_count = len(interactions)
        for index, row in enumerate(interactions, start=2):
            label = f"course_interactions.csv line {index}"
            employee_code = row.get("employee_code", "")
            course_code = row.get("course_code", "")
            if employee_code not in known_employee_ids:
                errors.append(f"{label}: unknown employee_code '{employee_code}'")
            if course_code not in known_course_ids:
                errors.append(f"{label}: unknown course_code '{course_code}'")
            if row.get("status") not in {"enrolled", "completed"}:
                errors.append(f"{label}: invalid status '{row.get('status')}'")
            rating_text = row.get("rating", "").strip()
            if rating_text:
                try:
                    rating_value = float(rating_text)
                    if not 1 <= rating_value <= 5:
                        errors.append(f"{label}: rating must be 1-5")
                except ValueError:
                    errors.append(f"{label}: rating is not numeric")
            pair = (employee_code, course_code)
            if pair in seen_pairs:
                errors.append(f"{label}: duplicate interaction for {employee_code} / {course_code}")
            seen_pairs.add(pair)
        if interaction_count < 60:
            errors.append(f"course_interactions.csv: expected at least 60 interactions, found {interaction_count}")

    uncovered = sorted(set(by_id) - covered_skills)
    if uncovered:
        errors.append(f"courses.csv: no course covers canonical skills: {', '.join(uncovered)}")

    try:
        benchmark = json.loads((DATA_DIR / "evaluation_cases.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"evaluation_cases.json: cannot read file ({exc})")
        benchmark = {}
    employee_ids = {row.get("employee_id") for row in employees}
    course_ids = {row.get("course_id") for row in all_courses}
    for index, case in enumerate(benchmark.get("cases", []), start=1):
        label = f"evaluation_cases.json case {index}"
        if case.get("employee_id") not in employee_ids:
            errors.append(f"{label}: unknown employee_id '{case.get('employee_id')}'")
        if case.get("target_role") not in role_codes:
            errors.append(f"{label}: unknown target_role '{case.get('target_role')}'")
        relevant = case.get("relevant_courses", [])
        if not relevant:
            errors.append(f"{label}: relevant_courses is empty")
        for course_id in relevant:
            if course_id not in course_ids:
                errors.append(f"{label}: unknown relevant course '{course_id}'")

    print(
        f"Rows: {len(roles)} curated + {len(kaggle_roles)} Kaggle roles, "
        f"{len(employees)} employees, {len(courses)} curated + {len(kaggle_courses)} Kaggle courses, "
        f"{interaction_count} peer interactions, "
        f"{len(benchmark.get('cases', []))} benchmark cases"
    )
    print(f"Course coverage: {len(covered_skills)}/{len(by_id)} canonical skills have at least one course")
    if errors:
        print(f"\nFAILED with {len(errors)} error(s):")
        for error in errors:
            print(f"  - {error}")
        return 1
    print("\nOK: all datasets passed validation.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
