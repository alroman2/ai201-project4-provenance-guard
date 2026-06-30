"""Signal 2 — stylometric heuristics in pure Python.

Computes three measurable properties of the text and combines them into a
single 0..1 score representing probability the text is AI-generated:

1. Sentence-length variance: AI text tends toward uniform sentence rhythm
   (low variance).
2. Type-token ratio (TTR): vocabulary diversity. AI text tends toward a
   narrower, "average" lexical range.
3. Punctuation density: punctuation characters per character of text.
   Human casual writing shows irregular bursts; AI is more even.

Each metric is normalized to a 0..1 AI-likelihood via z-score against
reference means/sigmas from config, then combined with the STYLO_* sub-weights.

If the input has fewer than STYLO_MIN_SENTENCES, the metrics are
statistically unstable; we return score=0.5 (uncertain) and add a
`metrics_warning` field. This short-text guard prevents a 2-sentence reply
from being scored arbitrarily.
"""
from __future__ import annotations

import re
from typing import Any

import config


_SENTENCE_END = re.compile(r"[.!?]+(?:\s+|$)")


def _split_sentences(text: str) -> list[str]:
    """Splitter that keeps non-empty sentences. Simple but good enough for stats."""
    parts = _SENTENCE_END.split(text.strip())
    return [p.strip() for p in parts if p.strip()]


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[A-Za-z][A-Za-z']*", text.lower())


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + pow(2.718281828459045, -x))


def _metric_to_ai_likelihood(value: float, mean: float, sigma: float,
                              high_is_ai: bool) -> float:
    """z-score the metric and squash to [0,1].

    For variance and TTR, low values suggest AI (uniformity). For punctuation
    density the relationship is murkier, but very low density also leans AI;
    we treat density as low-is-AI as well.

    `high_is_ai=False` means low values are more AI-like; we negate the z
    before applying the sigmoid so that below-mean → score >0.5.
    """
    if sigma <= 0:
        return 0.5
    z = (value - mean) / sigma
    if not high_is_ai:
        z = -z
    return _sigmoid(z)


def analyze_text(text: str) -> dict[str, Any]:
    """Compute stylometric signal on `text`.

    Returns:
        {
            "score": float in [0, 1],
            "metrics": {
                "sentence_length_variance": float,
                "type_token_ratio": float,
                "punctuation_density": float,
            },
            "metrics_warning": Optional[str],
        }
    """
    if not text or not text.strip():
        return {
            "score": 0.5,
            "metrics": {},
            "metrics_warning": "empty input",
        }

    sentences = _split_sentences(text)
    tokens = _tokenize(text)

    # Punctuation density: # punctuation chars / # total chars.
    punct_chars = sum(1 for c in text if c in ".,;:!?-—\"'()[]")
    punct_density = punct_chars / max(len(text), 1)

    # Type-token ratio.
    ttr = len(set(tokens)) / len(tokens) if tokens else 0.0

    # Sentence-length variance (in tokens per sentence).
    if len(sentences) >= 2:
        sent_lengths = [len(_tokenize(s)) for s in sentences]
        mean_len = sum(sent_lengths) / len(sent_lengths)
        variance = sum((x - mean_len) ** 2 for x in sent_lengths) / len(sent_lengths)
    else:
        variance = 0.0

    metrics = {
        "sentence_length_variance": variance,
        "type_token_ratio": ttr,
        "punctuation_density": punct_density,
    }

    if len(sentences) < config.STYLO_MIN_SENTENCES:
        return {
            "score": 0.5,
            "metrics": metrics,
            "metrics_warning": (
                f"only {len(sentences)} sentence(s); metrics unreliable, "
                "returning score=0.5 (uncertain)"
            ),
        }

    # Normalize each metric to [0,1] AI-likelihood.
    var_score = _metric_to_ai_likelihood(
        variance,
        config.STYLO_VARIANCE_MEAN,
        config.STYLO_VARIANCE_SIGMA,
        high_is_ai=False,
    )
    ttr_score = _metric_to_ai_likelihood(
        ttr,
        config.STYLO_TTR_MEAN,
        config.STYLO_TTR_SIGMA,
        high_is_ai=False,
    )
    punct_score = _metric_to_ai_likelihood(
        punct_density,
        config.STYLO_PUNCT_MEAN,
        config.STYLO_PUNCT_SIGMA,
        high_is_ai=False,
    )

    score = (
        config.STYLO_VARIANCE_WEIGHT * var_score
        + config.STYLO_TTR_WEIGHT * ttr_score
        + config.STYLO_PUNCT_WEIGHT * punct_score
    )
    score = max(0.0, min(1.0, score))

    return {
        "score": score,
        "metrics": metrics,
        "metrics_warning": None,
    }


if __name__ == "__main__":
    import json
    import sys

    sample = sys.stdin.read().strip() or (
        "The sun dipped below the horizon, painting the sky in hues of "
        "amber and rose. I sat on the porch, coffee in hand, watching the "
        "neighborhood slowly go quiet. A kid rode past on a bike, then "
        "nothing. The streetlight flickered on. I thought about going inside."
    )
    print(json.dumps(analyze_text(sample), indent=2))