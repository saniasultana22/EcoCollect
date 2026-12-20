"""Pages for the AGENT role: only the pickups assigned to the signed-in agent, QR verification, own account."""
import os
import re
from datetime import date
import pandas as pd
import streamlit as st
from core import auth, db, pickups, qr, rewards, ui
from views import components as cp

CONDS = rewards.CONDITIONS
BASE = "SELECT p.*, u.name AS customer, u.phone AS customer_phone FROM pickups p JOIN users u ON u.id=p.user_id "
STATUS_OPTIONS = ["ASSIGNED", "IN_PROGRESS", "COMPLETED", "CANCELLED"]
DATE_OPTIONS = ["Any date", "Today", "Upcoming (after today)", "Past (before today)"]


def _aid():
    return st.session_state.user["id"]


def _mine(aid, statuses=None):
    sql, params = BASE + "WHERE p.agent_id=?", [aid]
    if statuses:
        sql += f" AND p.status IN ({','.join('?' * len(statuses))})"
        params += list(statuses)
    return db.query(sql + " ORDER BY p.pickup_date, p.id", params)


def _tel(phone):
    return re.sub(r"[^\d+]", "", phone or "")


def _card(p, aid):
    with st.container(border=True):
        a, b = st.columns([5, 2])
        a.markdown(
            f"**Pickup #{p['id']} · {p['customer']}**  \n"
            f"📞 [{p['customer_phone'] or '-'}](tel:{_tel(p['customer_phone'])})  \n"
            f"📍 {p['address']} ({p['area'] or '-'})  \n"
            f"🗓️ {p['pickup_date']} · {p['slot']}  \n"
            f"📦 {p['category']} · Brand: {p['brand'] or '-'} · Qty: {p['quantity']} · Condition: {p['condition']}")
        if p["description"]:
            a.caption(f"Description: {p['description']}")
        b.markdown(ui.pill(p["status"]), unsafe_allow_html=True)
        if p["status"] == "COMPLETED":
            b.caption(f"{p['points_awarded']} pts · {(p['weight_kg'] or 0):.2f} kg")
        if p["status"] == "ASSIGNED" and b.button("▶ Start pickup", key=f"start{p['id']}"):
            try:
                pickups.start(p["id"], aid)
                cp.flash(f"Pickup #{p['id']} started.")
            except (pickups.WorkflowError, PermissionError) as e:
                cp.flash(str(e), "error")
            st.rerun()
        if p["status"] in ("ASSIGNED", "IN_PROGRESS") and b.button("✅ Verify QR & complete", key=f"vq{p['id']}", type="primary"):
            st.session_state["verify_pid"] = p["id"]
            cp.go("verify")
        with st.expander("View details"):
            c1, c2 = st.columns([1, 3])
            if p["photo_path"] and os.path.exists(p["photo_path"]):
                c1.image(p["photo_path"], caption="Customer photo", width=160)
            with c2:
                st.write(f"**Customer:** {p['customer']} · {p['customer_phone'] or '-'}")
                st.write(f"**Address:** {p['address']} ({p['area'] or '-'})")
                st.write(f"**Scheduled:** {p['pickup_date']} · {p['slot']}")
                st.write(f"**E-waste:** {p['category']} · {p['brand'] or '-'} · ×{p['quantity']} · {p['condition']}")
                if p["description"]:
                    st.write(f"**Description:** {p['description']}")
                if p["status"] == "COMPLETED":
                    st.success(f"Completed {p['completed_at']} via {p['verify_method']} · {p['points_awarded']} points · {(p['weight_kg'] or 0):.2f} kg")
                if p["status"] == "CANCELLED" and p["cancel_reason"]:
                    st.write(f"**Cancelled:** {p['cancel_reason']}")
                cp.map_link(pickups.address_text(p))
            ev = pickups.events(p["id"])
            if ev:
                st.dataframe(pd.DataFrame(ev)[["created_at", "action", "by", "note"]], hide_index=True)


def my_pickups():
    aid = _aid()
    st.title("🚚 My pickups")
    cp.show_flash()
    rows = _mine(aid)
    today = date.today().isoformat()
    m = st.columns(4)
    m[0].metric("Assigned", sum(r["status"] == "ASSIGNED" for r in rows))
    m[1].metric("In progress", sum(r["status"] == "IN_PROGRESS" for r in rows))
    m[2].metric("Completed today", sum(r["status"] == "COMPLETED" and (r["completed_at"] or "")[:10] == today for r in rows))
    m[3].metric("Total completed", sum(r["status"] == "COMPLETED" for r in rows))
    f1, f2, f3 = st.columns([3, 2, 2])
    text = f1.text_input("Search", placeholder="Pickup ID, customer, address, category...")
    sts = f2.multiselect("Status", STATUS_OPTIONS, default=["ASSIGNED", "IN_PROGRESS"])
    dsel = f3.selectbox("Pickup date", DATE_OPTIONS)
    t = (text or "").strip().lower().lstrip("#")
    shown = []
    for r in rows:
        if sts and r["status"] not in sts:
            continue
        if dsel == "Today" and r["pickup_date"] != today:
            continue
        if dsel.startswith("Upcoming") and not r["pickup_date"] > today:
            continue
        if dsel.startswith("Past") and not r["pickup_date"] < today:
            continue
        if t and t not in " ".join(str(r[k] or "") for k in ("id", "customer", "address", "area", "category", "brand")).lower():
            continue
        shown.append(r)
    if not rows:
        st.info("No pickups have been assigned to you yet. New assignments appear here.")
        return
    if not shown:
        st.info("No pickups match these filters.")
        return
    st.caption(f"{len(shown)} pickup(s) shown")
    for p in shown:
        _card(p, aid)


