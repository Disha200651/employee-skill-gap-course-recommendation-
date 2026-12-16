"""Benchmark evaluation: Precision@K, Recall@K, and Mean Reciprocal Rank.

Run from the backend folder against the bundled data files:
    python -m app.ml.evaluator
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from ..config import DATA_DIR
from .gap_engine import GapEngine
from .normalizer import SkillNormalizer
from .recommender import CourseRecommender

DEFAULT_K_VALUES = (3, 5)


def precision_at_k(recommended: list[str], relevant: list[str], k: int) -> float:
    if k <= 0:
        return 0.0
    top = recommended[:k]
    relevant_set = set(relevant)
    hits = sum(1 for code in top if code in relevant_set)
    return round(hits / k, 4)


def recall_at_k(recommended: list[str], relevant: list[str], k: int) -> float:
    relevant_set = set(relevant)
    if not relevant_set or k <= 0:
        return 0.0
    top = recommended[:k]
    hits = sum(1 for code in top if code in relevant_set)
    return round(hits / min(k, len(relevant_set)), 4)


def reciprocal_rank(recommended: list[str], relevant: list[str]) -> float:
    relevant_set = set(relevant)
    for index, code in enumerate(recommended, start=1):
        if code in relevant_set:
            return round(1.0 / index, 4)
    return 0.0


def ndcg_at_k(recommended: list[str], relevant: list[str], k: int) -> float:
    """Binary relevance NDCG@K."""
    if k <= 0:
        return 0.0
    relevant_set = set(relevant)
    if not relevant_set:
        return 0.0
    top = recommended[:k]
    dcg = 0.0
    for index, code in enumerate(top):
        if code in relevant_set:
            dcg += 1.0 / np.log2(index + 2)
    ideal_hits = min(k, len(relevant_set))
    idcg = sum(1.0 / np.log2(index + 2) for index in range(ideal_hits))
    if idcg <= 0:
        return 0.0
    return round(float(min(dcg / idcg, 1.0)), 4)


def _split_fields(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [part.strip() for part in str(value).split(";") if part.strip()]


def normalize_employee_record(employee: dict[str, Any], normalizer: SkillNormalizer) -> dict[str, Any]:
    record = dict(employee)
    if not record.get("code"):
        record["code"] = record.get("employee_id") or record.get("employee_code")
    if not record.get("normalized_skills"):
        parsed = normalizer.normalize_raw_skills(record.get("raw_skills", ""))
        record["normalized_skills"] = parsed["skills"]
        record["unmatched_skills"] = parsed["unmatched_skills"]
    return record


def normalize_role_record(role: dict[str, Any], normalizer: SkillNormalizer) -> dict[str, Any]:
    record = dict(role)
    if not record.get("code"):
        record["code"] = record.get("role_id")
    raw_required = record.get("required_skills") or []
    required: list[dict[str, Any]] = []

    if isinstance(raw_required, str):
        parsed_items: list[Any] = []
        for part in _split_fields(raw_required):
            bits = [bit.strip() for bit in part.split(":")]
            if len(bits) < 3:
                continue
            parsed_items.append({"skill": bits[0], "weight": bits[1], "target_proficiency": bits[2]})
        raw_required = parsed_items

    for item in raw_required:
        if isinstance(item, str):
            parsed_name, parsed_weight, parsed_target = item, 3, 3
            bits = [bit.strip() for bit in item.split(":")]
            if len(bits) >= 3:
                parsed_name, parsed_weight, parsed_target = bits[0], bits[1], bits[2]
            item = {"skill": parsed_name, "weight": parsed_weight, "target_proficiency": parsed_target}
        if not isinstance(item, dict):
            continue
        skill_id = item.get("skill_id")
        if not skill_id:
            skill_id, _method, _score = normalizer.normalize_name(item.get("skill") or item.get("name") or "")
        if not skill_id or skill_id not in normalizer.skills:
            continue
        skill = normalizer.get_skill(skill_id)
        try:
            weight = int(float(item.get("weight", 3)))
            target = float(item.get("target_proficiency", 3))
        except (TypeError, ValueError):
            continue
        required.append(
            {
                "skill_id": skill_id,
                "name": skill["name"],
                "category": skill["category"],
                "weight": max(1, min(weight, 5)),
                "target_proficiency": round(target, 2),
            }
        )
    record["required_skills"] = required

    preferred: list[dict[str, Any]] = []
    for item in record.get("preferred_skills") or []:
        if isinstance(item, str):
            item = {"name": item}
        if not isinstance(item, dict):
            continue
        skill_id = item.get("skill_id")
        if not skill_id:
            skill_id, _method, _score = normalizer.normalize_name(item.get("name") or item.get("skill") or "")
        if not skill_id or skill_id not in normalizer.skills:
            continue
        skill = normalizer.get_skill(skill_id)
        preferred.append({"skill_id": skill_id, "name": skill["name"], "category": skill["category"]})
    record["preferred_skills"] = preferred
    return record


def normalize_course_record(course: dict[str, Any], normalizer: SkillNormalizer) -> dict[str, Any]:
    record = dict(course)
    if not record.get("code"):
        record["code"] = record.get("course_id")
    raw_targets = record.get("target_skills") or []
    if isinstance(raw_targets, str):
        raw_targets = _split_fields(raw_targets)
    targets, _unmatched = normalizer.normalize_skill_names(raw_targets)
    record["target_skills"] = [item["name"] for item in targets]
    return record


def _aggregate_model_metrics(
    rows: list[dict[str, Any]], k_values: tuple[int, ...]
) -> dict[str, Any]:
    if not rows:
        metrics: dict[str, Any] = {"cases_count": 0, "mrr": 0.0}
        for k in k_values:
            metrics[f"precision_at_{k}"] = 0.0
            metrics[f"recall_at_{k}"] = 0.0
            metrics[f"ndcg_at_{k}"] = 0.0
        return metrics
    count = len(rows)
    metrics = {"cases_count": count, "mrr": round(sum(row["reciprocal_rank"] for row in rows) / count, 4)}
    for k in k_values:
        metrics[f"precision_at_{k}"] = round(sum(row[f"precision_at_{k}"] for row in rows) / count, 4)
        metrics[f"recall_at_{k}"] = round(sum(row[f"recall_at_{k}"] for row in rows) / count, 4)
        metrics[f"ndcg_at_{k}"] = round(sum(row[f"ndcg_at_{k}"] for row in rows) / count, 4)
    return metrics


def _popularity_ranking(
    course_records: list[dict[str, Any]], interactions: list[dict[str, Any]] | None, max_k: int
) -> list[str]:
    counts: dict[str, int] = {}
    for record in interactions or []:
        code = str(record.get("course_code") or record.get("code") or "")
        if code:
            counts[code] = counts.get(code, 0) + 1
    ranked = sorted(
        course_records,
        key=lambda course: (
            -counts.get(str(course.get("code") or ""), 0),
            -float(course.get("rating") or 0.0),
            str(course.get("code") or ""),
        ),
    )
    return [str(course.get("code") or "") for course in ranked[:max_k]]


def _case_row_metrics(
    recommended_codes: list[str], relevant_codes: list[str], k_values: tuple[int, ...]
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "recommended_courses": recommended_codes,
        "reciprocal_rank": reciprocal_rank(recommended_codes, relevant_codes),
    }
    for k in k_values:
        hits = len(set(recommended_codes[:k]) & set(relevant_codes))
        row[f"hits_at_{k}"] = hits
        row[f"precision_at_{k}"] = precision_at_k(recommended_codes, relevant_codes, k)
        row[f"recall_at_{k}"] = recall_at_k(recommended_codes, relevant_codes, k)
        row[f"ndcg_at_{k}"] = ndcg_at_k(recommended_codes, relevant_codes, k)
    return row


def run_benchmark(
    employees: list[dict[str, Any]],
    roles: list[dict[str, Any]],
    courses: list[dict[str, Any]],
    cases: list[dict[str, Any]],
    normalizer: SkillNormalizer | None = None,
    k_values: tuple[int, ...] = DEFAULT_K_VALUES,
    benchmark_version: str = "1.0",
    interactions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate Hybrid, Content-Only, and Most-Popular recommender variants."""
    normalizer = normalizer or SkillNormalizer()
    gap_engine = GapEngine(normalizer)
    recommender = CourseRecommender(normalizer)
    max_k = max(k_values)

    employee_index: dict[str, dict[str, Any]] = {}
    for raw in employees:
        code = str(raw.get("code") or raw.get("employee_code") or raw.get("employee_id") or "")
        if code:
            employee_index[code] = normalize_employee_record(raw, normalizer)

    role_index: dict[str, dict[str, Any]] = {}
    for raw in roles:
        code = str(raw.get("code") or raw.get("role_id") or "")
        if code:
            role_index[code] = normalize_role_record(raw, normalizer)

    course_records = [normalize_course_record(course, normalizer) for course in courses]
    course_records = [course for course in course_records if course.get("target_skills")]
    popular_codes = _popularity_ranking(course_records, interactions, max_k)

    case_results: list[dict[str, Any]] = []
    hybrid_rows: list[dict[str, Any]] = []
    content_rows: list[dict[str, Any]] = []
    popular_rows: list[dict[str, Any]] = []

    for case in cases:
        employee_code = str(case.get("employee_id") or case.get("employee_code") or "")
        role_code = str(case.get("target_role") or case.get("target_role_code") or "")
        if employee_code not in employee_index:
            raise ValueError(f"Benchmark case references unknown employee '{employee_code}'")
        if role_code not in role_index:
            raise ValueError(f"Benchmark case references unknown role '{role_code}'")

        employee = employee_index[employee_code]
        role = role_index[role_code]
        gap = gap_engine.compute(employee, role)
        relevant_codes = [str(code) for code in case.get("relevant_courses", [])]

        hybrid_recs = recommender.recommend(
            employee, role, gap, top_k=max_k, courses=course_records, interactions=interactions
        )
        content_recs = recommender.recommend(
            employee, role, gap, top_k=max_k, courses=course_records, interactions=None
        )
        hybrid_codes = [str(item["code"]) for item in hybrid_recs]
        content_codes = [str(item["code"]) for item in content_recs]

        hybrid_metrics = _case_row_metrics(hybrid_codes, relevant_codes, k_values)
        content_metrics = _case_row_metrics(content_codes, relevant_codes, k_values)
        popular_metrics = _case_row_metrics(popular_codes, relevant_codes, k_values)
        hybrid_rows.append(hybrid_metrics)
        content_rows.append(content_metrics)
        popular_rows.append(popular_metrics)

        row: dict[str, Any] = {
            "employee_id": employee_code,
            "employee_name": employee.get("name", ""),
            "target_role": role_code,
            "target_role_title": role.get("title", ""),
            "relevant_courses": relevant_codes,
            "recommended_courses": hybrid_codes,
            "readiness_pct": gap["readiness_pct"],
            "gap_count": gap["stats"]["gap_count"],
            "reciprocal_rank": hybrid_metrics["reciprocal_rank"],
            "content_only_courses": content_codes,
        }
        for k in k_values:
            row[f"hits_at_{k}"] = hybrid_metrics[f"hits_at_{k}"]
            row[f"precision_at_{k}"] = hybrid_metrics[f"precision_at_{k}"]
            row[f"recall_at_{k}"] = hybrid_metrics[f"recall_at_{k}"]
            row[f"ndcg_at_{k}"] = hybrid_metrics[f"ndcg_at_{k}"]
        case_results.append(row)

    hybrid_aggregate = _aggregate_model_metrics(hybrid_rows, k_values)
    content_aggregate = _aggregate_model_metrics(content_rows, k_values)
    popular_aggregate = _aggregate_model_metrics(popular_rows, k_values)

    aggregate: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "benchmark_version": benchmark_version,
        "k_values": list(k_values),
        "cases_count": len(case_results),
        "mrr": hybrid_aggregate["mrr"],
        "ndcg_at_5": hybrid_aggregate.get("ndcg_at_5", 0.0),
        "comparison": {
            "hybrid": hybrid_aggregate,
            "content_only": content_aggregate,
            "most_popular": popular_aggregate,
        },
        "cases": case_results,
    }
    for k in k_values:
        aggregate[f"precision_at_{k}"] = hybrid_aggregate[f"precision_at_{k}"]
        aggregate[f"recall_at_{k}"] = hybrid_aggregate[f"recall_at_{k}"]
        aggregate[f"ndcg_at_{k}"] = hybrid_aggregate[f"ndcg_at_{k}"]
    return aggregate


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return [
            {(key or "").strip(): (value or "").strip() for key, value in row.items()}
            for row in reader
        ]


