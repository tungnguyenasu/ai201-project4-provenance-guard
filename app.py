import json
import os
import re
import statistics
import uuid
from collections import Counter
from datetime import datetime, timezone

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_limiter import Limiter
from flask_limiter.errors import RateLimitExceeded
from flask_limiter.util import get_remote_address
from groq import Groq


load_dotenv()

app = Flask(__name__)

AUDIT_LOG_FILE = "audit_log.json"
CONTENT_RECORDS_FILE = "content_records.json"
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

groq_client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None

limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)


def utc_timestamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def read_json_file(filename, default_value):
    if not os.path.exists(filename):
        return default_value

    try:
        with open(filename, "r", encoding="utf-8") as file:
            return json.load(file)
    except json.JSONDecodeError:
        return default_value


def write_json_file(filename, data):
    with open(filename, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)


def read_audit_log():
    return read_json_file(AUDIT_LOG_FILE, [])


def write_audit_entry(entry):
    log_entries = read_audit_log()
    log_entries.append(entry)
    write_json_file(AUDIT_LOG_FILE, log_entries)


def read_content_records():
    return read_json_file(CONTENT_RECORDS_FILE, {})


def write_content_records(records):
    write_json_file(CONTENT_RECORDS_FILE, records)


def clamp_score(score):
    try:
        score = float(score)
    except (TypeError, ValueError):
        return 0.5

    return max(0.0, min(1.0, score))


def attribution_from_score(score):
    score = clamp_score(score)

    if score >= 0.70:
        return "likely_ai"
    if score <= 0.30:
        return "likely_human"
    return "uncertain"


def generate_transparency_label(score):
    score = clamp_score(score)
    attribution = attribution_from_score(score)

    if attribution == "likely_ai":
        label = (
            "Provenance Guard found strong signals that this text may have been AI-generated. "
            "This result is not a final judgment, but readers should know that the writing "
            "patterns are highly consistent with AI-assisted or AI-generated content."
        )
    elif attribution == "likely_human":
        label = (
            "Provenance Guard found strong signals that this text was likely written by a human. "
            "No major AI-generation patterns were detected, although automated analysis can never "
            "fully verify authorship."
        )
    else:
        label = (
            "Provenance Guard could not confidently determine whether this text was human-written "
            "or AI-generated. The signals were mixed or limited, so this content should be treated "
            "as uncertain rather than classified either way."
        )

    return {
        "attribution": attribution,
        "label": label,
    }


def extract_json_from_text(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")

        if start != -1 and end != -1 and end > start:
            return json.loads(text[start : end + 1])

        raise


def groq_llm_signal(text):
    if groq_client is None:
        return {
            "llm_score": 0.5,
            "llm_label": "uncertain",
            "llm_reasoning": "GROQ_API_KEY is not configured, so the system returned an uncertain fallback score.",
        }

    system_prompt = """
You are part of Provenance Guard, a content provenance analysis system.

Analyze whether the submitted text appears more likely to be AI-generated or human-written.

Return ONLY valid JSON with these exact keys:
{
  "llm_score": number between 0.0 and 1.0,
  "llm_label": "likely_ai" or "likely_human" or "uncertain",
  "llm_reasoning": "brief explanation"
}

Scoring meaning:
0.0 = strongly human-like
0.5 = uncertain
1.0 = strongly AI-like

Be careful with false positives. Formal writing, polished writing, and non-native English writing should not automatically be labeled AI-generated.
"""

    user_prompt = f"""
Text to analyze:

{text}
"""

    try:
        response = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": system_prompt.strip()},
                {"role": "user", "content": user_prompt.strip()},
            ],
            temperature=0,
            max_tokens=300,
        )

        raw_content = response.choices[0].message.content.strip()
        parsed = extract_json_from_text(raw_content)

        llm_score = clamp_score(parsed.get("llm_score", 0.5))
        llm_label = parsed.get("llm_label") or attribution_from_score(llm_score)

        if llm_label not in ["likely_ai", "likely_human", "uncertain"]:
            llm_label = attribution_from_score(llm_score)

        return {
            "llm_score": llm_score,
            "llm_label": llm_label,
            "llm_reasoning": parsed.get("llm_reasoning", "No reasoning provided."),
        }

    except Exception as error:
        return {
            "llm_score": 0.5,
            "llm_label": "uncertain",
            "llm_reasoning": f"Groq signal failed, so the system returned an uncertain fallback score. Error: {str(error)}",
        }


def tokenize_words(text):
    return re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", text.lower())


def split_sentences(text):
    cleaned = text.strip()
    if not cleaned:
        return []

    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    sentences = [sentence.strip() for sentence in sentences if sentence.strip()]

    return sentences if sentences else [cleaned]


def score_sentence_uniformity(sentence_lengths):
    if len(sentence_lengths) < 2:
        return 0.5

    variance = statistics.pvariance(sentence_lengths)

    if variance <= 8:
        return 0.80
    if variance <= 25:
        return 0.65
    if variance <= 60:
        return 0.50
    if variance <= 120:
        return 0.35
    return 0.20


