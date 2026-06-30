"""Confidence-scoring and label derivation.

Combines the two detection signals into a single calibrated confidence score
and maps that score onto one of three transparency label variants.

The label strings here are the EXACT strings documented in planning.md
section 3; do not edit them without updating the spec and README.
"""
from __future__ import annotations

from typing import Any

import config


LABEL_LIKELY_AI = (
    "⚠️ Likely AI-generated — detection signals indicate this text was "
    "likely produced by an AI system. If you believe this is incorrect, "
    "you may submit an appeal."
)
LABEL_UNCERTAIN = (
    "❓ Uncertain — signals are mixed. Manual review is recommended "
    "before drawing conclusions about authorship."
)
LABEL_LIKELY_HUMAN = (
    "✅ Likely human-written — detection signals indicate this text was "
    "likely written by a human."
)


def combine_signals(llm_score: float, stylometric_score: float) -> float:
    """Weighted average of the two signal scores.

    Returns a float in [0, 1] — the system's stated probability that the
    text is AI-generated, used directly as the confidence value.
    """
    combined = (
        config.LLM_WEIGHT * llm_score
        + config.STYLO_WEIGHT * stylometric_score
    )
    return max(0.0, min(1.0, combined))


def derive_label(confidence: float) -> dict[str, str]:
    """Map a confidence score onto the (attribution, label_text) pair."""
    if confidence >= config.AI_THRESHOLD:
        return {"attribution": "likely_ai", "label": LABEL_LIKELY_AI}
    if confidence >= config.UNCERTAIN_THRESHOLD:
        return {"attribution": "uncertain", "label": LABEL_UNCERTAIN}
    return {"attribution": "likely_human", "label": LABEL_LIKELY_HUMAN}


def build_result(
    *,
    llm_result: dict[str, Any],
    stylometric_result: dict[str, Any],
) -> dict[str, Any]:
    """Convenience: run combine + derive and return a full result dict.

    The returned dict is suitable for direct inclusion in the /submit
    response body and for persisting into storage.
    """
    llm_score = float(llm_result.get("score", 0.5))
    stylo_score = float(stylometric_result.get("score", 0.5))
    confidence = combine_signals(llm_score, stylo_score)
    label_info = derive_label(confidence)
    return {
        "attribution": label_info["attribution"],
        "label": label_info["label"],
        "confidence": confidence,
        "llm_score": llm_score,
        "stylometric_score": stylo_score,
        "signals": {
            "llm": {
                "score": llm_score,
                "reasoning": llm_result.get("reasoning", ""),
                "model": llm_result.get("model", ""),
            },
            "stylometric": {
                "score": stylo_score,
                "metrics": stylometric_result.get("metrics", {}),
                "metrics_warning": stylometric_result.get("metrics_warning"),
            },
        },
    }