
"""EcoCollect - Smart E-Waste Pickup with Instant Rewards (Streamlit entry point)."""

import streamlit as st
from core import auth, db, ui
from views import admin, admin_agents, admin_rewards, agent, chat, user

st.set_page_config(page_title="EcoCollect", page_icon="♻️", layout="wide")

db.init_db()
ui.inject_css()


# --------------------------------------------------
# THEME FIX: DARK MODE AND LIGHT MODE
# --------------------------------------------------

st.markdown("""
<style>

/* Dashboard metric cards */
[data-testid="stMetric"] {
    background-color: var(--secondary-background-color) !important;
    color: var(--text-color) !important;
    padding: 20px !important;
    border-radius: 12px !important;
    border: 1px solid rgba(128, 128, 128, 0.2) !important;
}

/* Metric labels */
[data-testid="stMetricLabel"],
[data-testid="stMetricLabel"] p {
    color: var(--text-color) !important;
}

/* Metric values */
[data-testid="stMetricValue"],
[data-testid="stMetricValue"] div {
    color: var(--text-color) !important;
}

/* Metric delta text */
[data-testid="stMetricDelta"] {
    color: var(--text-color) !important;
}

</style>
""", unsafe_allow_html=True)


# --------------------------------------------------
# LOGIN SCREEN
# --------------------------------------------------

def login_screen():
    st.title("♻️ EcoCollect")
    st.caption("Smart E-Waste Pickup with Instant Rewards")

    notice = st.session_state.pop("_login_notice", None)

    if notice:
        st.warning(notice)

    _, mid, _ = st.columns([1, 2, 1])

    with mid:
        tabs = st.tabs(["User", "Pickup Agent", "Admin", "Create account"])

        for tab, role in zip(tabs[:3], ["USER", "AGENT", "ADMIN"]):
            with tab, st.form(f"login_{role}"):

                email = st.text_input(
                    "Login ID (email or username)" if role == "AGENT" else "Email",
                    key=f"e_{role}"
                )

                pw = st.text_input(
                    "Password",
                    type="password",
                    key=f"p_{role}"
                )

                if st.form_submit_button("Log in", type="primary"):
                    u, err = auth.authenticate(email, pw, role)

                    if u:
                        st.session_state.user = u
                        st.rerun()

                    st.error(err)

        with tabs[3], st.form("register"):

            n = st.text_input("Full name")
            e = st.text_input("Email")
            ph = st.text_input("Phone")
            p = st.text_input("Password (min 6 chars)", type="password")

            if st.form_submit_button("Register"):
                uid, err = auth.register(n, e, ph, p)

                if err:
                    st.error(err)
                else:
                    st.success("Account created - log in from the 'User' tab.")


# --------------------------------------------------
# AUTHENTICATION
# --------------------------------------------------

if not auth.session_user(st.session_state.get("user")):

    # Also catches deleted / deactivated accounts and role changes
    if auth.is_deactivated(st.session_state.get("user")):
        st.session_state["_login_notice"] = auth.INACTIVE_MSG

    st.session_state.pop("user", None)

    login_screen()
    st.stop()


# --------------------------------------------------
# ROLE-BASED NAVIGATION
# --------------------------------------------------

role = st.session_state.user["role"]

P = st.Page

menus = {

    "USER": [
        P(user.dashboard, title="Dashboard", icon="🏠",
          url_path="dashboard", default=True),

        P(user.book_pickup, title="Book Pickup", icon="📦",
          url_path="book"),

        P(user.history, title="History", icon="🕘",
          url_path="history"),

        P(user.rewards_page, title="Rewards", icon="⭐",
          url_path="rewards"),

        P(chat.recycling_assistant, title="AI Assistant", icon="🤖",
          url_path="assistant")
    ],

    "AGENT": [
        P(agent.my_pickups, title="My Pickups", icon="🚚",
          url_path="mypickups", default=True),

        P(agent.verify_pickup, title="Verify (QR)", icon="✅",
          url_path="verify"),

        P(agent.my_account, title="My Account", icon="👤",
          url_path="account")
    ],

    "ADMIN": [
        P(admin.manage_pickups, title="Pickups", icon="📋",
          url_path="pickups", default=True),

        P(admin.analytics, title="Analytics", icon="📊",
          url_path="analytics"),

        P(admin_rewards.rewards_management, title="Rewards", icon="🎁",
          url_path="rewards-admin"),

        P(admin_agents.agents_management, title="Agents", icon="👥",
          url_path="agents")
    ]
}


# Lets pages switch to each other (e.g. My Pickups -> Verify)
st.session_state["_pages"] = {
    p.url_path: p for p in menus[role]
}


# --------------------------------------------------
# SIDEBAR
# --------------------------------------------------

with st.sidebar:

    st.markdown(
        f"**{st.session_state.user['name']}**  \n`{role}`"
    )

    if st.button("Logout"):
        st.session_state.clear()
        st.rerun()


# --------------------------------------------------
# RUN APPLICATION
# --------------------------------------------------

st.navigation(menus[role]).run()
