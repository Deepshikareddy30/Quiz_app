# 🧠 QuizPilot (Streamlit Edition)

Turn any PDF document into an interactive, scored multiple-choice quiz — powered by
Microsoft Phi-4 via [OpenRouter](https://openrouter.ai). A single Streamlit app, no
separate frontend/backend.

See [`spec.md`](spec.md) for the full design spec.

## Setup

```bash
pip install -r requirements.txt
# .env already exists with a placeholder key — replace it with your real OpenRouter key
streamlit run app.py
```

Edit `.env` and set your key:

```
OPENROUTER_API_KEY=sk-or-v1-...
```

Get a key at [openrouter.ai/keys](https://openrouter.ai/keys). `.env` is already listed
in `.gitignore` so your real key won't get committed.

Opens at `http://localhost:8501`.

Alternatively, put the key in `.streamlit/secrets.toml`:

```toml
OPENROUTER_API_KEY = "sk-or-v1-..."
```

## How it works

1. **Upload** — drop in a `.pdf`, text is extracted from every page.
2. **Configure** — pick 5–30 questions and a difficulty (Simple / Medium / Complex).
3. **Quiz** — one question at a time, A–D options, progress bar + timer.
4. **Results** — score, per-question breakdown, and an AI explanation for every question
   you got wrong.

> Note: only PDFs with a real text layer are supported. Scanned/image-only PDFs (no
> selectable text) will be rejected on upload — see spec.md §9 for a planned OCR fallback.

## Model

Quiz generation calls `microsoft/phi-4` through OpenRouter's OpenAI-compatible API
(`https://openrouter.ai/api/v1`). To use a different OpenRouter model, change the `MODEL`
constant at the top of `quiz_engine.py`.

## Project structure

```
app.py             # entry point, sidebar, stage router
quiz_engine.py      # pdf extraction + OpenRouter prompt/call/validation (no Streamlit deps)
ui_stages.py        # render_upload / render_configure / render_quiz / render_results
requirements.txt
.env                # your real key goes here (gitignored)
.env.example
.gitignore
.streamlit/config.toml
```
