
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

    /* EcoCollect Original Theme */
    .stApp {
        background-color: #F4F3EF;
        color: #25352D;
    }

    /* Headings */
    h1, h2, h3, h4 {
        color: #1B4034 !important;
    }

    /* All Buttons */
    .stButton > button,
    .stFormSubmitButton > button,
    button[data-testid="stBaseButton-primary"] {
        background-color: #1B4034 !important;
        color: white !important;
        border: 1px solid #1B4034 !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
    }

    /* Button Hover */
    .stButton > button:hover,
    .stFormSubmitButton > button:hover,
    button[data-testid="stBaseButton-primary"]:hover {
        background-color: #2E7657 !important;
        color: white !important;
        border-color: #2E7657 !important;
    }

    /* Tabs */
    button[data-baseweb="tab"] {
        color: #35483D !important;
    }

    button[data-baseweb="tab"][aria-selected="true"] {
        color: #1B4034 !important;
    }

    div[data-baseweb="tab-highlight"] {
        background-color: #2E7657 !important;
    }

    /* Links */
    a {
        color: #2E7657 !important;
    }

    a:hover {
        color: #1B4034 !important;
    }

    /* Input Focus */
    input:focus,
    textarea:focus {
        border-color: #2E7657 !important;
        box-shadow: 0 0 0 1px #2E7657 !important;
    }

    /* Sidebar */
    section[data-testid="stSidebar"] {
        background-color: #EFEEE8;
    }

    /* Metrics */
    div[data-testid="stMetric"] {
        background: #FFFFFF;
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
