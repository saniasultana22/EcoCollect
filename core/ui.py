
import streamlit as st

COLORS = {
    "PENDING": ("#FCE8C5", "#8A5A00"),
    "APPROVED": ("#DCEAF5", "#245477"),
    "ASSIGNED": ("#E9DDF0", "#654477"),
    "IN_PROGRESS": ("#FFF1C9", "#806000"),
    "COMPLETED": ("#D8F0DF", "#216642"),
    "CANCELLED": ("#F5DEDA", "#994B40"),
}


def inject_css():
    st.markdown("""
    <style>

    :root {
        --primary-color: #247653 !important;
        --secondary-background-color: #EFEEE8 !important;
    }

    /* Main application */
    .stApp {
        background-color: #F4F3EF !important;
        color: #263B30 !important;
    }

    /* All headings */
    h1, h2, h3, h4, h5, h6 {
        color: #1B4034 !important;
    }

    /* General text */
    .stApp p,
    .stApp label,
    .stApp span,
    .stApp li {
        color: #35483D;
    }

    /* All buttons */
    .stButton button,
    .stFormSubmitButton button,
    button[data-testid="stBaseButton-primary"],
    button[kind="primary"] {
        background-color: #247653 !important;
        color: #FFFFFF !important;
        border: 1px solid #247653 !important;
        border-radius: 8px !important;
    }

    /* Button hover */
    .stButton button:hover,
    .stFormSubmitButton button:hover,
    button[data-testid="stBaseButton-primary"]:hover {
        background-color: #398B65 !important;
        border-color: #398B65 !important;
        color: #FFFFFF !important;
    }

    /* Tabs */
    button[data-baseweb="tab"],
    button[data-baseweb="tab"] * {
        color: #247653 !important;
    }

    button[data-baseweb="tab"][aria-selected="true"],
    button[data-baseweb="tab"][aria-selected="true"] * {
        color: #175438 !important;
    }

    div[data-baseweb="tab-highlight"],
    div[data-baseweb="tab-border"] {
        background-color: #398B65 !important;
    }

    /* Navigation links */
    a,
    a:visited,
    a:hover {
        color: #247653 !important;
    }

    /* Sidebar navigation */
    section[data-testid="stSidebar"] {
        background-color: #EFEEE8 !important;
    }

    section[data-testid="stSidebar"] a {
        color: #247653 !important;
    }

    /* Input fields */
    input:focus,
    textarea:focus,
    div[data-baseweb="input"]:focus-within,
    div[data-baseweb="textarea"]:focus-within,
    div[data-baseweb="select"]:focus-within {
        border-color: #398B65 !important;
        box-shadow: 0 0 0 1px #398B65 !important;
    }

    /* Checkboxes and radio */
    input[type="checkbox"],
    input[type="radio"] {
        accent-color: #247653 !important;
    }

    /* Select boxes */
    div[data-baseweb="select"] {
        border-color: #D1D8D0 !important;
    }

    /* Metrics */
    div[data-testid="stMetric"] {
        background-color: #FFFFFF !important;
        padding: 14px 18px;
        border-radius: 12px;
        border: 1px solid #E0E5DD;
    }

    /* Forms and cards */
    div[data-testid="stForm"] {
        border-color: #D8DED6 !important;
        border-radius: 12px;
    }

    /* Dataframes */
    div[data-testid="stDataFrame"] {
        border: 1px solid #D8DED6;
        border-radius: 10px;
    }

    /* Status badges */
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
    bg, fg = COLORS.get(status, ("#EEEEEE", "#333333"))

    return (
        f'<span class="pill" '
        f'style="background:{bg};color:{fg}">'
        f'{status.replace("_", " ")}</span>'
    )
