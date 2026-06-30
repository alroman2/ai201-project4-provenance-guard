# Provenance Guard

A Flask-based AI text attribution system that combines **two independent
detection signals** (one semantic, one structural), calibrates their outputs
into a single confidence score, and maps that score onto one of three
transparency labels. Includes an appeals workflow, rate limiting, and a
structured audit log persisted to SQLite.

> Spec lives in [`planning.md`](./planning.md). Read it first if you want to
> understand *why* the system is shaped the way it is.

---

## Setup

```bash
# 1. Clone and create a virtual environment
python -m venv .venv

# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Windows (Command Prompt)
.venv\Scripts\activate.bat
# Mac / Linux / Git Bash
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure secrets
cp .env.example .env
# Now edit .env and replace "your_key_here" with your real GROQ_API_KEY.
# Without a key, the LLM signal returns 0.5 (uncertain) instead of failing;
# the stylometric signal and the rest of the pipeline still run.

# 4. Run it
python app.py
# Server listens on http://127.0.0.1:5000
```

SQLite is built into Python; nothing else to install. The DB file
(`audit_log.db`) is created automatically on first request and is
gitignored.

### Run the tests

```bash
pytest tests/ -v
```

All 29 tests pass without a Groq API key — the LLM signal tests use a
mocked client, so they're independent of network/credentials.

---

## Architecture

(See `planning.md` for the full version.) Two flows:

**Submission**
```
POST /submit { text, creator_id }
   -> Signal 1 (Groq LLM, 0..1)
   -> Signal 2 (stylometric heuristics, 0..1)
   -> scoring.combine_signals()  (0.6*llm + 0.4*stylo)
   -> scoring.derive_label()     (3 threshold bands)
   -> storage.insert_submission() + insert_audit_entry()
   <- { content_id, attribution, confidence, label, signals:{...} }
```

**Appeal**
```
POST /appeal { content_id, creator_reasoning }
   -> storage.insert_appeal()   (status -> "under_review")
   -> storage.insert_audit_entry(action="appeal_filed", appeal_reasoning=...)
   <- { appeal_id, content_id, status: "under_review", message }
```

---

## Detection signals

| Signal | Type | What it measures | Output | Weight |
|---|---|---|---|---|
| **Groq LLM** (`detection/llm_signal.py`) | Semantic | Holistic coherence, hedging, surface fluency — properties the model is sensitive to from training | `score` in `[0,1]` + `reasoning` | 0.6 |
| **Stylometric** (`detection/stylometric_signal.py`) | Structural | Sentence-length variance · type-token ratio · punctuation density | `score` in `[0,1]` + raw `metrics` | 0.4 |

Blind spots are documented in `planning.md` §1. Briefly:
- LLM is fooled by lightly-edited AI text; heuristics rescue it.
- Heuristics flag formal academic human writing as AI-like; the LLM check
  is usually stronger there, and the uncertain band routes borderline
  cases to appeals rather than to wrong definitive labels.
- Stylometrics return `0.5` for inputs with fewer than 5 sentences and
  set a `metrics_warning` field, because TTR and variance are statistically
  unreliable on tiny inputs.

---

## Confidence scoring

```
combined_score = 0.6 * llm_score + 0.4 * stylometric_score
```

### Thresholds

| Confidence | Attribution | Label text |
|---|---|---|
| `>= 0.70` | `likely_ai` | `⚠️ Likely AI-generated — detection signals indicate this text was likely produced by an AI system. If you believe this is incorrect, you may submit an appeal.` |
| `>= 0.40` and `< 0.70` | `uncertain` | `❓ Uncertain — signals are mixed. Manual review is recommended before drawing conclusions about authorship.` |
| `< 0.40` | `likely_human` | `✅ Likely human-written — detection signals indicate this text was likely written by a human.` |

Three bands rather than a binary flip at 0.5 keeps borderline cases honest.

---

## API endpoints

### `POST /submit`
Rate-limited **10 per minute + 100 per day** (Flask-Limiter, per-IP).

Request:
```json
{ "text": "...", "creator_id": "user-1" }
```

Response (200):
```json
{
  "content_id": "b405f86867404479a2da09e7df3d595b",
  "attribution": "uncertain",
  "confidence": 0.5,
  "label": "❓ Uncertain — ...",
  "signals": {
    "llm":        { "score": 0.81, "reasoning": "...", "model": "llama-3.3-70b-versatile" },
    "stylometric":{ "score": 0.37, "metrics": { "...": ... }, "metrics_warning": null }
  }
}
```

`content_id` is required to file an appeal later — save it.

### `POST /appeal`
Rate-limited **5 per minute**.

Request:
```json
{ "content_id": "b405f868...", "creator_reasoning": "I wrote this myself." }
```

Response (200):
```json
{
  "appeal_id": "88996ec1...",
  "content_id": "b405f868...",
  "status": "under_review",
  "message": "Appeal received. A reviewer will re-examine the classification."
}
```

The appeal flips the submission's status to `under_review`, inserts an
`appeals` row, and writes a new audit-log entry with `action="appeal_filed"`
and the creator's reasoning. Reviewers can reconstruct the full context by
reading the audit log: both signal scores, the combined confidence, the
original label, and the appeal.

