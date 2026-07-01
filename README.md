# Provenance Guard

Provenance Guard is a Flask backend system for creative sharing platforms. It analyzes text submissions and estimates whether they appear more likely to be AI-generated, human-written, or uncertain. The system returns a confidence score, displays a reader-facing transparency label, stores structured audit logs, and allows creators to appeal classifications they believe are wrong.

The goal of this project is not perfect AI detection. Perfect AI detection is unrealistic. Instead, Provenance Guard is designed to communicate uncertainty honestly, reduce harmful false positives, and give creators a fair path to contest decisions.

---

## Features

- Text submission endpoint for attribution analysis
- Multi-signal AI content detection pipeline
- Groq LLM-based classification signal
- Stylometric heuristic signal
- Combined confidence scoring
- Three transparency label variants
- Creator appeals workflow
- Structured audit logging
- Rate limiting on the submission endpoint
- Local content record lookup for review/testing

---

## Tech Stack

- Python
- Flask
- Groq API using `llama-3.3-70b-versatile`
- Flask-Limiter
- python-dotenv
- JSON file storage for audit logs and content records

---

## Setup Instructions

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/ai201-project4-provenance-guard.git
cd ai201-project4-provenance-guard
```

### 2. Create and activate a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 4. Create `.env`

Create a `.env` file in the project root:

```env
GROQ_API_KEY=your_groq_api_key_here
```

The `.env` file is ignored by Git and should not be committed.

### 5. Run the Flask app

```powershell
.\.venv\Scripts\python.exe app.py
```

The app runs at:

```txt
http://127.0.0.1:5000
```

---

## API Endpoints

### `GET /health`

Checks whether the server is running.

Example response:

```json
{
  "status": "ok"
}
```

---

### `POST /submit`

Submits text for attribution analysis.

Example request:

```json
{
  "text": "Artificial intelligence represents a transformative paradigm shift across various sectors of modern society.",
  "creator_id": "creator-123"
}
```

Example response:

```json
{
  "content_id": "32dd0107-051f-4369-ac57-2386ae435e8a",
  "creator_id": "m5-ai-test",
  "attribution": "uncertain",
  "confidence": 0.673,
  "label": "Provenance Guard could not confidently determine whether this text was human-written or AI-generated. The signals were mixed or limited, so this content should be treated as uncertain rather than classified either way.",
  "signals": {
    "llm_score": 0.7,
    "llm_label": "likely_ai",
    "llm_reasoning": "The text features overly formal and polished language, with an abundance of transitional phrases and a structured conclusion, which are common characteristics of AI-generated content.",
    "stylometric_score": 0.632
  },
  "status": "classified"
}
```

---

### `POST /appeal`

Allows a creator to appeal a classification.

Example request:

```json
{
  "content_id": "32dd0107-051f-4369-ac57-2386ae435e8a",
  "creator_reasoning": "I wrote this myself from personal experience. I am a non-native English speaker and my writing style may appear more formal than typical."
}
```

Example response:

```json
{
  "content_id": "32dd0107-051f-4369-ac57-2386ae435e8a",
  "message": "Appeal received and logged for review.",
  "status": "under_review"
}
```

---

### `GET /content/<content_id>`

Returns the stored content record for a submitted item.

Example response:

```json
{
  "content_id": "32dd0107-051f-4369-ac57-2386ae435e8a",
  "creator_id": "m5-ai-test",
  "attribution": "uncertain",
  "confidence": 0.673,
  "llm_score": 0.7,
  "stylometric_score": 0.632,
  "status": "under_review",
  "appeal_reasoning": "I wrote this myself from personal experience. I am a non-native English speaker and my writing style may appear more formal than typical."
}
```

---

### `GET /log`

Returns recent structured audit log entries.

Example response:

```json
{
  "entries": [
    {
      "event_type": "appeal",
      "content_id": "32dd0107-051f-4369-ac57-2386ae435e8a",
      "creator_id": "m5-ai-test",
      "timestamp": "2026-06-30T21:07:19.975113Z",
      "status": "under_review",
      "appeal_reasoning": "I wrote this myself from personal experience. I am a non-native English speaker and my writing style may appear more formal than typical.",
      "original_attribution": "uncertain",
      "original_confidence": 0.673,
      "llm_score": 0.7,
      "stylometric_score": 0.632
    }
  ]
}
```

---

## Architecture

```txt
Submission Flow
===============

