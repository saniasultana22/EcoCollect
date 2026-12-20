"""ADMIN page: manage any number of pickup agents (create, edit, activate/deactivate, reset password)."""
import pandas as pd
import streamlit as st
from core import agents
from views import components as cp


def _aid():
    return st.session_state.user["id"]


def _try(fn, ok, rerun=True):
    try:
        res = fn()
    except (agents.AgentError, PermissionError) as e:
        cp.flash(str(e), "error")
        res = None
    else:
        cp.flash(ok if not callable(ok) else ok(res))
    if rerun:
        st.rerun()
    return res


def agents_management():
    st.title("👥 Agent management")
    cp.show_flash()
    allr = agents.list_agents()
    t1, t2, t3 = st.tabs(["All agents", "➕ Add agent", "✏️ Edit · activate · reset password"])

    with t1:
        m = st.columns(4)
        m[0].metric("Agents", len(allr))
        m[1].metric("Active", sum(a["active"] == 1 for a in allr))
        m[2].metric("Inactive", sum(a["active"] != 1 for a in allr))
        m[3].metric("Open pickups", sum(a["open_pickups"] for a in allr))
        f1, f2 = st.columns([3, 2])
        text = f1.text_input("Search agents", placeholder="Name, login ID, phone, area...", key="ag_search")
        stat = f2.radio("Show", ["All", "Active", "Inactive"], horizontal=True, key="ag_filter")
        t = (text or "").strip().lower()
        rows = [a for a in allr if (stat == "All" or (stat == "Active") == (a["active"] == 1))
                and (not t or t in " ".join(str(a[k] or "") for k in ("name", "login_id", "phone", "service_area", "vehicle_no")).lower())]
        if not allr:
            st.info("No agents yet - add the first one in the next tab.")
        elif not rows:
            st.info("No agents match this filter.")
        else:
            df = pd.DataFrame(rows).assign(status=lambda d: d.active.map({1: "Active"}).fillna("Inactive"))
            st.dataframe(df[["id", "name", "login_id", "phone", "service_area", "vehicle_no", "status", "open_pickups", "completed", "created_at"]], hide_index=True)

    with t2:
        st.caption("Each agent gets their own login. They can sign in immediately on the 'Pickup Agent' tab of the login page.")
        n = st.session_state.setdefault("add_agent_n", 0)   # new form key after success = empty form; errors keep the typed values
        with st.form(f"add_agent_{n}"):
            a, b = st.columns(2)
            name = a.text_input("Full name")
            login_id = b.text_input("Login ID (email or username)")
            c, d = st.columns(2)
            phone = c.text_input("Phone number")
            area = d.text_input("Service area (optional)")
            e, f = st.columns(2)
            vehicle = e.text_input("Vehicle number (optional)")
            active = f.checkbox("Account active", value=True)
            pw1 = st.text_input("Password (min 8 characters, letters and numbers)", type="password")
            pw2 = st.text_input("Confirm password", type="password")
            go = st.form_submit_button("Create agent", type="primary")
        if go:
            if pw1 != pw2:
                st.error("The two passwords do not match.")
            else:
                try:
                    agents.create(_aid(), name, login_id, phone, pw1, area, vehicle, active)
                except (agents.AgentError, PermissionError) as e:
                    st.error(str(e))
                else:
                    st.session_state["add_agent_n"] = n + 1
                    cp.flash(f"Agent '{name.strip()}' created. Login ID: {login_id.strip().lower()} - share the password with them securely.")
                    st.rerun()

    with t3:
        if not allr:
            st.info("No agents to edit yet.")
            return
        sel = st.selectbox("Agent", allr, format_func=lambda a: f"{a['name']} ({a['login_id']})" + ("" if a["active"] == 1 else " - inactive"), key="ag_sel")
        k = sel["id"]
        st.markdown("**Details**")
        with st.form(f"edit_agent_{k}"):
            a, b = st.columns(2)
            name = a.text_input("Full name", value=sel["name"], key=f"en{k}")
            login_id = b.text_input("Login ID (email or username)", value=sel["login_id"], key=f"el{k}")
            c, d, e = st.columns(3)
            phone = c.text_input("Phone number", value=sel["phone"] or "", key=f"ep{k}")
            area = d.text_input("Service area", value=sel["service_area"] or "", key=f"ea{k}")
            vehicle = e.text_input("Vehicle number", value=sel["vehicle_no"] or "", key=f"ev{k}")
            if st.form_submit_button("💾 Save details"):
                _try(lambda: agents.update(_aid(), k, name, login_id, phone, area, vehicle), "Agent details saved.")
        st.markdown("**Account status**")
        if sel["active"] == 1:
            st.write(f"This agent is **active** and has {sel['open_pickups']} open pickup(s).")
            if sel["open_pickups"]:
                st.warning("Deactivating does not move their open pickups. Reassign them from the Pickups page afterwards.")
            ok = st.checkbox("I understand: this agent will no longer be able to log in or receive pickups", key=f"cd{k}")
            if st.button("⛔ Deactivate agent", disabled=not ok, key=f"deact{k}"):
                def _deact():
                    open_ = agents.set_active(_aid(), k, False)
                    return open_
                _try(_deact, lambda o: f"{sel['name']} deactivated." + (f" {len(o)} open pickup(s) need reassigning: " + ", ".join(f"#{x['id']}" for x in o) if o else ""))
        else:
            st.write("This agent is **inactive**: they cannot log in and cannot be assigned pickups.")
            if st.button("✅ Activate agent", key=f"act{k}"):
                _try(lambda: agents.set_active(_aid(), k, True), f"{sel['name']} is active again and can log in.")
        st.markdown("**Reset credentials**")
        rn = st.session_state.setdefault(f"reset_n_{k}", 0)
        with st.form(f"reset_pw_{k}_{rn}"):
            p1 = st.text_input("New password (min 8 characters, letters and numbers)", type="password")
            p2 = st.text_input("Confirm new password", type="password")
            go = st.form_submit_button("🔑 Reset password")
        if go:
            if p1 != p2:
                st.error("The two passwords do not match.")
            else:
                try:
                    agents.reset_password(_aid(), k, p1)
                except (agents.AgentError, PermissionError) as e:
                    st.error(str(e))
                else:
                    st.session_state[f"reset_n_{k}"] = rn + 1
                    cp.flash(f"Password reset for {sel['name']}. Share it with them securely; the old password no longer works.")
                    st.rerun()