### `GET /log`
No auth — for documentation and grading visibility. Returns the most recent
audit entries (default 50, capped at 500 via `?limit=`).

---

## Sample audit log entries

Three entries generated from a real run (with no Groq key — the LLM signal
gracefully falls back to 0.5):

```json
{
  "entries": [
    {
      "action": "appeal_filed",
      "appeal_reasoning": "I wrote this myself from personal experience.",
      "attribution": "uncertain",
      "confidence": 0.5,
      "content_id": "b405f86867404479a2da09e7df3d595b",
      "creator_id": "test-user-1",
      "id": 3,
      "llm_score": 0.5,
      "status": "under_review",
      "stylometric_score": 0.5,
      "timestamp": "2026-06-30T00:23:23.472+00:00"
    },
    {
      "action": "classified",
      "appeal_reasoning": null,
      "attribution": "uncertain",
      "confidence": 0.4489326994830408,
      "content_id": "48a011f1643c4c20884cf1ba17c038b5",
      "creator_id": "test-user-2",
      "id": 2,
      "llm_score": 0.5,
      "status": "classified",
      "stylometric_score": 0.3723317487076021,
      "timestamp": "2026-06-30T00:23:22.789+00:00"
    },
    {
      "action": "classified",
      "appeal_reasoning": null,
      "attribution": "uncertain",
      "confidence": 0.5,
      "content_id": "b405f86867404479a2da09e7df3d595b",
      "creator_id": "test-user-1",
      "id": 1,
      "llm_score": 0.5,
      "status": "classified",
      "stylometric_score": 0.5,
      "timestamp": "2026-06-30T00:23:12.398+00:00"
    }
  ]
}
```

With a real `GROQ_API_KEY` in `.env`, `llm_score` will reflect the model's
verdict instead of the `0.5` fallback, and the combined `confidence` will
sit more decisively inside one of the three label bands.

---

## Rate-limit evidence

Twelve rapid `POST /submit` requests, in order — first 10 succeed (HTTP
**200**), then Flask-Limiter returns HTTP **429** for requests 11 and 12:

```
200  (request 1)
200  (request 2)
200  (request 3)
200  (request 4)
200  (request 5)
200  (request 6)
200  (request 7)
200  (request 8)
200  (request 9)
200  (request 10)
429  (request 11)  -- "10 per 1 minute"
429  (request 12)  -- "10 per 1 minute"
```

The 429 body Flask returns:
```html
<!doctype html>
<html lang=en>
<title>429 Too Many Requests</title>
<h1>Too Many Requests</h1>
<p>10 per 1 minute</p>
```

### Why these limits

A writer submitting their own work doesn't make 10 submissions in a minute
nor 100 in a day under normal use. A flood script will hit the 10/min cap
almost immediately and the 100/day cap well before it can exhaust a daily
Groq quota. The numbers are defensible for the threat model "casual abuse
by a single IP" and are easy to tune in `config.py` (`SUBMIT_RATE_LIMIT`,
`APPEAL_RATE_LIMIT`) without touching the route code.

---

## File layout

```
ai201-project4-provenance-guard/
├── .env.example                 # Template for secrets (committed)
├── .gitignore                   # Ignores .venv, .env, audit_log.db, etc.
├── requirements.txt             # flask, flask-limiter, groq, python-dotenv, pytest
├── planning.md                  # Spec doc — read this first
├── README.md                    # This file
├── config.py                    # Env loading + thresholds/weights/limits
├── storage.py                   # SQLite schema + CRUD for submissions/appeals/audit_log
├── scoring.py                   # combine_signals() + derive_label()
├── app.py                       # Flask app: routes, limiter, wiring
├── detection/
│   ├── __init__.py
│   ├── llm_signal.py            # Signal 1 — Groq LLM classifier
│   └── stylometric_signal.py    # Signal 2 — pure-Python stylometrics
└── tests/
    ├── __init__.py
    ├── test_endpoints.py        # Flask test-client end-to-end tests (mocked signals)
    ├── test_llm_signal.py       # Groq signal parsing / fallback tests
    ├── test_scoring.py          # combine_signals, derive_label, thresholds
    ├── test_storage.py          # SQLite CRUD with tmp DB
    └── test_stylometric_signal.py
```

---

## Known limitations

- **No auth on `GET /log`.** Documented; intentional for grading
  visibility. A production system would lock this behind reviewer credentials.
- **No automated re-classification on appeal.** Per spec — appeals go to a
  human-in-the-loop queue.
- **In-memory rate-limit storage.** `storage_uri="memory://"` means limits
  reset on app restart. Good enough for a single dev server; Redis would be
  the production choice.
- **Non-English text.** Both signals are tuned for English. The LLM prompt
  asks the model to handle other languages gracefully, but stylometric
  statistics are not language-normalized. Non-English submissions will tend
  to land in the uncertain band — the safe default.
- **The LLM signal is the strongest and also the most opinionated.** Where
  it disagrees with stylometrics, the combined score deliberately lands in
  the uncertain band rather than tipping toward the dominant signal.