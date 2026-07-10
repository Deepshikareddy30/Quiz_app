"""
ui_stages.py
One render_* function per user-facing screen. Three screens only: Upload
(includes quiz options), Quiz (with immediate right/wrong feedback per
question), and Results. No intermediate "configure" screen and no
step-by-step status narration during generation — the user sees a single
loading state, not the pipeline behind it.
"""

import time

import streamlit as st
import streamlit.components.v1 as components

from quiz_engine import (
    Quiz,
    DeckExtractionError,
    QuizGenerationError,
    TIME_LIMIT_SECONDS,
    calculate_points,
    check_file_size,
    extract_pdf_text,
    generate_quiz,
    rank_for_points,
)


def _goto(stage: str):
    st.session_state.stage = stage
    st.rerun()


def _reset_all():
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.session_state.stage = "upload"


def _render_countdown_bar(key: str, seconds: float = TIME_LIMIT_SECONDS):
    """Purely visual, JS-driven countdown bar -- shrinks over `seconds`.
    It doesn't force-submit anything; it just gives the player a sense of
    urgency while calculate_points() (server-side, using the real elapsed
    time) does the actual scoring."""
    components.html(
        f"""
        <div style="width:100%;background:rgba(120,120,120,0.2);
                    border-radius:8px;overflow:hidden;height:8px;margin:4px 0 10px 0;">
          <div id="bar-{key}" style="height:8px;width:100%;
                    background:linear-gradient(90deg,#6C5CE7,#00C2A8);
                    transition:width 1s linear;"></div>
        </div>
        <script>
          (function() {{
            let remaining = {seconds};
            const total = {seconds};
            const bar = document.getElementById("bar-{key}");
            const timer = setInterval(function() {{
              remaining -= 1;
              if (bar) {{
                const pct = Math.max(0, (remaining / total) * 100);
                bar.style.width = pct + "%";
                if (pct < 25) {{ bar.style.background = "#FF6B6B"; }}
              }}
              if (remaining <= 0) clearInterval(timer);
            }}, 1000);
          }})();
        </script>
        """,
        height=20,
    )


# ---------------------------------------------------------------------------
# 1. Upload (file + quiz options in one screen)
# ---------------------------------------------------------------------------