Creator / Platform
        |
        | POST /submit
        | raw text + creator_id
        v
Flask API Request Validator
        |
        | validated text + creator_id
        v
Content ID Generator
        |
        | content_id + raw text
        v
Detection Pipeline
        |
        |-----------------------------|
        |                             |
        v                             v
Groq LLM Signal              Stylometric Signal
        |                             |
        | llm_score                   | stylometric_score
        |                             |
        |-------------|---------------|
                      v
          Confidence Scoring
                      |
                      | combined confidence score
                      v
          Attribution Decision
                      |
                      | likely_ai / likely_human / uncertain
                      v
          Transparency Label Generator
                      |
                      | reader-facing label text
                      v
          Structured Audit Log
                      |
                      | stored decision record
                      v
          JSON Response to Platform


Appeal Flow
===========

Creator / Platform
        |
        | POST /appeal
        | content_id + creator_reasoning
        v
Flask API Request Validator
        |
        | validated appeal
        v
Find Original Decision
        |
        | original content record
        v
Update Status
        |
        | status = under_review
        v
Structured Audit Log
        |
        | appeal reasoning + original decision
        v
JSON Confirmation Response
```

A submitted text first enters the Flask API through `POST /submit`. The system validates the request, generates a content ID, runs two independent detection signals, combines their scores into a confidence score, maps that score to an attribution result, generates a transparency label, writes a structured audit log entry, and returns the result as JSON.

If a creator appeals, the `POST /appeal` endpoint finds the original content record, changes the status to `under_review`, stores the creator’s reasoning, and writes a second audit log entry showing the appeal.

---

## Detection Signals

Provenance Guard uses two distinct detection signals.

### Signal 1: Groq LLM Classification

The first signal uses Groq with `llama-3.3-70b-versatile`.

This signal evaluates the text holistically. It looks for patterns such as polished transitions, generic phrasing, overly structured explanations, lack of personal specificity, or formulaic wording.

The LLM returns:

```json
{
  "llm_score": 0.7,
  "llm_label": "likely_ai",
  "llm_reasoning": "The text features overly formal and polished language..."
}
```

The score ranges from `0.0` to `1.0`.

- `0.0` means strongly human-like
- `0.5` means uncertain
- `1.0` means strongly AI-like

The LLM signal is useful because it can consider semantic and stylistic context, but it can still make mistakes. Polished human writing, formal academic writing, and non-native English writing may sometimes look AI-like to an LLM.

---

### Signal 2: Stylometric Heuristics

The second signal uses pure Python heuristics. It measures structural properties of the writing.

Metrics include:

- Sentence count
- Sentence length variance
- Average sentence length
- Type-token ratio
- Punctuation density
- Repetition ratio
- Formulaic marker matches

Example output:

```json
{
  "stylometric_score": 0.632,
  "metrics": {
    "total_words": 63,
    "sentence_count": 5,
    "average_sentence_length": 12.6,
    "sentence_length_variance": 5.84,
    "type_token_ratio": 0.889,
    "punctuation_density": 0.0183,
    "repetition_ratio": 0.111
  }
}
```

This signal is useful because AI text often has smoother, more uniform structure. However, it has blind spots. Poems, short text, formal writing, and repetitive creative work can produce misleading stylometric scores.

---

## Confidence Scoring

The final confidence score is a weighted average of the two signals:

```txt
combined_score = (0.60 * llm_score) + (0.40 * stylometric_score)
```

I weighted the LLM signal slightly higher because it can evaluate broader context and meaning. The stylometric signal still receives significant weight because it provides an independent structural check.

The final score is interpreted as AI-likelihood:

```txt
0.00 - 0.30 = likely_human
0.31 - 0.69 = uncertain
0.70 - 1.00 = likely_ai
```

The `likely_ai` threshold is intentionally conservative. A false positive, where human work is labeled AI-generated, could be harmful to a creator. Because of that, the system does not classify a text as likely AI unless the combined score reaches at least `0.70`.

---

## Confidence Scoring Examples

### Example 1: AI-style text

Input:

```txt
Artificial intelligence represents a transformative paradigm shift across various sectors of modern society. It is important to note that the benefits of AI are numerous and far-reaching. Furthermore, stakeholders must collaborate to ensure responsible deployment. Moreover, ethical implications must be carefully considered to create sustainable and trustworthy systems. In conclusion, AI offers powerful opportunities when implemented through thoughtful governance and strategic oversight.
```

Observed result:

```json
{
  "llm_score": 0.7,
  "stylometric_score": 0.632,
  "confidence": 0.673,
  "attribution": "uncertain"
}
```

Even though the LLM signal labeled the text `likely_ai`, the combined score was `0.673`, which is below the `0.70` threshold. The system therefore returned `uncertain`. This shows the system avoids overclaiming when the evidence is close but not strong enough.

---

### Example 2: Human-style informal text

Input:

```txt
ok so i finally tried that new ramen place downtown and honestly? underwhelming. the broth was fine but they put WAY too much sodium in it and i was thirsty for like three hours after. my friend got the spicy version and said it was better. probably won't go back unless someone drags me there
```

Observed result:

```json
{
  "llm_score": 0.2,
  "confidence": 0.2,
  "attribution": "likely_human"
}
```

This text scored lower because it used casual wording, personal experience, uneven rhythm, and informal phrasing.

---

## Transparency Labels

The transparency label is the reader-facing text that would be displayed on a creative sharing platform. The system has three exact label variants.

| Attribution | Condition | Exact label text |
|---|---:|---|
| High-confidence AI | `score >= 0.70` | "Provenance Guard found strong signals that this text may have been AI-generated. This result is not a final judgment, but readers should know that the writing patterns are highly consistent with AI-assisted or AI-generated content." |
| High-confidence human | `score <= 0.30` | "Provenance Guard found strong signals that this text was likely written by a human. No major AI-generation patterns were detected, although automated analysis can never fully verify authorship." |
| Uncertain | `0.31 <= score <= 0.69` | "Provenance Guard could not confidently determine whether this text was human-written or AI-generated. The signals were mixed or limited, so this content should be treated as uncertain rather than classified either way." |

These labels avoid saying the system has proven authorship. They communicate the result while making uncertainty visible to readers.

---

## Appeals Workflow

Creators can appeal a classification through `POST /appeal`.

An appeal requires:

```json
{
  "content_id": "content-id-here",
  "creator_reasoning": "Creator explanation here"
}
```

When an appeal is received, the system:

1. Validates that the content ID exists.
2. Validates that the creator provided reasoning.
3. Finds the original classification record.
4. Updates the content status to `under_review`.
5. Stores the creator’s reasoning.
6. Writes an appeal event to the audit log.
7. Returns a confirmation response.

Example appeal response:

```json
{
  "content_id": "32dd0107-051f-4369-ac57-2386ae435e8a",
  "message": "Appeal received and logged for review.",
  "status": "under_review"
}
```

The project does not automatically reclassify appeals. In a real platform, a human reviewer would inspect the original text, scores, label, and creator reasoning.

---

## Rate Limiting

The `POST /submit` endpoint is rate limited using Flask-Limiter.

Configured limit:

```txt
10 submissions per minute
100 submissions per day
```

Code:

```python
@limiter.limit("10 per minute;100 per day")
def submit():
    ...
