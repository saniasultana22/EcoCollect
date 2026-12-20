
import streamlit as st

COLORS = {
    "PENDING": ("#fdebd0", "#8a5a00"),
    "APPROVED": ("#d6eaf8", "#1b4f72"),
    "ASSIGNED": ("#e8daef", "#5b2c6f"),
    "IN_PROGRESS": ("#fcf3cf", "#7d6608"),
    "COMPLETED": ("#d5f5e3", "#186a3b"),
    "CANCELLED": ("#f2d7d5", "#922b21"),
}


def inject_css():
    st.markdown("""
    <style>

    /* EcoCollect Soft Green Theme */

    div.stButton > button,
    div.stFormSubmitButton > button,
    button[kind="primary"] {
        background-color: #66BB6A !important;
        color: white !important;
        border: 1px solid #66BB6A !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
        transition: all 0.2s ease-in-out;
    }

    /* Soft Green Hover */

    div.stButton > button:hover,
    div.stFormSubmitButton > button:hover,
    button[kind="primary"]:hover {
        background-color: #4CAF50 !important;
        color: white !important;
        border-color: #4CAF50 !important;
        transform: translateY(-1px);
    }

    /* Focus */

    div.stButton > button:focus,
    div.stFormSubmitButton > button:focus {
        box-shadow: 0 0 0 2px #C8E6C9 !important;
        outline: none !important;
    }

    /* Dashboard Metrics */

    div[data-testid="stMetric"] {
        background: #fff;
        padding: 14px 18px;
        border-radius: 12px;
    }

    /* Status Pills */

    .pill {
        padding: 2px 10px;
        border-radius: 12px;
        font-size: 12px;
        font-weight: 700;
        font-family: monospace;
    }

    </style>
    """, unsafe_allow_html=True)


def pill(status):
    bg, fg = COLORS.get(status, ("#eee", "#333"))
    return (
        f'<span class="pill" '
        f'style="background:{bg};color:{fg}">'
        f'{status.replace("_", " ")}</span>'
    )
