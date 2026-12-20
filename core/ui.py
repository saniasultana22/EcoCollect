import streamlit as st

COLORS = {"PENDING": ("#fdebd0", "#8a5a00"), "APPROVED": ("#d6eaf8", "#1b4f72"), "ASSIGNED": ("#e8daef", "#5b2c6f"),
          "IN_PROGRESS": ("#fcf3cf", "#7d6608"), "COMPLETED": ("#d5f5e3", "#186a3b"), "CANCELLED": ("#f2d7d5", "#922b21")}


def inject_css():
    st.markdown("""<style>
    .pill{padding:2px 10px;border-radius:12px;font-size:12px;font-weight:700;font-family:monospace}
    div[data-testid="stMetric"]{background:#fff;padding:14px 18px;border-radius:12px}
    </style>""", unsafe_allow_html=True)


def pill(status):
    bg, fg = COLORS.get(status, ("#eee", "#333"))
    return f'<span class="pill" style="background:{bg};color:{fg}">{status.replace("_", " ")}</span>'