```

Reasoning:

A normal creator is unlikely to submit more than 10 pieces of content in one minute. The per-minute limit protects the system from scripts or spam floods. The 100-per-day limit allows active testing and repeated drafts while still preventing large-scale abuse from one client.

Rate-limit test evidence:

```txt
200
200
200
200
200
200
200
200
200
200
429
429
```

The first ten requests were accepted. The eleventh and twelfth requests returned `429`, showing that rate limiting was active.

---

## Audit Log

Every classification decision and appeal is written to a structured audit log.

The classification log stores:

- Event type
- Content ID
- Creator ID
- Timestamp
- Text
- Attribution
- Confidence score
- LLM score
- LLM label
- LLM reasoning
- Stylometric score
- Stylometric metrics
- Transparency label
- Status

The appeal log stores:

- Event type
- Content ID
- Creator ID
- Timestamp
- Appeal reasoning
- Original attribution
- Original confidence
- Original label
- LLM score
- Stylometric score
- Updated status

Example audit log entries:

```json
[
  {
    "event_type": "appeal",
    "content_id": "32dd0107-051f-4369-ac57-2386ae435e8a",
    "creator_id": "m5-ai-test",
    "timestamp": "2026-06-30T21:07:19.975113Z",
    "status": "under_review",
    "appeal_reasoning": "I wrote this myself from personal experience. I am a non-native English speaker and my writing style may appear more formal than typical.",
    "original_attribution": "uncertain",
    "original_confidence": 0.673,
    "llm_score": 0.7,
    "stylometric_score": 0.632
  },
  {
    "event_type": "classification",
    "content_id": "32dd0107-051f-4369-ac57-2386ae435e8a",
    "creator_id": "m5-ai-test",
    "timestamp": "2026-06-30T21:03:49.192548Z",
    "attribution": "uncertain",
    "confidence": 0.673,
    "llm_score": 0.7,
    "stylometric_score": 0.632,
    "status": "classified"
  },
  {
    "event_type": "classification",
    "content_id": "9f8b9dc5-13fa-4204-863a-fe5e29a87c9d",
    "creator_id": "m4-human-test",
    "attribution": "likely_human",
    "confidence": 0.2,
    "llm_score": 0.2,
    "status": "classified"
  }
]
```

---

## Known Limitations

### 1. Short text is hard to classify

A very short submission such as:

```txt
I miss the old days.
```

does not provide enough evidence for sentence variance, vocabulary diversity, or repetition metrics. The system should usually treat very short submissions as uncertain.

### 2. Poetry can confuse the stylometric signal

Poetry often uses repetition, fragments, unusual punctuation, and short lines. Those patterns may look abnormal to the heuristic signal even though they are intentional human creative choices.

### 3. Formal human writing may look AI-like

Academic writing, business writing, and non-native English writing may be polished, careful, and repetitive. This can increase both the LLM and stylometric scores even when the creator wrote the text themselves. This is why the `likely_ai` threshold is conservative and why appeals are supported.

### 4. Lightly edited AI output may evade detection

If someone uses AI and then edits the text with personal details, irregular phrasing, or more natural rhythm, both signals may become less confident. This system cannot prove authorship.

---

## Spec Reflection

The planning spec helped guide the implementation by forcing me to define the score thresholds, label text, API contracts, and appeal workflow before writing code. This made the implementation easier because the Flask routes and helper functions had clear expected behavior.

One place the implementation diverged slightly from the initial plan was storage. The project could have used SQLite, but I used structured JSON files for `audit_log.json` and `content_records.json` because they were simpler for local testing and easy to inspect through `GET /log`. For a production system, I would replace JSON files with a database and add authentication to the log and content-review endpoints.

---

## AI Usage

I used AI assistance during this project in several specific ways.

### 1. Flask app skeleton and first signal

I asked AI to generate a Flask app skeleton with a `POST /submit` route, `GET /health`, `GET /log`, request validation, Groq API integration, content ID generation, and structured audit logging. I reviewed and tested the generated code, then adjusted the environment setup so dependencies installed into the correct `.venv`.

### 2. Stylometric signal and confidence scoring

I asked AI to help generate the stylometric scoring function based on my planning document. The generated code included sentence splitting, word tokenization, type-token ratio, punctuation density, repetition scoring, formulaic marker checks, and a weighted score. I verified that the response included both `llm_score` and `stylometric_score`, then checked that the final confidence score changed across different test inputs.

### 3. Production layer testing

I used AI help to add transparency label generation, the appeal endpoint, content status updates, Flask-Limiter configuration, and rate-limit testing commands. I revised the testing commands when the first `curl.exe` version produced `400` responses due to JSON escaping issues in PowerShell. I then used a PowerShell-native request loop to produce clean rate-limit evidence.

---

## Portfolio Walkthrough

Walkthrough recording link:

```txt
PASTE_YOUR_VIDEO_LINK_HERE
```

In the walkthrough, I demonstrate:

1. Starting the Flask server.
2. Submitting text through `POST /submit`.
3. Showing the returned attribution, confidence score, transparency label, and signal scores.
4. Submitting an appeal through `POST /appeal`.
5. Confirming the content status changes to `under_review`.
6. Showing the audit log through `GET /log`.
7. Demonstrating rate limiting with `429` responses.

---

## Project Status

- Getting Started: Complete
- Milestone 1: Complete
- Milestone 2: Complete
- Milestone 3: Complete
- Milestone 4: Complete
- Milestone 5: Complete
- Milestone 6: Complete