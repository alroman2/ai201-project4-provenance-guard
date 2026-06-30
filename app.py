"""Flask application entry point for Provenance Guard.

Routes:
    POST /submit   — accept {text, creator_id}, run both detection signals,
                     combine into a confidence score, derive the transparency
                     label, persist a submission + audit entry, and respond.
                     Rate-limited 10 per minute / 100 per day.
    POST /appeal   — accept {content_id, creator_reasoning}, flip status to
                     under_review, persist the appeal, log it. Rate-limited 5/min.
    GET  /log      — return the most recent audit log entries as JSON.
    GET  /         — basic health/info page.
"""
from __future__ import annotations

from flask import Flask, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

import config
import storage
from detection import llm_signal, stylometric_signal
import scoring


app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)


def _error(message: str, status: int):
    return jsonify({"error": message}), status


@app.before_request
def _ensure_db() -> None:
    # Lazily create the schema the first time the app handles a request.
    # init_db is idempotent so repeated calls are cheap.
    storage.init_db()


@app.route("/", methods=["GET"])
def index() -> "flask.Response":
    return jsonify({
        "service": "Provenance Guard",
        "endpoints": {
            "submit": "POST /submit  { text, creator_id }",
            "appeal": "POST /appeal  { content_id, creator_reasoning }",
            "log":    "GET  /log",
        },
        "weights": {
            "llm": config.LLM_WEIGHT,
            "stylometric": config.STYLO_WEIGHT,
        },
        "thresholds": {
            "likely_ai": config.AI_THRESHOLD,
            "uncertain": config.UNCERTAIN_THRESHOLD,
        },
    })


@app.route("/submit", methods=["POST"])
@limiter.limit(config.SUBMIT_RATE_LIMIT)
def submit() -> "flask.Response":
    payload = request.get_json(silent=True) or {}
    text = (payload.get("text") or "").strip()
    creator_id = (payload.get("creator_id") or "").strip()

    if not text:
        return _error("missing required field: text", 400)
    if not creator_id:
        return _error("missing required field: creator_id", 400)
    if len(text) > 20000:
        return _error("text exceeds 20000 character limit", 400)

    llm_result = llm_signal.classify_text(text)
    stylo_result = stylometric_signal.analyze_text(text)
    result = scoring.build_result(
        llm_result=llm_result,
        stylometric_result=stylo_result,
    )

    content_id = storage.insert_submission(
        creator_id=creator_id,
        text=text,
        attribution=result["attribution"],
        confidence=result["confidence"],
        llm_score=result["llm_score"],
        stylometric_score=result["stylometric_score"],
        metrics=stylo_result.get("metrics"),
        label_text=result["label"],
    )

    storage.insert_audit_entry(
        content_id=content_id,
        creator_id=creator_id,
        action="classified",
        attribution=result["attribution"],
        confidence=result["confidence"],
        llm_score=result["llm_score"],
        stylometric_score=result["stylometric_score"],
        status="classified",
    )

    return jsonify({
        "content_id": content_id,
        "attribution": result["attribution"],
        "confidence": result["confidence"],
        "label": result["label"],
        "signals": result["signals"],
    })


@app.route("/appeal", methods=["POST"])
@limiter.limit(config.APPEAL_RATE_LIMIT)
def appeal() -> "flask.Response":
    payload = request.get_json(silent=True) or {}
    content_id = (payload.get("content_id") or "").strip()
    creator_reasoning = (payload.get("creator_reasoning") or "").strip()

    if not content_id:
        return _error("missing required field: content_id", 400)
    if not creator_reasoning:
        return _error("missing required field: creator_reasoning", 400)

    submission = storage.get_submission(content_id)
    if submission is None:
        return _error(f"no submission found for content_id: {content_id}", 404)

    try:
        appeal_id = storage.insert_appeal(
            content_id=content_id,
            creator_reasoning=creator_reasoning,
        )
    except KeyError:
        return _error(f"no submission found for content_id: {content_id}", 404)

    storage.insert_audit_entry(
        content_id=content_id,
        creator_id=submission["creator_id"],
        action="appeal_filed",
        attribution=submission["attribution"],
        confidence=submission["confidence"],
        llm_score=submission["llm_score"],
        stylometric_score=submission["stylometric_score"],
        status="under_review",
        appeal_reasoning=creator_reasoning,
    )

    return jsonify({
        "appeal_id": appeal_id,
        "content_id": content_id,
        "status": "under_review",
        "message": "Appeal received. A reviewer will re-examine the classification.",
    })


@app.route("/log", methods=["GET"])
def view_log() -> "flask.Response":
    try:
        limit = int(request.args.get("limit", config.LOG_DEFAULT_LIMIT))
    except ValueError:
        limit = config.LOG_DEFAULT_LIMIT
    limit = max(1, min(limit, 500))
    return jsonify({"entries": storage.get_recent_log(limit=limit)})


if __name__ == "__main__":
    storage.init_db()
    app.run(host="127.0.0.1", port=5000, debug=False)