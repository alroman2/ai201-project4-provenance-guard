"""Configuration for Provenance Guard.

Loads secrets from .env via python-dotenv and exports the constants used by
the rest of the codebase. Centralizing thresholds, weights, and rate-limit
strings here keeps app.py and scoring.py free of magic numbers.
"""
from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

# Detection signal weights (must sum to 1.0).
LLM_WEIGHT: float = 0.6
STYLO_WEIGHT: float = 0.4

# Confidence thresholds (inclusive upper bound, exclusive lower).
# >= AI_THRESHOLD   -> likely_ai
# >= UNCERTAIN_THRESHOLD and < AI_THRESHOLD -> uncertain
# <  UNCERTAIN_THRESHOLD                     -> likely_human
AI_THRESHOLD: float = 0.70
UNCERTAIN_THRESHOLD: float = 0.40

# Stylometric metric sub-weights (must sum to 1.0).
STYLO_VARIANCE_WEIGHT: float = 0.5
STYLO_TTR_WEIGHT: float = 0.3
STYLO_PUNCT_WEIGHT: float = 0.2

# Minimum sentence count for reliable stylometric statistics.
STYLO_MIN_SENTENCES: int = 5

# Reference means/sigmas used for z-score normalization of each metric.
# Values are empirically derived from typical English prose; documented in
# README. mean values: AI text -> low variance / lower TTR / lower punct.
STYLO_VARIANCE_MEAN: float = 25.0
STYLO_VARIANCE_SIGMA: float = 18.0
STYLO_TTR_MEAN: float = 0.62
STYLO_TTR_SIGMA: float = 0.15
STYLO_PUNCT_MEAN: float = 0.045
STYLO_PUNCT_SIGMA: float = 0.025

# SQLite storage location.
DB_PATH: str = os.getenv("DB_PATH", "audit_log.db")

# Rate limiting (Flask-Limiter string syntax).
SUBMIT_RATE_LIMIT: str = "10 per minute;100 per day"
APPEAL_RATE_LIMIT: str = "5 per minute"

# Audit log query default size.
LOG_DEFAULT_LIMIT: int = 50