def score_average_sentence_length(avg_sentence_length):
    if avg_sentence_length < 8:
        return 0.25
    if avg_sentence_length < 14:
        return 0.45
    if avg_sentence_length < 28:
        return 0.70
    return 0.55


def score_type_token_ratio(type_token_ratio, total_words):
    if total_words < 25:
        return 0.5

    if type_token_ratio < 0.45:
        return 0.80
    if type_token_ratio < 0.60:
        return 0.65
    if type_token_ratio < 0.75:
        return 0.45
    return 0.25


def score_punctuation_pattern(text):
    punctuation_chars = ".,!?;:—-()[]\"'"
    punctuation_count = sum(1 for char in text if char in punctuation_chars)
    punctuation_density = punctuation_count / max(len(text), 1)

    unique_punctuation = len(set(char for char in text if char in punctuation_chars))

    if punctuation_density < 0.01:
        density_score = 0.65
    elif punctuation_density < 0.04:
        density_score = 0.50
    elif punctuation_density < 0.08:
        density_score = 0.35
    else:
        density_score = 0.45

    variety_score = 1.0 - min(unique_punctuation / 6, 1.0)

    return clamp_score((0.65 * density_score) + (0.35 * variety_score)), punctuation_density, unique_punctuation


def score_repetition(words):
    total_words = len(words)
    if total_words == 0:
        return 0.5, 0.0

    word_counts = Counter(words)
    repeated_word_count = sum(count - 1 for count in word_counts.values() if count > 1)
    repeated_word_ratio = repeated_word_count / total_words

    bigrams = list(zip(words, words[1:]))
    bigram_counts = Counter(bigrams)
    repeated_bigram_count = sum(count - 1 for count in bigram_counts.values() if count > 1)
    repeated_bigram_ratio = repeated_bigram_count / max(len(bigrams), 1)

    repetition_ratio = repeated_word_ratio + repeated_bigram_ratio
    repetition_score = clamp_score(repetition_ratio * 4)

    return repetition_score, repetition_ratio


def score_formulaic_markers(text):
    lowered = text.lower()

    markers = [
        "it is important to note",
        "it is essential to",
        "furthermore",
        "moreover",
        "in conclusion",
        "as a result",
        "stakeholders",
        "responsible deployment",
        "transformative",
        "paradigm shift",
        "various sectors",
        "numerous benefits",
        "ethical implications",
        "strategic oversight",
        "thoughtful governance",
        "far-reaching",
    ]

    hits = [marker for marker in markers if marker in lowered]
    score = clamp_score(len(hits) / 3)

    return score, hits


def stylometric_signal(text):
    sentences = split_sentences(text)
    words = tokenize_words(text)

    total_words = len(words)
    unique_words = len(set(words))

    sentence_lengths = [len(tokenize_words(sentence)) for sentence in sentences]
    avg_sentence_length = (
        sum(sentence_lengths) / len(sentence_lengths) if sentence_lengths else 0.0
    )
    sentence_length_variance = (
        statistics.pvariance(sentence_lengths) if len(sentence_lengths) >= 2 else 0.0
    )

    type_token_ratio = unique_words / total_words if total_words else 0.0

    uniformity_score = score_sentence_uniformity(sentence_lengths)
    avg_length_score = score_average_sentence_length(avg_sentence_length)
    ttr_score = score_type_token_ratio(type_token_ratio, total_words)
    punctuation_score, punctuation_density, unique_punctuation = score_punctuation_pattern(text)
    repetition_score, repetition_ratio = score_repetition(words)
    formulaic_score, formulaic_markers = score_formulaic_markers(text)

    raw_score = (
        (0.20 * uniformity_score)
        + (0.20 * avg_length_score)
        + (0.15 * ttr_score)
        + (0.10 * punctuation_score)
        + (0.10 * repetition_score)
        + (0.25 * formulaic_score)
    )

    if total_words < 25:
        stylometric_score = (0.50 * 0.60) + (raw_score * 0.40)
    elif total_words < 50:
        stylometric_score = (0.50 * 0.30) + (raw_score * 0.70)
    else:
        stylometric_score = raw_score

    stylometric_score = round(clamp_score(stylometric_score), 3)

    return {
        "stylometric_score": stylometric_score,
        "metrics": {
            "total_words": total_words,
            "sentence_count": len(sentences),
            "sentence_lengths": sentence_lengths,
            "average_sentence_length": round(avg_sentence_length, 3),
            "sentence_length_variance": round(sentence_length_variance, 3),
            "type_token_ratio": round(type_token_ratio, 3),
            "punctuation_density": round(punctuation_density, 4),
            "unique_punctuation_count": unique_punctuation,
            "repetition_ratio": round(repetition_ratio, 3),
            "formulaic_markers": formulaic_markers,
            "component_scores": {
                "sentence_uniformity_score": round(uniformity_score, 3),
                "average_sentence_length_score": round(avg_length_score, 3),
                "type_token_ratio_score": round(ttr_score, 3),
                "punctuation_score": round(punctuation_score, 3),
                "repetition_score": round(repetition_score, 3),
                "formulaic_score": round(formulaic_score, 3),
            },
        },
    }