def render_upload():
    st.markdown('<div class="qp-hero">', unsafe_allow_html=True)
    st.markdown('<h1 class="qp-title">Turn any PDF into a quiz</h1>', unsafe_allow_html=True)
    st.markdown(
        '<p class="qp-subtitle">Drop in a document, pick how many questions you want, '
        'and start playing.</p>',
        unsafe_allow_html=True,
    )
    st.markdown('</div>', unsafe_allow_html=True)

    uploaded = st.file_uploader(
        "PDF file",
        type=["pdf"],
        label_visibility="collapsed",
    )

    if uploaded is None:
        return

    file_bytes = uploaded.getvalue()
    try:
        check_file_size(file_bytes)
        pages_text = extract_pdf_text(file_bytes)
    except DeckExtractionError as e:
        st.error(str(e))
        return

    st.session_state.pages_text = pages_text
    st.session_state.deck_name = uploaded.name

    st.markdown(
        f'<div class="qp-card qp-card-success">📄 <b>{uploaded.name}</b> '
        f'&nbsp;·&nbsp; {len(pages_text)} pages ready</div>',
        unsafe_allow_html=True,
    )

    with st.expander("Preview extracted text"):
        for i, text in enumerate(pages_text, start=1):
            st.markdown(f"**Page {i}**")
            st.text(text if text.strip() else "(no text on this page)")

    st.markdown('<div class="qp-card">', unsafe_allow_html=True)
    col_a, col_b = st.columns(2)
    with col_a:
        num_questions = st.slider("Number of questions", min_value=5, max_value=30, value=10)
    with col_b:
        difficulty = st.select_slider("Difficulty", options=["Simple", "Medium", "Complex"], value="Medium")

    generate_clicked = st.button("Generate Quiz →", type="primary", use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

    if not generate_clicked:
        return

    api_key = st.session_state.get("api_key")
    if not api_key:
        st.error("No OpenRouter API key configured. Check your .env file.")
        return

    with st.spinner("Creating your quiz..."):
        try:
            quiz: Quiz = generate_quiz(
                api_key=api_key,
                pages_text=st.session_state.pages_text,
                num_questions=num_questions,
                difficulty=difficulty,
            )
        except QuizGenerationError as e:
            st.error(f"Couldn't generate a quiz: {e}")
            if st.button("Try again"):
                st.rerun()
            return

    st.session_state.quiz = quiz
    st.session_state.current_q = 0
    st.session_state.answers = {}
    st.session_state.submitted = False
    st.session_state.quiz_start_time = time.time()
    st.session_state.question_start_time = time.time()
    st.session_state.total_points = 0
    st.session_state.streak = 0
    st.session_state.best_streak = 0
    st.session_state.points_earned = {}
    _goto("quiz")


# ---------------------------------------------------------------------------
# 2. Quiz — one question at a time, immediate right/wrong feedback
# ---------------------------------------------------------------------------

def render_quiz():
    quiz: Quiz = st.session_state.quiz
    total = len(quiz.questions)
    idx = st.session_state.current_q
    q = quiz.questions[idx]
    submitted = st.session_state.get("submitted", False)

    st.progress((idx + (1 if submitted else 0)) / total, text=f"Question {idx + 1} of {total}")

    score_col, streak_col = st.columns(2)
    with score_col:
        st.markdown(f"🏆 **{st.session_state.total_points} pts**")
    with streak_col:
        streak = st.session_state.streak
        st.markdown(f"🔥 **{streak} streak**" if streak else "🔥 0 streak")

    st.markdown('<div class="qp-card qp-question-card">', unsafe_allow_html=True)
    st.markdown(f'<p class="qp-question">{q.question}</p>', unsafe_allow_html=True)

    if not submitted:
        _render_countdown_bar(key=f"q{idx}")

    selected = st.radio(
        "Choose an answer",
        options=list(q.options.keys()),
        format_func=lambda k: f"{k}.  {q.options[k]}",
        index=None,
        key=f"radio_{idx}",
        label_visibility="collapsed",
        disabled=submitted,
    )

    if not submitted:
        if st.button("Submit Answer", type="primary", disabled=selected is None, use_container_width=True):
            time_taken = time.time() - st.session_state.question_start_time
            was_correct = selected == q.correct_answer
            if was_correct:
                pts = calculate_points(time_taken, st.session_state.streak)
                st.session_state.streak += 1
                st.session_state.best_streak = max(st.session_state.best_streak, st.session_state.streak)
            else:
                pts = 0
                st.session_state.streak = 0
            st.session_state.total_points += pts
            st.session_state.points_earned[idx] = pts
            st.session_state.answers[idx] = selected
            st.session_state.submitted = True
            st.rerun()
    else:
        user_answer = st.session_state.answers.get(idx)
        correct = q.correct_answer
        was_correct = user_answer == correct
        pts = st.session_state.points_earned.get(idx, 0)

        if was_correct:
            st.markdown(
                f'<div class="qp-feedback qp-feedback-correct">✅ Correct! '
                f'<b>+{pts} pts</b></div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div class="qp-feedback qp-feedback-wrong">❌ Not quite — the correct '
                f'answer was <b>{correct}. {q.options[correct]}</b></div>',
                unsafe_allow_html=True,
            )
        st.caption(q.explanation)

        is_last = idx == total - 1
        btn_label = "See Results 🏁" if is_last else "Next Question →"
        if st.button(btn_label, type="primary", use_container_width=True):
            if is_last:
                _goto("results")
            else:
                st.session_state.current_q += 1
                st.session_state.submitted = False
                st.session_state.question_start_time = time.time()
                st.rerun()

    st.markdown('</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# 3. Results
# ---------------------------------------------------------------------------

def render_results():
    quiz: Quiz = st.session_state.quiz
    answers = st.session_state.answers
    total = len(quiz.questions)
    correct_count = sum(
        1 for i, q in enumerate(quiz.questions) if answers.get(i) == q.correct_answer
    )
    pct = round(100 * correct_count / total) if total else 0
    elapsed = int(time.time() - st.session_state.quiz_start_time)
    total_points = st.session_state.get("total_points", 0)
    best_streak = st.session_state.get("best_streak", 0)
    rank = rank_for_points(total_points, total)

    st.markdown('<div class="qp-hero">', unsafe_allow_html=True)
    st.markdown('<h1 class="qp-title">Results</h1>', unsafe_allow_html=True)
    st.markdown(f'<p class="qp-subtitle">{rank}</p>', unsafe_allow_html=True)
    st.markdown('</div>', unsafe_allow_html=True)

    st.markdown(
        f"""
        <div class="qp-score-row">
          <div class="qp-score-box">
            <div class="qp-score-num">{correct_count}/{total}</div>
            <div class="qp-score-label">Score</div>
          </div>
          <div class="qp-score-box">
            <div class="qp-score-num">{pct}%</div>
            <div class="qp-score-label">Accuracy</div>
          </div>
          <div class="qp-score-box">
            <div class="qp-score-num">🏆 {total_points}</div>
            <div class="qp-score-label">Points</div>
          </div>
          <div class="qp-score-box">
            <div class="qp-score-num">🔥 {best_streak}</div>
            <div class="qp-score-label">Best streak</div>
          </div>
          <div class="qp-score-box">
            <div class="qp-score-num">{elapsed // 60}m {elapsed % 60}s</div>
            <div class="qp-score-label">Time</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div class="qp-card">', unsafe_allow_html=True)
    st.markdown("#### Question breakdown")

    for i, q in enumerate(quiz.questions):
        user_answer = answers.get(i)
        was_correct = user_answer == q.correct_answer
        icon = "✅" if was_correct else "❌"

        with st.expander(f"{icon} Q{i + 1}. {q.question}"):
            for key, val in q.options.items():
                prefix = ""
                if key == q.correct_answer:
                    prefix = "🟢 "
                elif key == user_answer and not was_correct:
                    prefix = "🔴 "
                st.markdown(f"{prefix}**{key}.** {val}")

            if not was_correct:
                st.caption(f"Why: {q.explanation}")
    st.markdown('</div>', unsafe_allow_html=True)

    col1, col2 = st.columns(2)
    with col1:
        if st.button("🔁 Retake this quiz", use_container_width=True):
            st.session_state.current_q = 0
            st.session_state.answers = {}
            st.session_state.submitted = False
            st.session_state.quiz_start_time = time.time()
            st.session_state.question_start_time = time.time()
            st.session_state.total_points = 0
            st.session_state.streak = 0
            st.session_state.best_streak = 0
            st.session_state.points_earned = {}
            for i in range(total):
                st.session_state.pop(f"radio_{i}", None)
            _goto("quiz")
    with col2:
        if st.button("📤 Upload a new document", use_container_width=True):
            _reset_all()
            st.rerun()