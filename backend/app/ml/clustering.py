"""K-Means learner segmentation into interpretable skill & readiness archetypes.

K-Means does not compute skill gaps. Gaps come strictly from comparing an
employee profile with a role's weighted requirements in ``gap_engine.py``.
Clustering only groups profiles with similar domain strengths, experience, and
readiness so dashboards can describe peer cohorts and the recommender can use
peer signals.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from .gap_engine import GapEngine
from .normalizer import SkillNormalizer, category_to_domain

DOMAIN_SHORT = {
    "Backend": "Backend",
    "Frontend": "Frontend",
    "Cloud & DevOps": "Cloud",
    "Data & ML": "Data & ML",
    "Databases": "Databases",
    "Testing & QA": "QA",
    "Security": "Security",
}

EXPLANATION = (
    "K-Means groups employees by domain proficiency averages, verified skill count, "
    "experience, and target-role readiness. It never computes gaps; gaps come from "
    "comparing each employee profile against a role's weighted skill matrix."
)


def _skill_proficiency_map(skills: list[dict[str, Any]]) -> dict[str, float]:
    result: dict[str, float] = {}
    for skill in skills:
        skill_id = str(skill.get("skill_id") or "")
        if not skill_id:
            continue
        value = float(
            skill.get("verified_effective_proficiency")
            or skill.get("effective_proficiency")
            or skill.get("proficiency")
            or 0.0
        )
        result[skill_id] = max(result.get(skill_id, 0.0), value)
    return result


def build_profile_features(
    employee: dict[str, Any],
    roles_by_id: dict[int, dict[str, Any]],
    normalizer: SkillNormalizer,
    gap_engine: GapEngine,
    normalized_skills: list[dict[str, Any]] | None = None,
    verifications: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[float], dict[str, float], list[str]]:
    domains = list(normalizer.domains)
    feature_names = [f"domain::{domain}" for domain in domains] + [
        "total_skills",
        "years_experience",
        "role_readiness_pct",
    ]
    skills = normalized_skills
    if skills is None:
        skills = normalizer.normalize_raw_skills(employee.get("raw_skills", ""))["skills"]

    prof_map = _skill_proficiency_map(skills)
    domain_totals: dict[str, list[float]] = {domain: [] for domain in domains}
    for skill_id, proficiency in prof_map.items():
        domain = normalizer.skill_domain(skill_id)
        if domain not in domain_totals:
            domain_totals[domain] = []
        domain_totals[domain].append(proficiency)
    domain_features = [
        round(float(np.mean(domain_totals[domain])), 3) if domain_totals[domain] else 0.0
        for domain in domains
    ]

    readiness = 0.0
    target_role = roles_by_id.get(int(employee.get("target_role_id") or 0))
    if target_role is not None:
        try:
            gap = gap_engine.compute(
                employee,
                target_role,
                normalized_skills=skills,
                verifications=verifications,
            )
            readiness = float(gap.get("readiness_pct") or 0.0)
        except Exception:
            readiness = 0.0
    elif prof_map:
        readiness = round(float(np.mean(list(prof_map.values()))) / 5.0 * 100.0, 2)

    values = [
        *domain_features,
        float(len(prof_map)),
        float(employee.get("years_experience") or 0.0),
        round(readiness, 2),
    ]
    features = {name: round(float(value), 3) for name, value in zip(feature_names, values)}
    return [float(value) for value in values], features, feature_names


def _cluster_label(
    centroid_scaled: np.ndarray,
    raw_means: dict[str, float],
    feature_names: list[str],
    cluster_id: int,
) -> str:
    domain_names = [name for name in feature_names if name.startswith("domain::")]
    domain_rows: list[tuple[str, float, float]] = []
    for name in domain_names:
        domain = name.split("::", 1)[1]
        index = feature_names.index(name)
        domain_rows.append((domain, float(centroid_scaled[index]), raw_means.get(name, 0.0)))
    highs = sorted([row for row in domain_rows if row[1] > 0.15], key=lambda row: row[1], reverse=True)
    lows = sorted([row for row in domain_rows if row[1] < -0.15], key=lambda row: row[1])

    if highs:
        top_names = [DOMAIN_SHORT.get(row[0], row[0]) for row in highs[:2]]
        if len(top_names) == 2 and highs[0][1] > 0.55 and highs[1][1] > 0.55:
            label = f"{top_names[0]} + {top_names[1]} Specialist"
        else:
            label = f"{top_names[0]}-Heavy"
    else:
        label = "Balanced Generalist"

    if lows:
        weak = DOMAIN_SHORT.get(lows[0][0], lows[0][0])
        label = f"{label}, Weak on {weak}"
    elif highs and highs[0][1] < 0.75:
        label = f"{label}, Growing Breadth"
    elif not highs and not lows:
        label = "Balanced Generalist, Steady Profile"
    # Avoid identical labels for separate clusters.
    if cluster_id > 0 and not highs and not lows:
        label = f"{label} {cluster_id + 1}"
    return label


def cluster_employees(
    employees: list[dict[str, Any]],
    roles: list[dict[str, Any]],
    normalizer: SkillNormalizer,
    gap_engine: GapEngine | None = None,
    verifications_by_employee: dict[int, dict[str, dict[str, Any]]] | None = None,
    return_model: bool = False,
) -> Any:
    """Run K-Means with silhouette + elbow diagnostics and readable labels."""
    gap_engine = gap_engine or GapEngine(normalizer)
    roles_by_id = {int(role["id"]): role for role in roles if role.get("id") is not None}
    verifications_by_employee = verifications_by_employee or {}

    vectors: list[list[float]] = []
    feature_maps: list[dict[str, float]] = []
    feature_names: list[str] = []
    for employee in employees:
        vector, feature_map, names = build_profile_features(
            employee,
            roles_by_id,
            normalizer,
            gap_engine,
            verifications=verifications_by_employee.get(int(employee.get("id") or 0)),
        )
        vectors.append(vector)
        feature_maps.append(feature_map)
        feature_names = names

    n = len(employees)
    empty_payload = {
        "n_employees": 0,
        "k": 0,
        "silhouette_score": 0.0,
        "elbow": [],
        "clusters": [],
        "assignments": [],
        "feature_names": feature_names,
        "explanation": EXPLANATION,
    }
    if n == 0:
        return (empty_payload, None) if return_model else empty_payload

    matrix = np.asarray(vectors, dtype=float)
    scaler = StandardScaler()
    scaled = scaler.fit_transform(matrix) if n > 1 else np.zeros_like(matrix)

    max_k = min(6, n - 1)
    elbow: list[dict[str, float]] = []
    candidates: list[tuple[int, float, float, KMeans]] = []
    if n >= 3 and max_k >= 2:
        for k in range(2, max_k + 1):
            model = KMeans(n_clusters=k, random_state=42, n_init=10)
            labels = model.fit_predict(scaled)
            inertia = float(model.inertia_)
            unique_labels = set(int(label) for label in labels)
            if len(unique_labels) > 1 and len(unique_labels) < n:
                silhouette = float(silhouette_score(scaled, labels))
            else:
                silhouette = 0.0
            elbow.append({"k": k, "inertia": round(inertia, 4), "silhouette": round(silhouette, 4)})
            candidates.append((k, silhouette, inertia, model))
        best = max(candidates, key=lambda item: (item[1], -item[0]))
        best_k, best_silhouette, _best_inertia, best_model = best
        best_labels = best_model.labels_
    else:
        best_k = 1 if n == 1 else 2
        best_silhouette = 0.0
        best_model = KMeans(n_clusters=min(best_k, n), random_state=42, n_init=10)
        best_labels = best_model.fit_predict(scaled)
        best_k = len(set(int(label) for label in best_labels))

    centroids_scaled = best_model.cluster_centers_
    assignments: list[dict[str, Any]] = []
    clusters_map: dict[int, dict[str, Any]] = {}
    for idx, employee in enumerate(employees):
        cluster_id = int(best_labels[idx])
        clusters_map.setdefault(
            cluster_id,
            {
                "cluster_id": cluster_id,
                "members": [],
                "raw_vectors": [],
            },
        )
        clusters_map[cluster_id]["members"].append(employee)
        clusters_map[cluster_id]["raw_vectors"].append(matrix[idx])

    labels_by_cluster: dict[int, str] = {}
    clusters: list[dict[str, Any]] = []
    for cluster_id in sorted(clusters_map):
        info = clusters_map[cluster_id]
        raw_mean_vector = np.mean(np.asarray(info["raw_vectors"]), axis=0)
        raw_means = {
            name: round(float(value), 3) for name, value in zip(feature_names, raw_mean_vector)
        }
        if cluster_id < len(centroids_scaled):
            label = _cluster_label(
                centroids_scaled[cluster_id], raw_means, feature_names, cluster_id
            )
        else:
            label = "Balanced Generalist"
        labels_by_cluster[cluster_id] = label
        domain_rows = {
            name.split("::", 1)[1]: raw_means[name]
            for name in feature_names
            if name.startswith("domain::")
        }
        top_domains = sorted(domain_rows.items(), key=lambda pair: pair[1], reverse=True)[:3]
        clusters.append(
            {
                "cluster_id": cluster_id,
                "label": label,
                "size": len(info["members"]),
                "centroid_profile": raw_means,
                "top_domains": [{"domain": name, "avg_proficiency": value} for name, value in top_domains if value > 0],
            }
        )

    for idx, employee in enumerate(employees):
        cluster_id = int(best_labels[idx])
        readiness = feature_maps[idx].get("role_readiness_pct", 0.0)
        assignments.append(
            {
                "employee_id": int(employee.get("id") or 0),
                "employee_code": str(employee.get("code") or ""),
                "employee_name": str(employee.get("name") or ""),
                "cluster_id": cluster_id,
                "cluster_label": labels_by_cluster.get(cluster_id, "Unassigned"),
                "readiness_pct": round(float(readiness), 2),
                "features": feature_maps[idx],
            }
        )

    payload = {
        "n_employees": n,
        "k": int(best_k),
        "silhouette_score": round(float(best_silhouette), 4),
        "elbow": elbow,
        "clusters": clusters,
        "assignments": assignments,
        "feature_names": feature_names,
        "explanation": EXPLANATION,
    }
    if return_model:
        bundle = {
            "scaler": scaler,
            "kmeans": best_model,
            "feature_names": feature_names,
            "labels_by_cluster": labels_by_cluster,
        }
        return payload, bundle
    return payload


def nearest_cluster_label(feature_map: dict[str, float], bundle: dict[str, Any] | None) -> str:
    """Assign a custom/simulated profile to the nearest fitted cluster."""
    if not bundle:
        return "Unassigned"
    feature_names: list[str] = bundle["feature_names"]
    scaler: StandardScaler = bundle["scaler"]
    kmeans: KMeans = bundle["kmeans"]
    vector = np.asarray([[float(feature_map.get(name, 0.0)) for name in feature_names]], dtype=float)
    transformed = scaler.transform(vector)
    cluster_id = int(kmeans.predict(transformed)[0])
    return str(bundle["labels_by_cluster"].get(cluster_id, "Unassigned"))


def domain_average_from_skills(
    skills: list[dict[str, Any]], normalizer: SkillNormalizer
) -> dict[str, float]:
    domains = list(normalizer.domains)
    buckets: dict[str, list[float]] = {domain: [] for domain in domains}
    for skill in skills:
        skill_id = str(skill.get("skill_id") or "")
        if not skill_id:
            continue
        domain = normalizer.skill_domain(skill_id)
        if domain not in buckets:
            domain = category_to_domain(skill.get("category"))
            buckets.setdefault(domain, [])
        buckets[domain].append(float(skill.get("proficiency") or 0.0))
    return {domain: round(float(np.mean(values)), 3) if values else 0.0 for domain, values in buckets.items()}
