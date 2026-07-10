# QuizPilot (Streamlit Edition) — Specification

## 1. Overview

QuizPilot is a single-app Python tool that turns a PDF document into an interactive,
scored multiple-choice quiz. It runs entirely inside **Streamlit** — one process, no
separate frontend/backend, no CORS, no REST layer.

The user uploads a `.pdf`, picks a question count and difficulty, Phi-4 (via OpenRouter) generates the
quiz from the extracted page text, the user takes the quiz one question at a time, and
a results screen shows the score plus an AI-written explanation for every wrong answer.

## 2. Goals / Non-Goals

**Goals**
- Zero-setup local run: `streamlit run app.py`
- Deterministic, validated quiz JSON from the model (no partial/malformed questions reaching the UI)
- Clean stage-based UX: Upload → Configure → Quiz → Results
- Works with any PDF that has a real text layer (reports, slide exports, articles, notes,
  scanned-then-OCR'd documents)
- Session-only state (no database) — restart clears everything

**Non-Goals**
- OCR for scanned/image-only PDFs with no text layer (out of scope for v1 — see §9)
- User accounts / multi-user persistence
- Editing/regenerating individual quiz questions after generation (v1)
- Non-MCQ question types (true/false, short answer) — out of scope for v1

## 3. Tech Stack

| Layer          | Technology                              |
|----------------|------------------------------------------|
| App framework  | Streamlit (single process, Python)       |
| PDF parsing    | `pypdf`                                  |
| AI generation  | OpenRouter API — Microsoft Phi-4 (`microsoft/phi-4`) |
| Config/secrets | `python-dotenv` + Streamlit `st.secrets` |
| State          | `st.session_state` (in-memory, per session) |

## 4. Project Structure

```
quizpilot-streamlit/
├── app.py                # Entry point, stage router, page config
├── quiz_engine.py        # PDF text extraction + OpenRouter prompt/call/parse
├── ui_stages.py          # render_upload(), render_configure(), render_quiz(), render_results()
├── requirements.txt
├── .env.example
├── .streamlit/
│   └── config.toml       # theme
└── README.md
```

Kept to four Python files deliberately — no premature package layering. `quiz_engine.py`
holds all non-UI logic so it's independently testable without Streamlit running.

## 5. Application Flow (State Machine)

`st.session_state.stage` drives which screen renders. Stages are strictly linear with a
"start over" escape hatch from Results.

```
 UPLOAD ──(file parsed, pages extracted)──▶ CONFIGURE
    ▲                                            │
    │                                (generate quiz via OpenRouter)
    │                                            ▼
    └────────────(restart)──────────────────── RESULTS ◀──(all questions answered)── QUIZ
```

### 5.1 Upload
- `st.file_uploader`, accepts `.pdf` only, 25 MB max (enforced manually — Streamlit's
  default is 200 MB).
- On upload: parse with `pypdf`, extract per-page text.
- If the PDF is encrypted, try an empty password first; if it's still locked, show a clear
  error asking for an unlocked copy.
- Show page count and a collapsible preview of extracted text so the user can sanity-check
  before spending API calls on a bad export.
- Reject PDFs with no extractable text (e.g. scanned images with no OCR layer) with a clear
  error rather than silently generating a broken quiz.

### 5.2 Configure
- Sliders/selects:
  - **Number of questions**: 5–30 (step 1, default 10)
  - **Difficulty**: Simple / Medium / Complex (radio)
- "Generate Quiz" button → calls `quiz_engine.generate_quiz()`.
- Show a spinner with staged status text while waiting (model calls can take 10–30s for
  large question counts).
- On failure (bad JSON, API error, rate limit): show the error and let the user retry or
  go back to Upload — never crash the app.

### 5.3 Quiz
- One question per screen: stem, 4 options (A–D) as radio buttons, progress bar
  (`question N of total`), running elapsed timer.
- "Next" disabled until an option is selected.
- Answers stored in `st.session_state.answers` keyed by question index as the user goes;
  no going back to previous questions in v1.
- On the last question, "Next" becomes "Finish Quiz" → transitions to Results and scores
  the attempt.

### 5.4 Results
- Score ring/metric: `X / N correct (Y%)`.
- Per-question breakdown list: stem, the user's answer, the correct answer, correct/incorrect
  icon.
- For every wrong answer, an AI-generated 1–2 sentence explanation of why the correct
  option is right (generated in the same batch call as the quiz to avoid a second round-trip
  per wrong answer — see §6.3).
- Two buttons: **Retake this quiz** (same questions, resets answers/timer) and
  **Upload a new document** (full reset to Upload stage).

## 6. AI Integration (OpenRouter)

### 6.1 Client setup
```python
from openai import OpenAI
client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=api_key)  # from st.secrets or .env
MODEL = "microsoft/phi-4"
```

### 6.2 Prompt contract
System prompt instructs the model to:
- Act as a quiz-writer grounded strictly in the supplied document text (no outside trivia).
- Produce exactly `num_questions` questions at the requested difficulty.
- Return **only** a JSON array — no prose, no markdown fences — matching this schema:

```json
[
  {
    "question": "string",
    "options": {"A": "string", "B": "string", "C": "string", "D": "string"},
    "correct_answer": "A",
    "explanation": "1-2 sentence explanation of why the correct answer is right"
  }
]
```

Difficulty guidance passed into the prompt:
- **Simple** — direct recall of facts/definitions stated on a single page.
- **Medium** — requires connecting two related points or a light inference.
- **Complex** — requires synthesizing information across multiple pages or applying a
  concept, not just recalling it.

### 6.3 Why explanations are generated up front
Generating the `explanation` field for *every* question at creation time (not just the
ones the user gets wrong) means Results never needs a second model call. Simpler, faster,
and avoids a loading spinner on the results screen.

### 6.4 Parsing & validation
Raw response text is stripped of any accidental code fences, then `json.loads`. Each
question is validated against the schema (4 options, `correct_answer` in `{A,B,C,D}`,
non-empty strings). Any question that fails validation is dropped; if fewer than 60% of
the requested questions survive, the whole generation is treated as failed and the user is
shown a retry prompt rather than a truncated quiz.

## 7. Error Handling

| Failure                                   | User-facing behavior                                      |
|--------------------------------------------|-------------------------------------------------------------|
| No API key configured                     | Blocking message on app start with setup instructions       |
| `.pdf` with no extractable text           | Error on Upload stage, stays on Upload                     |
| Password-protected `.pdf`                 | Error on Upload stage asking for an unlocked copy          |
| File > 25 MB                              | Error on Upload stage, stays on Upload                     |
| OpenRouter API error / timeout            | Error banner on Configure stage with a "Try again" button   |
| Malformed/incomplete JSON from the model  | Same as above — treated as a generation failure, auto-retry once before surfacing to user |

## 8. Setup & Run

```bash
git clone <repo>
cd quizpilot-streamlit
pip install -r requirements.txt
cp .env.example .env        # add OPENROUTER_API_KEY=sk-or-v1-...
streamlit run app.py
```

Opens at `http://localhost:8501`.

## 9. Future Extensions (out of scope for v1)
- OCR fallback (e.g. via `pytesseract`) for scanned PDFs with no text layer
- Support `.pptx` and `.docx` as additional source formats
- Per-question regenerate / edit before starting the quiz
- Export results as PDF/CSV
- Multi-user leaderboard via shared storage
