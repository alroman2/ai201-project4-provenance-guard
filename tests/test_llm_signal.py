"""Tests for detection.llm_signal (mocked Groq client)."""
from __future__ import annotations

from unittest.mock import patch, MagicMock

from detection import llm_signal


def test_classify_text_parses_json():
    fake_completion = MagicMock()
    fake_completion.choices = [
        MagicMock(message=MagicMock(
            content='{"ai_probability": 0.82, "reasoning": "polished"}'
        ))
    ]
    with patch.object(llm_signal, "_build_client", return_value=MagicMock(
        chat=MagicMock(completions=MagicMock(create=MagicMock(
            return_value=fake_completion
        )))
    )):
        out = llm_signal.classify_text("some text")
    assert out["score"] == 0.82
    assert out["reasoning"] == "polished"


def test_classify_text_handles_markdown_fences():
    fake_completion = MagicMock()
    fake_completion.choices = [
        MagicMock(message=MagicMock(
            content='```json\n{"ai_probability": 0.3, "reasoning": "x"}\n```'
        ))
    ]
    with patch.object(llm_signal, "_build_client", return_value=MagicMock(
        chat=MagicMock(completions=MagicMock(create=MagicMock(
            return_value=fake_completion
        )))
    )):
        out = llm_signal.classify_text("text")
    assert out["score"] == 0.3


def test_classify_text_returns_uncertain_on_error():
    with patch.object(llm_signal, "_build_client", side_effect=RuntimeError("no key")):
        out = llm_signal.classify_text("text")
    assert out["score"] == 0.5
    assert "signal unavailable" in out["reasoning"]


def test_classify_text_clamps_out_of_range():
    fake_completion = MagicMock()
    fake_completion.choices = [
        MagicMock(message=MagicMock(
            content='{"ai_probability": 1.5, "reasoning": "x"}'
        ))
    ]
    with patch.object(llm_signal, "_build_client", return_value=MagicMock(
        chat=MagicMock(completions=MagicMock(create=MagicMock(
            return_value=fake_completion
        )))
    )):
        out = llm_signal.classify_text("text")
    assert out["score"] == 1.0