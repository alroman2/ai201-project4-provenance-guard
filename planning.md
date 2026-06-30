# Provenance Guard — Planning Document

> A Flask-based AI text attribution system that combines two independent detection
> signals, calibrated confidence scoring, transparency labels, an appeals workflow,
> rate limiting, and a structured audit log.

---

## 1. Detection Signals

The system uses **two genuinely independent signals** — one semantic, one
structural — so that their strengths compensate for each other's blind spots.

### Signal 1 — LLM Classification (Groq)  `weight = 0.6`

- **What it measures:** Holistic semantic and stylistic coherence of the text.
  A large language model is prompted to assess whether the text reads as human
  or AI-generated and to return a calibrated probability plus short reasoning.
- **Output:** `{"score": float in [0,1], "reasoning": str, "raw_response": str}`
  where `score` is the model's stated probability (0..1) that the text is
  AI-generated.
- **Why this property differs:** AI text tends to be overly coherent, hedged,
  and structurally uniform in ways an LLM is sensitive to because it has seen
  millions of similar generations during training.
- **Blind spot:** Lightly paraphrased / edited AI text can fool it, and the
  signal is biased by training-data priors (formal academic English can be
  misclassified). Returns `0.5` (uncertain) on API error so a single failure
  cannot poison the combined score.

### Signal 2 — Stylometric Heuristics (pure Python)  `weight = 0.4`

- **What it measures:** Three measurable statistical properties of the text:
  1. **Sentence-length variance** — AI writing tends toward low variance
     (uniform sentence rhythm).
  2. **Type-token ratio (TTR)** — vocabulary diversity. AI text tends toward
     a narrower, more "average" lexical range.
  3. **Punctuation density** — characters of punctuation per character of text.
     Human casual writing shows irregular bursts; AI is more even.
- **Output:** `{"score": float in [0,1], "metrics": {variance, ttr, punct_density}}`
  where `score` is a normalized 0..1 probability that combined metrics indicate
  AI-generated text. The three metrics are combined with weights
  `variance=0.5, ttr=0.3, punct=0.2` after z-score normalization against
  reference means derived from typical human/AI writing samples.
- **Why this property differs:** LLMs optimize for fluency and consistency,
  measurably reducing statistical variability compared to human writing.
- **Blind spot:** Formal academic human writing also has low variance and
  narrow TTR — the classic false-positive case. Very short inputs (<5
  sentences) make TTR and variance unreliable; the function returns
  `score=0.5` and sets a `metrics_warning` field in that case.

### Combining into a Confidence Score

```
combined_score = 0.6 * llm_score + 0.4 * stylometric_score
```

LLM is weighted higher because it captures semantic properties the
heuristics cannot; stylometrics serve as an independent check that rescues
formal-human-writing false positives (where LLM says "AI" but heuristics
say "human", the combined score lands in the uncertain band — exactly what
we want).

---

## 2. Uncertainty Representation

A confidence score is the system's stated probability that the text is
AI-generated, calibrated as follows:

| Confidence range | Meaning |
|---|---|
| `>= 0.70` | Strong evidence text is AI-generated |
| `0.40 – 0.70` | Signals disagree or are weak — manual review |
| `< 0.40` | Strong evidence text is human-written |

Calibration: raw weighted average maps directly onto the confidence value.
We deliberately do **not** snap to a binary at 0.5 — three label bands exist
so that borderline cases route to the appeals workflow rather than to a
definitive (and often wrong) verdict. A score of `0.62` means "the system
leans AI but is not confident; the creator should be able to appeal."

Mapping signal outputs to calibrated score: each signal already returns a
probability in `[0,1]`. The weighted average is the calibrated confidence — no
additional transformation needed. This keeps the score interpretable to
end users and graders.

---

## 3. Transparency Label Design

Three variants, gated by the thresholds in section 2. The label text is
returned verbatim by the API so the UI/README can show it exactly.

