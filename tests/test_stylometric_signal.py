"""Tests for the stylometric signal — fully offline (no API calls)."""
from __future__ import annotations

from detection import stylometric_signal


CLEAR_AI = (
    "Artificial intelligence represents a transformative paradigm shift in "
    "modern society. It is important to note that while the benefits of AI "
    "are numerous, it is equally essential to consider the ethical "
    "implications. Furthermore, stakeholders across various sectors must "
    "collaborate to ensure responsible deployment. In addition, the deployment "
    "of such systems must be carefully managed. Finally, ongoing evaluation "
    "remains critical for sustained progress."
)

CLEAR_HUMAN = (
    "ok so i finally tried that new ramen place downtown and honestly? "
    "underwhelming. the broth was fine but they put WAY too much sodium in "
    "it and i was thirsty for like three hours after. my friend got the "
    "spicy version and said it was better. probably won't go back unless "
    "someone drags me there. also the chairs were weirdly small? like my "
    "knees hit the table. anyway save your money lol."
)


def test_output_schema():
    result = stylometric_signal.analyze_text(CLEAR_AI)
    assert 0.0 <= result["score"] <= 1.0
    assert "sentence_length_variance" in result["metrics"]
    assert "type_token_ratio" in result["metrics"]
    assert "punctuation_density" in result["metrics"]


def test_empty_input_returns_uncertain():
    result = stylometric_signal.analyze_text("")
    assert result["score"] == 0.5
    assert result["metrics_warning"]


def test_short_input_returns_uncertain_with_warning():
    result = stylometric_signal.analyze_text("This is one sentence only.")
    assert result["score"] == 0.5
    assert result["metrics_warning"]
    assert "unreliable" in result["metrics_warning"]


def test_human_text_scores_lower_than_ai_text():
    ai = stylometric_signal.analyze_text(CLEAR_AI)
    human = stylometric_signal.analyze_text(CLEAR_HUMAN)
    # AI text should score higher (more AI-like) than human text.
    assert ai["score"] > human["score"]


def test_scores_within_unit_interval():
    for sample in ["a", "hello world", CLEAR_AI, "!" * 200]:
        result = stylometric_signal.analyze_text(sample)
        assert 0.0 <= result["score"] <= 1.0