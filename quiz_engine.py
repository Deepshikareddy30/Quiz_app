"""
quiz_engine.py
Non-UI logic: PDF text extraction, prompt construction, calling the OpenRouter API
(Microsoft Phi-4), and validating the returned quiz JSON.

Kept independent of Streamlit so it can be unit tested in isolation.
"""

import json
import re
from dataclasses import dataclass, field
from io import BytesIO

from pypdf import PdfReader
from openai import OpenAI, OpenAIError

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MODEL = "microsoft/phi-4"
MAX_FILE_MB = 25
VALID_KEYS = {"A", "B", "C", "D"}


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class QuizQuestion:
    question: str
    options: dict  # {"A": "...", "B": "...", "C": "...", "D": "..."}
    correct_answer: str
    explanation: str


@dataclass
class Quiz:
    questions: list = field(default_factory=list)
    page_count: int = 0


class QuizGenerationError(Exception):
    """Raised when Claude's output can't be turned into a usable quiz."""


class DeckExtractionError(Exception):
    """Raised when a .pdf has no usable text or is invalid."""


# ---------------------------------------------------------------------------
# PDF extraction
# ---------------------------------------------------------------------------

def extract_pdf_text(file_bytes: bytes) -> list[str]:
    """Return a list of per-page text blocks."""
    try:
        reader = PdfReader(BytesIO(file_bytes))
    except Exception as e:
        raise DeckExtractionError(f"Couldn't open this file as a .pdf: {e}")

    if reader.is_encrypted:
        try:
            reader.decrypt("")  # try an empty password first
        except Exception:
            pass
        if reader.is_encrypted:
            raise DeckExtractionError(
                "This PDF is password-protected. Please upload an unlocked copy."
            )

    pages_text = []
    for page in reader.pages:
        try:
            text = (page.extract_text() or "").strip()
        except Exception:
            text = ""
        pages_text.append(text)

    if not any(t.strip() for t in pages_text):
        raise DeckExtractionError(
            "No extractable text found in this PDF. It may be a scanned/image-only "
            "document with no text layer."
        )
    return pages_text


def check_file_size(file_bytes: bytes) -> None:
    size_mb = len(file_bytes) / (1024 * 1024)
    if size_mb > MAX_FILE_MB:
        raise DeckExtractionError(
            f"File is {size_mb:.1f} MB, which exceeds the {MAX_FILE_MB} MB limit."
        )


# ---------------------------------------------------------------------------
# Claude prompt + call
# ---------------------------------------------------------------------------

DIFFICULTY_GUIDANCE = {
    "Simple": "Direct recall of a fact or definition stated explicitly on a single page.",
    "Medium": "Requires connecting two related points from the document or a light inference.",
    "Complex": "Requires synthesizing information across multiple pages or applying a "
               "concept rather than just recalling it.",
}

SYSTEM_PROMPT = """You are a quiz-writing assistant. You generate multiple-choice quiz \
questions strictly grounded in the document content provided by the user. Never invent facts \
that aren't supported by the document, and never pull in outside trivia.

Respond with ONLY a raw JSON array — no markdown code fences, no prose before or after. \
Each element must match this exact schema:

[
  {
    "question": "string",
    "options": {"A": "string", "B": "string", "C": "string", "D": "string"},
    "correct_answer": "A",
    "explanation": "1-2 sentence explanation of why the correct answer is right"
  }
]

Requirements:
- Exactly the number of questions requested.
- Exactly 4 options per question, keyed A/B/C/D.
- "correct_answer" must be one of "A", "B", "C", "D".
- Distractors (wrong options) must be plausible, not obviously silly.
- Every question must be answerable from the provided document text alone."""


def _build_user_prompt(pages_text: list[str], num_questions: int, difficulty: str) -> str:
    doc_text = "\n\n".join(f"--- Page {i+1} ---\n{t}" for i, t in enumerate(pages_text) if t.strip())
    guidance = DIFFICULTY_GUIDANCE.get(difficulty, DIFFICULTY_GUIDANCE["Medium"])
    return (
        f"Generate exactly {num_questions} multiple-choice questions at '{difficulty}' "
        f"difficulty.\nDifficulty guidance: {guidance}\n\n"
        f"Document content:\n\n{doc_text}"
    )


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _validate_question(raw: dict) -> QuizQuestion | None:
    try:
        question = raw["question"].strip()
        options = raw["options"]
        correct = raw["correct_answer"].strip().upper()
        explanation = raw.get("explanation", "").strip()

        if not question or not explanation:
            return None
        if set(options.keys()) != VALID_KEYS:
            return None
        if any(not str(v).strip() for v in options.values()):
            return None
        if correct not in VALID_KEYS:
            return None

        return QuizQuestion(
            question=question,
            options={k: options[k].strip() for k in ["A", "B", "C", "D"]},
            correct_answer=correct,
            explanation=explanation,
        )
    except (KeyError, AttributeError, TypeError):
        return None