### High-confidence AI  (confidence >= 0.70)
```
"⚠️ Likely AI-generated — detection signals indicate this text was likely
produced by an AI system. If you believe this is incorrect, you may submit
an appeal."
```

### Uncertain  (0.40 <= confidence < 0.70)
```
"❓ Uncertain — signals are mixed. Manual review is recommended before
drawing conclusions about authorship."
```

### High-confidence human  (confidence < 0.40)
```
"✅ Likely human-written — detection signals indicate this text was
likely written by a human."
```

Each label also carries a machine-readable `attribution` field
(`likely_ai` | `uncertain` | `likely_human`) for downstream consumers.

---

## 4. Appeals Workflow

- **Who can appeal:** Any holder of a `creator_id` associated with the
  original submission. (Identification is not strictly enforced in this
  project; we accept the request and log it.)
- **What they provide:** `content_id` (from the original `/submit` response)
  and `creator_reasoning` (free text explaining why the classification is
  believed incorrect).
- **What the system does:**
  1. Validates `content_id` exists in `submissions`.
  2. Sets `submissions.status = "under_review"`.
  3. Inserts a row into `appeals` (appeal_id, content_id, reasoning).
  4. Writes a new `audit_log` entry with
     `action="appeal_filed"`, `appeal_reasoning` populated, and the same
     `content_id` so the appeal links back to the original classification.
  5. Returns `{appeal_id, content_id, status: "under_review", received_at}`.
- **What a human reviewer sees:** Querying `GET /log` returns recent audit
  entries; the appeal entry sits alongside the original `classified` entry
  (same `content_id`), exposing both signal scores, the combined confidence,
  the original label, and the creator's reasoning — enough context to
  re-judge without re-running detection.
- **What the system does NOT do:** No automated re-classification. Re-rendering
  a verdict is a human-in-the-loop decision (out of scope for this project).

---

## 5. Anticipated Edge Cases

1. **Formal academic human writing.**
   Low sentence-length variance, narrow TTR, even punctuation density.
   Stylometrics raise the AI score; the LLM often agrees because formal
   academic prose resembles model training data. The combined score can
   reach the `Likely AI` band — a true false positive.
   *Mitigation:* the appeals workflow + uncertain band keep this from being
   a hard verdict when signals diverge; the creator's reasoning fields
   context the reviewer needs.

2. **Very short inputs (<5 sentences).**
   TTR and variance become statistically unstable. A two-sentence reply
   could score arbitrarily.
   *Mitigation:* `stylometric_signal.py` clamps by returning `score=0.5`
   and adding a `metrics_warning` field. The LLM signal carries most of
   the weight in this case, and the combined score is more conservative.

3. **Lightly paraphrased AI text.**
   LLM scores moderate (~0.6); stylometrics often score low because the
   paraphrase introduced human-like irregularities. The combined score
   lands in `Uncertain` — which is the correct outcome: it routes to the
   appeals queue rather than to a wrong definitive label.

4. **Non-English text.**
   Both signals are tuned for English; LLM may produce noisy scores for
   other languages and TTR is not language-normalized.
   *Mitigation:* `llm_signal.py` includes language detection in its prompt;
   non-English outputs coerce the stylometric score to `0.5`. Result lands
   in Uncertain. Documented as a known limitation in README.

---

## Architecture

### Submission Flow

```
          POST /submit { text, creator_id }
                     |
                     v
       +-------------------------+
       |  app.py  /submit route |--- rate-limited 10/min; 100/day
       +-------------------------+
                     |
         +-----------+-----------+
         |                       |
         v                       v
+-----------------+     +-----------------------+
| detection/      |     | detection/            |
| llm_signal.py   |     | stylometric_signal.py |
| (Groq, 0..1)    |     | (pure Python, 0..1)   |
+-----------------+     +-----------------------+
         |                       |
         +----------+------------+
                    |
                    v
          +--------------------+
          | scoring.py         |
          | combine_signals() |  combined = 0.6*llm + 0.4*stylo
          | derive_label()     |  label/threshold mapping
          +--------------------+
                    |
                    v
        +-----------------------+
        | storage.py            |
        | insert_submission()   |
        | insert_audit_entry()  |  (SQLite)
        +-----------------------+
                    |
                    v
  Response: { content_id, attribution, confidence, label, signals: {...} }
```

