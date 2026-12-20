"""ADMIN pages: pickup management and analytics (all numbers come from database records)."""
import os
from datetime import date, timedelta
import altair as alt
import pandas as pd
import streamlit as st
from core import agents as agents_mod, db, pickups, rewards, ui
from views import components as cp

STATUSES = ["PENDING", "APPROVED", "ASSIGNED", "IN_PROGRESS", "COMPLETED", "CANCELLED"]
STATUS_COLORS = ["#e8a33d", "#2e86c1", "#8e44ad", "#d4ac0d", "#1e8449", "#c0392b"]


def _aid():
    return st.session_state.user["id"]


def _act(fn, ok_msg):
    try:
        fn()
        cp.flash(ok_msg)
    except (pickups.WorkflowError, PermissionError, rewards.RewardError, agents_mod.AgentError) as e:
        cp.flash(str(e), "error")
    st.rerun()


def manage_pickups():
    st.title("📋 Manage pickups")
    cp.show_flash()
    f1, f2, f3 = st.columns([3, 3, 2])
    text = f1.text_input("Search", placeholder="ID, customer, email, address, category...")
    sts = f2.multiselect("Status", STATUSES, default=STATUSES)
    all_agents = [{"id": a["id"], "name": a["name"] + ("" if a["active"] == 1 else " (inactive)")} for a in agents_mod.list_agents()]
    ag_f = f3.selectbox("Agent", [{"id": None, "name": "All agents"}] + all_agents, format_func=lambda a: a["name"])
    rows = pickups.search(text, sts, ag_f["id"])
    counts = pd.Series([r["status"] for r in rows]).value_counts() if rows else pd.Series(dtype=int)
    cols = st.columns(len(STATUSES))
    for c, s in zip(cols, STATUSES):
        c.metric(s.replace("_", " ").title(), int(counts.get(s, 0)))
    if not rows:
        st.info("No pickups match these filters.")
        return
    st.dataframe(pd.DataFrame(rows)[["id", "customer", "category", "quantity", "area", "pickup_date", "slot", "status", "agent", "points_awarded"]], hide_index=True)

    st.subheader("Pickup details & actions")
    sel = st.selectbox("Select pickup", rows, format_func=lambda r: f"#{r['id']} · {r['customer']} · {r['category']} · {r['status']}")
    p = pickups.get(sel["id"])
    a, b = st.columns([1, 3])
    if p["photo_path"] and os.path.exists(p["photo_path"]):
        a.image(p["photo_path"], caption="Customer photo", width=200)
    else:
        a.caption("No photo uploaded")
    with b:
        st.markdown(f"{ui.pill(p['status'])}", unsafe_allow_html=True)
        st.write(f"**Customer:** {p['customer']} · {p['email']} · {p['phone']}")
        st.write(f"**Item:** {p['category']} · {p['brand'] or '-'} · {p['condition']} · ×{p['quantity']}")
        st.write(f"**Address:** {p['address']} ({p['area']}) · {p['pickup_date']} · {p['slot']}")
        st.write(f"**Agent:** {(p['agent'] + (' (inactive)' if p['agent_active'] == 0 else '')) if p['agent'] else 'not assigned'}")
        if p["ai_label"]:
            ok = p["ai_label"] == p["category"]
            st.write(f"🤖 AI saw **{p['ai_label']}** ({(p['ai_confidence'] or 0):.0%}) - {'matches' if ok else '⚠️ differs from the customer-selected category'}")
        cp.map_link(pickups.address_text(p))
        if p["status"] == "COMPLETED":
            st.success(f"Completed {p['completed_at']} via {p['verify_method']} · {p['points_awarded']} pts · {p['weight_kg'] or 0:.2f} kg")
    ev = pickups.events(p["id"])
    if ev:
        with st.expander("Activity log"):
            st.dataframe(pd.DataFrame(ev), hide_index=True)
    if p["status"] in pickups.ACTIVE:
        b1, b2 = st.columns(2)
        if b1.button("✅ Approve", disabled=p["status"] != "PENDING"):
            _act(lambda: pickups.approve(p["id"], _aid()), f"Pickup #{p['id']} approved.")
        active = agents_mod.active_agents()
        stuck = p["status"] == "IN_PROGRESS" and p["agent_active"] == 0   # reassigning is allowed only when the agent was deactivated
        if active:
            ag = b2.selectbox("Assign to (active agents only)", active, key="assign_ag",
                              format_func=lambda a_: a_["name"] + (f" · {a_['service_area']}" if a_["service_area"] else "") + f" · {a_['open_pickups']} open")
            if b2.button("🚚 Assign agent", disabled=p["status"] == "IN_PROGRESS" and not stuck):
                _act(lambda: pickups.assign(p["id"], ag["id"], _aid()), f"Pickup #{p['id']} assigned to {ag['name']}.")
        else:
            b2.warning("There are no active agents. Create or activate one on the 👥 Agents page.")
        with st.expander("❌ Cancel pickup"):
            reason = st.text_input("Reason (required)", key="cancel_reason")
            if st.button("Confirm cancel"):
                _act(lambda: pickups.cancel(p["id"], _aid(), reason), f"Pickup #{p['id']} cancelled.")
        if p["status"] in ("APPROVED", "ASSIGNED", "IN_PROGRESS"):
            with st.expander("🛠️ Manual Pickup Completion (QR unavailable)"):
                st.info("Admin fallback: use this **only when the customer's QR code cannot be verified** (for example it can't be scanned or the customer lost it). "
                        "The normal workflow is that the agent verifies the QR code. Enter what was actually collected; the pickup is completed and points are awarded **once**.")
                k = p["id"]
                c1, c2, c3 = st.columns(3)
                qty = c1.number_input("Quantity collected", 1, 50, int(p["quantity"]), key=f"mq{k}")
                cond = c2.selectbox("Condition", rewards.CONDITIONS, index=rewards.CONDITIONS.index(p["condition"]) if p["condition"] in rewards.CONDITIONS else 1, key=f"mc{k}")
                w = c3.number_input("Actual collected weight (kg) - required", 0.0, 500.0, 0.0, step=0.1, key=f"mw{k}")
                note = st.text_area("Completion note (required) - why was the QR not used?", key=f"mn{k}")
                pts = rewards.estimate(p["category"], int(qty), cond, bool(p["ai_match"]), verified=False)
                st.caption(f"Customer receives {pts} points (the verified-pickup bonus applies only to QR verification).")
                sure = st.checkbox("I confirm the e-waste was physically collected and the details above are correct.", key=f"mok{k}")
                if st.button("Complete pickup & credit points", disabled=not sure, key=f"mgo{k}"):
                    _act(lambda: pickups.complete(_aid(), int(qty), cond, float(w) if w else None, "ADMIN_MANUAL", pid=k, note=note),
                         f"Pickup #{k} completed manually and points credited.")


