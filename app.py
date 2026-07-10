"""
app.py
Entry point: page config, theme CSS, API key resolution, and the stage router.
Run with: streamlit run app.py
"""

import os

import streamlit as st
from dotenv import load_dotenv

from ui_stages import render_upload, render_quiz, render_results

load_dotenv()

st.set_page_config(page_title="QuizPilot", page_icon="🧠", layout="centered")

# ---------------------------------------------------------------------------
# Theme — "Embers" palette: navy #41436A, wine #984063, coral-red #F64668,
# peach #FE9677. Applied as a soft gradient background with blurred accent
# blobs, themed cards/buttons, and Streamlit's own chrome (menu, footer,
# running-status ticker) hidden so nothing reveals internal app mechanics.
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    #MainMenu, footer, header {visibility: hidden;}
    div[data-testid="stStatusWidget"] {visibility: hidden;}
    div[data-testid="stToolbar"] {visibility: hidden;}

    .stApp {
        background: radial-gradient(circle at 15% 10%, rgba(254,150,119,0.18), transparent 40%),
                    radial-gradient(circle at 85% 0%, rgba(152,64,99,0.35), transparent 45%),
                    radial-gradient(circle at 90% 90%, rgba(246,70,104,0.15), transparent 40%),
                    linear-gradient(160deg, #2C2E4D 0%, #41436A 55%, #392C4C 100%);
        background-attachment: fixed;
        color: #F5F0EC;
    }

    .block-container {
        max-width: 720px;
        padding-top: 3rem;
    }

    .qp-hero { text-align: center; margin-bottom: 1.75rem; }
    .qp-title {
        font-size: 2.3rem;
        font-weight: 800;
        background: linear-gradient(90deg, #FE9677, #F64668);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.3rem;
    }
    .qp-subtitle { color: #C9C6DA; font-size: 1.02rem; }

    .qp-card {
        background: rgba(255,255,255,0.05);
        border: 1px solid rgba(255,255,255,0.08);
        backdrop-filter: blur(6px);
        border-radius: 16px;
        padding: 1.4rem 1.5rem;
        margin: 1rem 0;
        box-shadow: 0 8px 24px rgba(0,0,0,0.25);
    }
    .qp-card-success {
        border-color: rgba(254,150,119,0.4);
        color: #FFE3D6;
        font-size: 0.98rem;
    }

    .qp-question-card { padding-top: 1.6rem; }
    .qp-question { font-size: 1.25rem; font-weight: 700; color: #FFF6F0; margin-bottom: 0.6rem; }

    .qp-feedback {
        border-radius: 12px;
        padding: 0.8rem 1rem;
        margin: 0.8rem 0 0.4rem 0;
        font-weight: 600;
    }
    .qp-feedback-correct { background: rgba(90, 200, 140, 0.18); color: #8DE8B4; }
    .qp-feedback-wrong { background: rgba(246, 70, 104, 0.18); color: #FF9CAF; }

    .qp-score-row { display: flex; gap: 0.9rem; margin-bottom: 1rem; }
    .qp-score-box {
        flex: 1;
        text-align: center;
        background: rgba(255,255,255,0.05);
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 16px;
        padding: 1.1rem 0.5rem;
    }
    .qp-score-num { font-size: 1.7rem; font-weight: 800; color: #FE9677; }
    .qp-score-label { color: #C9C6DA; font-size: 0.85rem; margin-top: 0.2rem; }

    .stButton > button {
        background: linear-gradient(90deg, #F64668, #984063);
        color: white;
        border: none;
        border-radius: 12px;
        font-weight: 600;
        padding: 0.6rem 1.2rem;
        transition: transform 0.15s ease, box-shadow 0.15s ease;
    }
    .stButton > button:hover {
        transform: translateY(-1px);
        box-shadow: 0 6px 16px rgba(246,70,104,0.35);
        color: white;
    }
    .stButton > button:disabled {
        background: rgba(255,255,255,0.08);
        color: rgba(255,255,255,0.35);
    }

    [data-testid="stFileUploaderDropzone"] {
        background: rgba(255,255,255,0.04);
        border: 1.5px dashed rgba(254,150,119,0.45);
        border-radius: 16px;
    }

    .stProgress > div > div > div > div {
        background: linear-gradient(90deg, #FE9677, #F64668);
    }

    .qp-topbar {
        font-size: 0.95rem;
        color: #C9C6DA;
        letter-spacing: 0.02em;
        margin-bottom: 1.2rem;
    }
    .qp-topbar b { color: #FFE3D6; }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown('<div class="qp-topbar">🧠 <b>QuizPilot</b></div>', unsafe_allow_html=True)

# --- API key resolution: Streamlit secrets > environment variable ---------
def _get_secret_key():
    try:
        return st.secrets.get("OPENROUTER_API_KEY", None)
    except Exception:
        return None


if "api_key" not in st.session_state:
    st.session_state.api_key = _get_secret_key() or os.getenv("OPENROUTER_API_KEY")

if "stage" not in st.session_state:
    st.session_state.stage = "upload"

if not st.session_state.api_key:
    st.markdown(
        '<p class="qp-subtitle" style="text-align:center;">PDF → interactive quiz, '
        'powered by Phi-4 via OpenRouter.</p>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="qp-card">🔑 <b>No API key found.</b><br><br>'
        "Add your OpenRouter key to a <code>.env</code> file:<br>"
        "<code>OPENROUTER_API_KEY=sk-or-v1-...</code></div>",
        unsafe_allow_html=True,
    )
    st.stop()

# --- Router ------------------------------------------------------------
stage = st.session_state.stage

if stage == "upload":
    render_upload()
elif stage == "quiz":
    render_quiz()
elif stage == "results":
    render_results()
else:
    st.session_state.stage = "upload"
    st.rerun()