def _parse_quiz_response(raw_text: str, requested: int) -> list[QuizQuestion]:
    cleaned = _strip_code_fences(raw_text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise QuizGenerationError(f"Claude didn't return valid JSON: {e}")

    if not isinstance(data, list):
        raise QuizGenerationError("Expected a JSON array of questions.")

    questions = [q for raw in data if (q := _validate_question(raw)) is not None]

    if len(questions) < max(1, int(requested * 0.6)):
        raise QuizGenerationError(
            f"Only {len(questions)}/{requested} questions came back valid — generation "
            "quality was too low."
        )
    return questions


def generate_quiz(
    api_key: str,
    pages_text: list[str],
    num_questions: int,
    difficulty: str,
    retry_once: bool = True,
) -> Quiz:
    """Call Phi-4 (via OpenRouter) to generate a validated quiz. Retries once on failure."""
    client = OpenAI(base_url=OPENROUTER_BASE_URL, api_key=api_key)
    user_prompt = _build_user_prompt(pages_text, num_questions, difficulty)

    try:
        response = client.chat.completions.create(
            model=MODEL,
            max_tokens=4096,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        )
        raw_text = response.choices[0].message.content or ""
        questions = _parse_quiz_response(raw_text, num_questions)
        return Quiz(questions=questions, page_count=len(pages_text))

    except (OpenAIError, QuizGenerationError) as e:
        if retry_once:
            return generate_quiz(api_key, pages_text, num_questions, difficulty, retry_once=False)
        raise QuizGenerationError(f"Quiz generation failed: {e}")


# ---------------------------------------------------------------------------
# Speed-scoring (gamification)
# ---------------------------------------------------------------------------
# Pure, UI-free scoring logic so it stays unit-testable like the rest of this
# module. The UI layer (ui_stages.py) just calls calculate_points() and
# rank_for_points() and stores the results in session_state.

TIME_LIMIT_SECONDS = 20.0     # soft per-question window used for the speed bonus
POINTS_BASE_MAX = 100
POINTS_BASE_MIN = 10
STREAK_BONUS_PER = 10
STREAK_BONUS_CAP = 5          # streak stops adding bonus points past this

RANKS = [
    (0.90, "🏆 Quiz Legend"),
    (0.70, "🥇 Quiz Master"),
    (0.50, "🥈 Sharp Shooter"),
    (0.25, "🥉 Rookie"),
    (0.0, "🌱 Just Getting Started"),
]


def calculate_points(time_taken: float, streak: int, time_limit: float = TIME_LIMIT_SECONDS) -> int:
    """Points for a correct answer: faster answers score more, and an
    unbroken streak of correct answers adds a bonus. `streak` is the number
    of consecutive correct answers *before* this one, so the bonus rewards
    momentum. Call this only for correct answers -- wrong answers score 0."""
    time_taken = max(0.0, time_taken)
    ratio = max(0.0, (time_limit - time_taken) / time_limit)
    base = int(POINTS_BASE_MIN + ratio * (POINTS_BASE_MAX - POINTS_BASE_MIN))
    streak_bonus = min(streak, STREAK_BONUS_CAP) * STREAK_BONUS_PER
    return base + streak_bonus


def max_possible_points(num_questions: int) -> int:
    """Upper bound used to scale a run's total score into a rank (0-1)."""
    return num_questions * (POINTS_BASE_MAX + STREAK_BONUS_CAP * STREAK_BONUS_PER)


def rank_for_points(total_points: int, num_questions: int) -> str:
    if num_questions <= 0:
        return RANKS[-1][1]
    pct = total_points / max_possible_points(num_questions)
    for threshold, label in RANKS:
        if pct >= threshold:
            return label
    return RANKS[-1][1]