def _since(days):
    return None if days is None else (date.today() - timedelta(days=days)).isoformat()


def analytics():
    st.title("📊 Analytics")
    per = st.radio("Period", ["Last 7 days", "Last 30 days", "Last 90 days", "All time"], index=3, horizontal=True)
    since = _since({"Last 7 days": 7, "Last 30 days": 30, "Last 90 days": 90}.get(per))
    w, wp = ("WHERE created_at>=?", [since]) if since else ("", [])
    pk = pd.DataFrame(db.query(f"SELECT * FROM pickups {w}", wp))
    users_n = db.one("SELECT COUNT(*) n FROM users WHERE role='USER'")["n"]
    lw, lp = ("AND created_at>=?", [since]) if since else ("", [])
    issued = db.one(f"SELECT COALESCE(SUM(points),0) s FROM ledger WHERE points>0 AND kind IN ('PICKUP','BONUS') {lw}", lp)["s"]
    redeemed = db.one(f"SELECT COALESCE(-SUM(points),0) s FROM ledger WHERE kind='REDEEM' {lw}", lp)["s"]
    outstanding = db.one("SELECT COALESCE(SUM(points),0) s FROM users WHERE role='USER'")["s"]
    if pk.empty:
        st.metric("Registered users", users_n)
        st.info("No pickup data in this period yet.")
        return
    done = pk[pk.status == "COMPLETED"]
    rules = rewards.get_rules()
    est_rows = int(done.weight_kg.isna().sum())
    kg = float(done.weight_kg.fillna(0).sum()) + sum(rules["cats"][r.category]["kg"] * r.quantity for r in done[done.weight_kg.isna()].itertuples())
    m = st.columns(6)
    m[0].metric("Total requests", len(pk))
    m[1].metric("Completed pickups", len(done), f"{len(done) / len(pk):.0%} completion")
    m[2].metric("Points issued", int(issued))
    m[3].metric("Points redeemed", int(redeemed))
    m[4].metric("E-waste collected", f"{kg:.1f} kg")
    m[5].metric("Registered users", users_n)
    st.caption(f"Points outstanding in user wallets: {int(outstanding)}. Weights are recorded by agents at handover"
               + (f"; {est_rows} older pickup(s) use category estimates." if est_rows else "."))
    ai_rows = pk[pk.ai_label.notna()]
    if len(ai_rows):
        st.caption(f"AI identification agreed with the customer's category on {(ai_rows.ai_label == ai_rows.category).mean():.0%} of {len(ai_rows)} photo bookings.")

    l, r = st.columns(2)
    cat = pk.groupby("category").agg(requests=("id", "count")).reset_index()
    cat["kg"] = [done[done.category == c_].weight_kg.sum() for c_ in cat.category]
    l.subheader("Requests by category")
    l.altair_chart(alt.Chart(cat).mark_bar(cornerRadiusEnd=4).encode(
        y=alt.Y("category:N", sort="-x", title=None), x=alt.X("requests:Q", title="Requests"),
        color=alt.Color("category:N", legend=None, scale=alt.Scale(scheme="greens")),
        tooltip=["category", "requests", alt.Tooltip("kg:Q", title="kg collected", format=".1f")]).properties(height=280, width=420))
    st_df = pk.groupby("status").agg(count=("id", "count")).reindex(STATUSES, fill_value=0).reset_index()
    st_df = st_df[st_df["count"] > 0]
    r.subheader("Requests by status")
    r.altair_chart(alt.Chart(st_df).mark_arc(innerRadius=70, outerRadius=120).encode(
        theta=alt.Theta("count:Q"), color=alt.Color("status:N", scale=alt.Scale(domain=STATUSES, range=STATUS_COLORS), legend=alt.Legend(title="Status")),
        tooltip=["status", "count"]).properties(height=280, width=420))

    st.subheader("Pickup trends")
    pk["day"] = pd.to_datetime(pk["created_at"].str[:10])
    created = pk.groupby("day").size().rename("Requested")
    comp = done.assign(day=pd.to_datetime(done["completed_at"].str[:10])).groupby("day").size().rename("Completed")
    tr = pd.concat([created, comp], axis=1).fillna(0)
    tr = tr.reindex(pd.date_range(tr.index.min(), max(tr.index.max(), pd.Timestamp(date.today())), freq="D"), fill_value=0)
    tr = tr.rename_axis("day").reset_index().melt("day", var_name="series", value_name="pickups")
    st.altair_chart(alt.Chart(tr).mark_line(point=True).encode(
        x=alt.X("day:T", title=None), y=alt.Y("pickups:Q", title="Pickups", axis=alt.Axis(tickMinStep=1)),
        color=alt.Color("series:N", scale=alt.Scale(domain=["Requested", "Completed"], range=["#e8a33d", "#1e8449"])),
        tooltip=["day:T", "series", "pickups"]).properties(height=260, width=900))

    st.subheader("Top contributors")
    cw, cp_ = ("AND p.completed_at>=?", [since]) if since else ("", [])
    top = pd.DataFrame(db.query(f"""SELECT u.name AS contributor, COUNT(p.id) AS pickups, COALESCE(SUM(p.weight_kg),0) AS kg,
        COALESCE(SUM(p.points_awarded),0) AS points FROM users u JOIN pickups p ON p.user_id=u.id AND p.status='COMPLETED' {cw}
        WHERE u.role='USER' GROUP BY u.id ORDER BY pickups DESC, kg DESC LIMIT 10""", cp_))
    if top.empty:
        st.info("No completed pickups yet - contributors appear after the first verified pickup.")
    else:
        a, b = st.columns([2, 3])
        a.dataframe(top.assign(kg=top.kg.round(2)), hide_index=True)
        b.altair_chart(alt.Chart(top).mark_bar(cornerRadiusEnd=4, color="#2e7d5b").encode(
            y=alt.Y("contributor:N", sort="-x", title=None), x=alt.X("pickups:Q", title="Completed pickups", axis=alt.Axis(tickMinStep=1)),
            tooltip=["contributor", "pickups", "kg", "points"]).properties(height=260, width=420))
    ag = db.query("""SELECT a.name AS agent, CASE WHEN COALESCE(a.active,1)=1 THEN 'Active' ELSE 'Inactive' END AS status,
                     COUNT(p.id) AS completed, COALESCE(SUM(p.weight_kg),0) AS kg FROM users a
                     LEFT JOIN pickups p ON p.agent_id=a.id AND p.status='COMPLETED' WHERE a.role='AGENT' GROUP BY a.id""")
    if ag:
        st.subheader("Agent performance")
        st.dataframe(pd.DataFrame(ag).assign(kg=lambda d_: d_.kg.round(2)), hide_index=True)