def verify_pickup():
    aid = _aid()
    st.title("✅ Verify pickup (QR)")
    cp.show_flash()
    mine = _mine(aid, ("ASSIGNED", "IN_PROGRESS"))
    if not mine:
        st.info("You have no assigned pickups waiting for verification right now. You can still scan a code to check its status.")
    want = st.session_state.get("verify_pid")
    opts = [None] + mine
    idx = next((i for i, r in enumerate(opts) if r and r["id"] == want), 0)
    chosen = st.selectbox("Which pickup are you verifying?", opts, index=idx,
                          format_func=lambda r: "Any of my pickups (detect from the QR code)" if r is None else f"#{r['id']} · {r['customer']} · {r['category']} ×{r['quantity']} · {r['pickup_date']}")
    expected = chosen["id"] if chosen else None
    n = st.session_state.setdefault("scan_n", 0)
    t1, t2, t3 = st.tabs(["📷 Scan", "🖼️ Upload QR image", "⌨️ Enter code"])
    token = None
    with t1:
        shot = st.camera_input("Point the camera at the customer's QR code (fill the frame)", key=f"cam{n}")
        if shot:
            token = qr.decode(shot.getvalue())
            if not token:
                st.warning("No QR code detected - move closer, avoid glare, or use the other tabs.")
    with t2:
        f = st.file_uploader("QR image / screenshot", type=["png", "jpg", "jpeg"], key=f"up{n}")
        if f:
            token = qr.decode(f.getvalue())
            if not token:
                st.warning("No QR code detected in this image.")
    with t3:
        typed = st.text_input("Code shown under the QR (EWP:...)", key=f"txt{n}")
        if typed.strip():
            token = qr.normalize(typed)
    if token:
        st.session_state.scan_token = token
    token = st.session_state.get("scan_token")
    if not token:
        return

    def _reset():
        st.session_state.pop("scan_token", None)
        st.session_state.scan_n = n + 1

    try:
        p = pickups.check_qr(aid, token)
        if expected and p["id"] != expected:
            raise pickups.WorkflowError(f"This QR belongs to pickup #{p['id']}, but you selected pickup #{expected}. Scan the right customer's code.")
    except (pickups.WorkflowError, PermissionError) as e:
        st.error(f"❌ {e}")
        if st.button("Scan another"):
            _reset()
            st.rerun()
        return
    st.success(f"✅ QR valid · Pickup #{p['id']} · {p['customer']}")
    st.write(f"**{p['category']}** ×{p['quantity']} · {p['condition']} · {p['address']}")
    c1, c2, c3 = st.columns(3)
    qty = c1.number_input("Actual quantity", 1, 50, int(p["quantity"]))
    cond = c2.selectbox("Actual condition", CONDS, index=CONDS.index(p["condition"]) if p["condition"] in CONDS else 1)
    w = c3.number_input("Actual weight (kg)", 0.01, 500.0, float(max(rewards.est_kg(p["category"], int(qty)), 0.01)), step=0.1)
    pts, parts = rewards.compute_points(p["category"], int(qty), cond, bool(p["ai_match"]), True)
    st.caption(f"Customer will receive **{pts} points**: " + " · ".join(f"{k} {v}" for k, v in parts.items() if v))
    if st.button("✅ Verify & credit points", type="primary"):
        try:
            got = pickups.complete(aid, int(qty), cond, float(w), "QR", token=token)
        except (pickups.WorkflowError, PermissionError) as e:
            st.error(str(e))
            return
        _reset()
        st.session_state.pop("verify_pid", None)
        cp.flash(f"Pickup #{p['id']} verified. {got} points were credited to {p['customer']} instantly.")
        st.balloons()
        st.rerun()


def my_account():
    aid = _aid()
    a = db.one("SELECT * FROM users WHERE id=?", (aid,))
    st.title("👤 My account")
    cp.show_flash()
    c1, c2 = st.columns(2)
    c1.markdown(f"**Name:** {a['name']}  \n**Login ID:** `{a['email']}`  \n**Phone:** {a['phone'] or '-'}")
    c2.markdown(f"**Service area:** {a['service_area'] or '-'}  \n**Vehicle:** {a['vehicle_no'] or '-'}  \n**Status:** {'Active' if a['active'] != 0 else 'Inactive'}")
    st.caption("To change your name, phone or login ID, ask the administrator.")
    st.subheader("Change password")
    with st.form("chg_pw", clear_on_submit=True):
        old = st.text_input("Current password", type="password")
        new = st.text_input("New password (min 8 characters, letters and numbers)", type="password")
        again = st.text_input("Confirm new password", type="password")
        if st.form_submit_button("Change password", type="primary"):
            if new != again:
                st.error("The new passwords do not match.")
            else:
                msg = auth.change_password(aid, old, new)
                st.error(msg) if msg else st.success("Password changed. Use it the next time you log in.")
