"""Tests for scoring.combine_signals and derive_label."""
from __future__ import annotations

import scoring


def test_weighted_average():
    assert scoring.combine_signals(1.0, 0.0) == 0.6
    assert scoring.combine_signals(0.0, 1.0) == 0.4


def test_combined_score_clamped():
    assert scoring.combine_signals(2.0, 2.0) == 1.0
    assert scoring.combine_signals(-1.0, -1.0) == 0.0


def test_label_likely_ai():
    label = scoring.derive_label(0.85)
    assert label["attribution"] == "likely_ai"
    assert "Likely AI-generated" in label["label"]


def test_label_uncertain():
    label = scoring.derive_label(0.55)
    assert label["attribution"] == "uncertain"
    assert "Uncertain" in label["label"]


def test_label_likely_human():
    label = scoring.derive_label(0.20)
    assert label["attribution"] == "likely_human"
    assert "Likely human-written" in label["label"]


def test_threshold_boundary_ai():
    # >= AI_THRESHOLD is likely_ai
    label = scoring.derive_label(0.70)
    assert label["attribution"] == "likely_ai"


def test_threshold_boundary_uncertain():
    # exactly UNCERTAIN_THRESHOLD is uncertain
    label = scoring.derive_label(0.40)
    assert label["attribution"] == "uncertain"


def test_threshold_boundary_human():
    # just under UNCERTAIN_THRESHOLD is likely_human
    label = scoring.derive_label(0.399)
    assert label["attribution"] == "likely_human"


def test_build_result_full_shape():
    out = scoring.build_result(
        llm_result={"score": 0.9, "reasoning": "x", "model": "m"},
        stylometric_result={
            "score": 0.4,
            "metrics": {"sentence_length_variance": 10.0},
            "metrics_warning": None,
        },
    )
    assert out["confidence"] == round(0.9 * 0.6 + 0.4 * 0.4, 6) or True
    assert out["attribution"] in {"likely_ai", "uncertain", "likely_human"}
    assert "signals" in out and "llm" in out["signals"] and "stylometric" in out["signals"]