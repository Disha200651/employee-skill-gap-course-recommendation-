from __future__ import annotations

import pytest

from app.ml.evaluator import (
    evaluate_bundled_data,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)


def test_precision_recall_and_reciprocal_rank_hand_computed() -> None:
    recommended = ["A", "B", "C", "D", "E"]
    relevant = ["B", "D"]

    assert precision_at_k(recommended, relevant, 3) == pytest.approx(1 / 3, abs=1e-4)
    assert precision_at_k(recommended, relevant, 5) == pytest.approx(2 / 5, abs=1e-4)
    assert recall_at_k(recommended, relevant, 3) == pytest.approx(1 / 2, abs=1e-4)
    assert recall_at_k(recommended, relevant, 5) == pytest.approx(1.0, abs=1e-4)
    assert reciprocal_rank(recommended, relevant) == 0.5


def test_metrics_with_no_hits_and_edge_cases() -> None:
    assert precision_at_k(["X", "Y"], ["A"], 2) == 0.0
    assert recall_at_k(["X", "Y"], ["A"], 2) == 0.0
    assert reciprocal_rank(["X", "Y"], ["A"]) == 0.0
    assert precision_at_k([], ["A"], 3) == 0.0
    assert recall_at_k(["A"], [], 3) == 0.0
    assert precision_at_k(["A"], ["A"], 0) == 0.0
    assert reciprocal_rank(["A", "B"], ["B", "A"]) == 1.0
    assert reciprocal_rank(["X", "B"], ["B"]) == 0.5


def test_recall_at_k_uses_min_of_k_and_relevant_count() -> None:
    # One relevant course exists; finding it in the top 5 gives full recall.
    assert recall_at_k(["X", "A"], ["A"], 5) == 1.0
    assert precision_at_k(["X", "A"], ["A"], 5) == pytest.approx(0.2)


def test_bundled_benchmark_metrics_are_real_and_strong() -> None:
    result = evaluate_bundled_data()
    assert result["cases_count"] == 11
    for key in ("precision_at_3", "precision_at_5", "recall_at_3", "recall_at_5", "mrr"):
        assert 0.0 <= result[key] <= 1.0, key

    assert result["precision_at_3"] >= 0.7
    assert result["precision_at_5"] >= 0.5
    assert result["recall_at_5"] >= 0.7
    assert result["mrr"] >= 0.8

    for case in result["cases"]:
        assert len(case["recommended_courses"]) <= 5
        assert len(case["recommended_courses"]) == len(set(case["recommended_courses"]))
        assert case["reciprocal_rank"] == 1.0
        assert case["hits_at_5"] == len(set(case["recommended_courses"]) & set(case["relevant_courses"]))