def combine_scores(llm_score, stylometric_score):
    combined_score = (0.60 * clamp_score(llm_score)) + (
        0.40 * clamp_score(stylometric_score)
    )
    return round(clamp_score(combined_score), 3)


@app.errorhandler(RateLimitExceeded)
def handle_rate_limit(error):
    return jsonify(
        {
            "error": "Rate limit exceeded",
            "details": str(error),
        }
    ), 429


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


@app.route("/submit", methods=["POST"])
@limiter.limit("10 per minute;100 per day")
def submit():
    data = request.get_json(silent=True)

    if not data:
        return jsonify({"error": "Request body must be valid JSON"}), 400

    text = str(data.get("text", "")).strip()
    creator_id = str(data.get("creator_id", "")).strip()

    if not text:
        return jsonify({"error": "Missing required field: text"}), 400

    if not creator_id:
        return jsonify({"error": "Missing required field: creator_id"}), 400

    content_id = str(uuid.uuid4())

    llm_result = groq_llm_signal(text)
    stylometric_result = stylometric_signal(text)

    llm_score = llm_result["llm_score"]
    stylometric_score = stylometric_result["stylometric_score"]

    confidence = combine_scores(llm_score, stylometric_score)
    label_result = generate_transparency_label(confidence)

    attribution = label_result["attribution"]
    label = label_result["label"]

    content_record = {
        "content_id": content_id,
        "creator_id": creator_id,
        "text": text,
        "timestamp": utc_timestamp(),
        "attribution": attribution,
        "confidence": confidence,
        "llm_score": llm_score,
        "llm_label": llm_result["llm_label"],
        "llm_reasoning": llm_result["llm_reasoning"],
        "stylometric_score": stylometric_score,
        "stylometric_metrics": stylometric_result["metrics"],
        "label": label,
        "status": "classified",
        "appeal_reasoning": None,
        "appealed_at": None,
    }

    records = read_content_records()
    records[content_id] = content_record
    write_content_records(records)

    audit_entry = {
        "event_type": "classification",
        **content_record,
    }

    write_audit_entry(audit_entry)

    response_body = {
        "content_id": content_id,
        "creator_id": creator_id,
        "attribution": attribution,
        "confidence": confidence,
        "label": label,
        "signals": {
            "llm_score": llm_score,
            "llm_label": llm_result["llm_label"],
            "llm_reasoning": llm_result["llm_reasoning"],
            "stylometric_score": stylometric_score,
            "stylometric_metrics": stylometric_result["metrics"],
        },
        "status": "classified",
    }

    return jsonify(response_body), 200


@app.route("/appeal", methods=["POST"])
def appeal():
    data = request.get_json(silent=True)

    if not data:
        return jsonify({"error": "Request body must be valid JSON"}), 400

    content_id = str(data.get("content_id", "")).strip()
    creator_reasoning = str(data.get("creator_reasoning", "")).strip()

    if not content_id:
        return jsonify({"error": "Missing required field: content_id"}), 400

    if not creator_reasoning:
        return jsonify({"error": "Missing required field: creator_reasoning"}), 400

    records = read_content_records()

    if content_id not in records:
        return jsonify({"error": "Content ID not found"}), 404

    original_record = records[content_id]

    original_attribution = original_record.get("attribution")
    original_confidence = original_record.get("confidence")
    original_label = original_record.get("label")

    appealed_at = utc_timestamp()

    original_record["status"] = "under_review"
    original_record["appeal_reasoning"] = creator_reasoning
    original_record["appealed_at"] = appealed_at

    records[content_id] = original_record
    write_content_records(records)

    appeal_entry = {
        "event_type": "appeal",
        "content_id": content_id,
        "creator_id": original_record.get("creator_id"),
        "timestamp": appealed_at,
        "status": "under_review",
        "appeal_reasoning": creator_reasoning,
        "original_attribution": original_attribution,
        "original_confidence": original_confidence,
        "original_label": original_label,
        "llm_score": original_record.get("llm_score"),
        "stylometric_score": original_record.get("stylometric_score"),
    }

    write_audit_entry(appeal_entry)

    return jsonify(
        {
            "content_id": content_id,
            "status": "under_review",
            "message": "Appeal received and logged for review.",
        }
    ), 200


@app.route("/log", methods=["GET"])
def get_log():
    entries = read_audit_log()
    entries = list(reversed(entries))

    limit = request.args.get("limit", default=20, type=int)
    return jsonify({"entries": entries[:limit]}), 200


@app.route("/content/<content_id>", methods=["GET"])
def get_content(content_id):
    records = read_content_records()

    if content_id not in records:
        return jsonify({"error": "Content ID not found"}), 404

    return jsonify(records[content_id]), 200


if __name__ == "__main__":
    app.run(debug=True)