def evaluate_bundled_data(data_dir: Path | None = None) -> dict[str, Any]:
    """Load bundled CSV/JSON files and run the benchmark without a database."""
    data_dir = Path(data_dir) if data_dir else DATA_DIR
    normalizer = SkillNormalizer(data_dir / "skill_taxonomy.json")
    employees = _read_csv(data_dir / "employees.csv")
    roles = _read_csv(data_dir / "job_roles.csv")
    courses = _read_csv(data_dir / "courses.csv")
    # Include Kaggle-mapped catalog rows when present, matching the seeded database.
    for extra_name, bucket in (("kaggle_roles.csv", roles), ("kaggle_courses.csv", courses)):
        extra_path = data_dir / extra_name
        if extra_path.exists():
            bucket.extend(_read_csv(extra_path))
    interactions: list[dict[str, Any]] = []
    interactions_path = data_dir / "course_interactions.csv"
    if interactions_path.exists():
        interactions = _read_csv(interactions_path)
    payload = json.loads((data_dir / "evaluation_cases.json").read_text(encoding="utf-8"))
    return run_benchmark(
        employees=employees,
        roles=roles,
        courses=courses,
        cases=payload.get("cases", []),
        normalizer=normalizer,
        benchmark_version=str(payload.get("benchmark_version", "1.0")),
        interactions=interactions,
    )


def main() -> None:
    result = evaluate_bundled_data()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