### Appeal Flow

```
   POST /appeal { content_id, creator_reasoning }
                  |
                  v
       +---------------------+
       | app.py /appeal      |--- rate-limited 5/min
       +---------------------+
                  |
                  v
       +---------------------+
       | storage.py          |
       | update_status()     |   submissions.status -> "under_review"
       | insert_appeal()     |   appeals row inserted
       | insert_audit_entry()|   action="appeal_filed"
       +---------------------+
                  |
                  v
   Response: { appeal_id, content_id, status: "under_review", received_at }
```

Each arrow carries the obvious data type: raw text into the signals, a
0..1 score out of each, a combined confidence + attribution string out
of `scoring.py`, and a persisted audit entry into the SQLite store.

---

## AI Tool Plan

### Milestone 3 — Submission endpoint + first signal

- **Spec sections provided:** Detection signals (section 1, Signal 1 only)
  + Architecture diagram above.
- **Request to AI tool:** Generate (1) a Flask app skeleton with a
  `POST /submit` route stub returning a hardcoded response and a
  `GET /log` endpoint; (2) the `detection/llm_signal.py` function calling
  the Groq SDK with a structured-prompt asking for
  `{"ai_probability": float, "reasoning": str}` JSON.
- **Verification:** Call `classify_text()` directly with 2–3 inputs before
  wiring into the route; curl the endpoint and confirm `content_id`,
  `attribution`, `confidence`, and `label` fields; check `GET /log`
  returns the structured entry.

### Milestone 4 — Second signal + confidence scoring

- **Spec sections provided:** Detection signals (full section 1) +
  Uncertainty representation (section 2) + Architecture diagram.
- **Request to AI tool:** Generate (1) `detection/stylometric_signal.py`
  computing three metrics and returning a normalized score, with the
  short-text guard; (2) `scoring.py` implementing `combine_signals()`
  with the 0.6/0.4 weighted average and `derive_label()` using the exact
  thresholds from section 2.
- **Verification:** Submit 4 inputs (clearly-AI, clearly-human,
  formal-human, lightly-edited-AI, per the assignment prompt) and check
  that scores vary meaningfully and that each of the three label bands is
  reachable. Print per-signal scores when an individual result seems off.
  Confirm audit log now includes both `llm_score` and `stylometric_score`.

### Milestone 5 — Production layer

- **Spec sections provided:** Transparency label design (section 3) +
  Appeals workflow (section 4) + Architecture diagram.
- **Request to AI tool:** Generate (1) the final `derive_label()`
  implementation returning exact label strings from section 3, plus the
  `attribution` enum; (2) the `POST /appeal` endpoint with status update,
  appeal insert, and audit-log entry; (3) Flask-Limiter wiring with
  `storage_uri="memory://"` and the `10 per minute; 100 per day` limit
  on `/submit`.
- **Verification:** Submit inputs spanning all three bands → confirm each
  label string matches section 3 verbatim. Appeal one submission →
  confirm `submissions.status` becomes `under_review` and the audit log
  shows `action="appeal_filed"` with `appeal_reasoning` populated. Run
  12 rapid `/submit` requests → confirm first 10 return 200 and the
  remaining return 429; capture status-code output for README.

---

## Stretch Features (deferred)

Not implemented in this milestone cycle. Update this section if scope
expands:

- Web UI for the appeal queue with reviewer-side accept/reject actions.
- Auth on `GET /log` and per-creator appeal permissions.
- Persistent rate-limit storage (Redis) instead of in-memory.
- Online calibration of signal weights based on appeal outcomes.