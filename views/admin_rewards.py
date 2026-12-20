"""ADMIN: rewards management (rules, bonus/deduct, history, catalog, redemptions, integrity)."""
import pandas as pd
import streamlit as st
from core import db, rewards
from views import components as cp


def _aid():
    return st.session_state.user["id"]


def _try(fn, ok):
    try:
        fn()
        cp.flash(ok)
    except (rewards.RewardError, PermissionError) as e:
        cp.flash(str(e), "error")
    st.rerun()


def rewards_management():
    st.title("🎁 Rewards management")
    cp.show_flash()
    t1, t2, t3, t4, t5 = st.tabs(["Reward rules", "Award / deduct points", "Reward history", "Reward catalog", "Redemptions & integrity"])
    rules = rewards.get_rules()
    with t1:
        st.caption("points = base × quantity × condition multiplier  + bulk bonus + AI-match bonus + verified-pickup (QR) bonus")
        df = pd.DataFrame([{"category": c, "base_points": v["base"], "est_kg": v["kg"]} for c, v in rules["cats"].items()])
        ed = st.data_editor(df, hide_index=True, disabled=["category"], key="rules_ed",
                            column_config={"base_points": st.column_config.NumberColumn("Base points / item", min_value=0, max_value=10000, step=1),
                                           "est_kg": st.column_config.NumberColumn("Default weight (kg)", min_value=0.0, max_value=1000.0)})
        st.markdown("**Condition multipliers**")
        cc = st.columns(len(rewards.CONDITIONS))
        cond = {f"cond_{c}": col.number_input(c, 0.0, 5.0, float(rules["cond"][c]), step=0.1, key=f"cm_{c}") for c, col in zip(rewards.CONDITIONS, cc)}
        st.markdown("**Bonuses**")
        b = st.columns(4)
        s = {**cond, "ai_bonus": b[0].number_input("AI-match bonus", 0, 10000, rules["ai_bonus"]),
             "verified_bonus": b[1].number_input("Verified pickup (QR) bonus", 0, 10000, rules["verified_bonus"]),
             "bulk_threshold": b[2].number_input("Bulk: from N items (0 = off)", 0, 1000, rules["bulk_threshold"]),
             "bulk_bonus": b[3].number_input("Bulk bonus points", 0, 10000, rules["bulk_bonus"])}
        if st.button("💾 Save rules", type="primary"):
            _try(lambda: rewards.save_rules(_aid(), ed.to_dict("records"), s), "Reward rules saved. New pickups use them immediately.")
        st.markdown("**Preview**")
        p1, p2, p3 = st.columns(3)
        pc, pq, pcd = p1.selectbox("Category", rewards.CATEGORIES, key="pv_c"), p2.number_input("Quantity", 1, 50, 1, key="pv_q"), p3.selectbox("Condition", rewards.CONDITIONS, key="pv_cd")
        tot, parts = rewards.compute_points(pc, int(pq), pcd, True, True, rules)
        st.info(f"**{tot} points** = " + " + ".join(f"{k}: {v}" for k, v in parts.items() if v))
    with t2:
        users = db.query("SELECT id,name,email,points FROM users WHERE role='USER' ORDER BY name")
        if not users:
            st.info("No customers yet.")
        else:
            u = st.selectbox("Customer", users, format_func=lambda x: f"{x['name']} ({x['email']}) - {x['points']} pts")
            kind = st.radio("Action", ["Award bonus points", "Deduct points (e.g. offline redemption / correction)"], horizontal=True)
            pts = st.number_input("Points", 1, 100000, 50)
            why = st.text_input("Reason (required, recorded in history)")
            ok = st.checkbox("I confirm this change")
            if st.button("Apply", disabled=not ok):
                delta = int(pts) if kind.startswith("Award") else -int(pts)
                _try(lambda: rewards.adjust_points(_aid(), u["id"], delta, why), f"{'Awarded' if delta > 0 else 'Deducted'} {abs(delta)} points for {u['name']}.")
    with t3:
        c1, c2 = st.columns(2)
        who = c1.text_input("Filter by customer name/email")
        kinds = c2.multiselect("Type", ["PICKUP", "BONUS", "REDEEM", "DEDUCT", "REFUND", "ADJUST"], default=[])
        sql = """SELECT l.created_at, u.name AS customer, l.kind, l.points, l.reason, a.name AS by_admin, l.pickup_id
                 FROM ledger l JOIN users u ON u.id=l.user_id LEFT JOIN users a ON a.id=l.actor_id WHERE 1=1"""
        par = []
        if who.strip():
            sql += " AND (u.name LIKE ? OR u.email LIKE ?)"
            par += [f"%{who.strip()}%"] * 2
        if kinds:
            sql += f" AND l.kind IN ({','.join('?' * len(kinds))})"
            par += kinds
        led = pd.DataFrame(db.query(sql + " ORDER BY l.id DESC LIMIT 500", par))
        if led.empty:
            st.info("No reward activity matches.")
        else:
            st.dataframe(led, hide_index=True)
            st.download_button("⬇️ Download CSV", led.to_csv(index=False), "reward_history.csv", "text/csv")
    with t4:
        cat = rewards.catalog(active_only=False)
        df = pd.DataFrame(cat)[["id", "icon", "name", "description", "cost", "stock", "active"]]
        st.caption("Edit cells then save. Leave stock empty for unlimited. Untick 'active' to hide a reward (history is kept).")
        ed = st.data_editor(df, hide_index=True, disabled=["id"], key="cat_ed",
                            column_config={"cost": st.column_config.NumberColumn("Cost (pts)", min_value=1, step=1),
                                           "stock": st.column_config.NumberColumn("Stock", min_value=0, step=1),
                                           "active": st.column_config.CheckboxColumn("Active")})
        if st.button("💾 Save catalog changes"):
            rows = [{"id": int(r["id"]), "icon": r["icon"] or "🎁", "name": str(r["name"] or ""), "description": r["description"] or "",
                     "cost": int(r["cost"]), "stock": None if pd.isna(r["stock"]) else int(r["stock"]), "active": bool(r["active"])} for r in ed.to_dict("records")]
            _try(lambda: rewards.catalog_update(_aid(), rows), "Catalog saved.")
        st.markdown("**Add a reward**")
        with st.form("add_reward", clear_on_submit=True):
            a, b = st.columns([1, 3])
            icon = a.text_input("Icon", "🎁")
            name = b.text_input("Name")
            desc = st.text_input("Description")
            c, d = st.columns(2)
            cost = c.number_input("Cost (points)", 1, 100000, 100)
            stock = d.number_input("Stock (0 = unlimited)", 0, 100000, 0)
            if st.form_submit_button("Add reward"):
                _try(lambda: rewards.catalog_add(_aid(), name, desc, icon, int(cost), int(stock) or None), f"Added '{name}'.")
    with t5:
        reds = db.query("""SELECT r.id, r.created_at, u.name AS customer, r.item, r.cost, r.code, r.status FROM redemptions r
                           JOIN users u ON u.id=r.user_id ORDER BY r.id DESC LIMIT 200""")
        if reds:
            st.dataframe(pd.DataFrame(reds), hide_index=True)
            open_ = [r for r in reds if r["status"] == "ISSUED"]
            if open_:
                sel = st.selectbox("Redemption to update", open_, format_func=lambda r: f"#{r['id']} · {r['customer']} · {r['item']} · {r['code']}")
                c1, c2 = st.columns(2)
                if c1.button("✅ Mark fulfilled"):
                    _try(lambda: rewards.set_redemption_status(_aid(), sel["id"], "FULFILLED"), "Marked fulfilled.")
                if c2.button("↩ Cancel & refund points"):
                    _try(lambda: rewards.set_redemption_status(_aid(), sel["id"], "CANCELLED"), "Cancelled and points refunded.")
        else:
            st.info("No redemptions yet.")
        bad = rewards.integrity_problems()
        st.markdown("**Balance integrity check**")
        if bad:
            st.error(f"{len(bad)} mismatching wallet(s):")
            st.dataframe(pd.DataFrame(bad))
        else:
            st.success("All wallet balances match their reward history ✔")
