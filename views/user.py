"""Pages for the USER role."""
import io
import os
import uuid
from datetime import date, timedelta
import pandas as pd
import streamlit as st
from PIL import Image
from core import ai, db, pickups, rewards, ui
from core.areas import AREAS, OTHER_AREA
from views import components as cp

SLOTS = pickups.SLOTS
CONDITIONS = rewards.CONDITIONS
FILTERS = ["ALL", "PENDING", "APPROVED", "ASSIGNED", "IN_PROGRESS", "COMPLETED", "CANCELLED"]


def _me():
    return db.one("SELECT * FROM users WHERE id=?", (st.session_state.user["id"],))


def dashboard():
    u = _me()
    st.title(f"Hi, {u['name']} 👋")
    st.caption("Here's what's happening with your pickups. Use the sidebar to book a pickup.")
    cp.show_flash()
    rows = db.query("SELECT * FROM pickups WHERE user_id=? ORDER BY id DESC", (u["id"],))
    c1, c2, c3 = st.columns(3)
    c1.metric("Reward points", u["points"])
    c2.metric("Active requests", sum(r["status"] in pickups.ACTIVE for r in rows))
    c3.metric("Completed pickups", sum(r["status"] == "COMPLETED" for r in rows))
    st.subheader("Recent requests")
    if rows:
        st.dataframe(pd.DataFrame(rows)[["id", "category", "pickup_date", "status"]].head(5), hide_index=True)
    else:
        st.info("No pickups yet - book your first one!")


def _save_photo(img):
    """Validate and re-encode the upload (blocks non-images and oversized files)."""
    if img.size > 5 * 1024 * 1024:
        raise ValueError("Photo is larger than 5 MB.")
    try:
        im = Image.open(io.BytesIO(img.getvalue()))
        im = im.convert("RGB")
    except Exception:
        raise ValueError("That file is not a valid image.") from None
    im.thumbnail((1600, 1600))
    path = os.path.join(db.uploads_dir(), f"{uuid.uuid4().hex}.jpg")
    im.save(path, "JPEG", quality=88)
    return path


def _booking_success(info):
    p = pickups.get(info["pid"])
    st.success(f"🎉 Pickup #{p['id']} booked for {p['pickup_date']} · {p['slot']}")
    st.markdown("### Your pickup QR code")
    c1, c2 = st.columns([1, 2])
    with c1:
        cp.show_qr(p, key="booked")
    with c2:
        st.write(f"**{p['category']}** ×{p['quantity']} · {p['address']}")
        st.write(f"Estimated reward: **{info['est']} points** after verification.")
        st.caption("You can find this QR code again under History → Details.")
    if st.button("Book another pickup"):
        st.session_state.pop("last_booking", None)
        st.session_state.pop("ai_res", None)
        st.rerun()


def book_pickup():
    u = _me()
    st.title("Book a pickup")
    if st.session_state.get("last_booking"):
        _booking_success(st.session_state["last_booking"])
        return
    st.subheader("1. Photo & AI identification")
    img = st.file_uploader("Upload a photo of your e-waste (optional)", type=["jpg", "jpeg", "png"])
    res = None
    if img:
        st.image(img, width=220)
        key = f"{img.name}-{img.size}"
        if st.button("🔍 Identify with AI"):
            with st.spinner("Analysing image..."):
                st.session_state.ai_res = {"key": key, **ai.identify(img.getvalue(), img.name)}
        cand = st.session_state.get("ai_res")
        res = cand if cand and cand["key"] == key else None
    if res:
        (st.success if res["confidence"] >= 0.5 else st.warning)(
            f"**{res['item']}** → category **{res['category']}** (confidence {res['confidence']:.0%}, source: {res['source']})")
        if res.get("hazardous"):
            st.error(f"⚠️ Hazardous: {res.get('hazard_note') or 'handle with care.'}")

    st.subheader("2. Item & pickup details")
    with st.form("book"):
        c1, c2 = st.columns(2)
        cat = c1.selectbox("Category", rewards.CATEGORIES, index=rewards.CATEGORIES.index(res["category"]) if res else 0)
        brand = c2.text_input("Brand", value=res["brand"] if res and res.get("brand") != "Unknown" else "")
        c3, c4 = st.columns(2)
        dc = res.get("condition") if res and res.get("condition") in CONDITIONS else "Used"
        cond = c3.selectbox("Condition", CONDITIONS, index=CONDITIONS.index(dc))
        qty = c4.number_input("Quantity", 1, 50, 1)
        desc = st.text_area("Description (optional)")
        area = st.selectbox("Area", list(AREAS) + [OTHER_AREA])
        address = st.text_area("Pickup address (house no., street, landmark)")
        d1, d2 = st.columns(2)
        pdate = d1.date_input("Pickup date", value=date.today() + timedelta(days=1), min_value=date.today())
        slot = d2.selectbox("Time slot", SLOTS)
        ai_match = bool(res and res["category"] == cat and res["confidence"] >= 0.5)
        pts, parts = rewards.compute_points(cat, int(qty), cond, ai_match, True)
        st.caption(f"You'll earn about **{pts} points** once this pickup is verified (final value is checked at handover).")
        go = st.form_submit_button("Schedule Pickup", type="primary")
    if not go:
        return
    try:
        photo = _save_photo(img) if img else None
        pid = pickups.create_pickup(u["id"], {
            "category": cat, "brand": brand.strip(), "condition": cond, "quantity": int(qty), "description": desc,
            "photo_path": photo, "ai_label": res["category"] if res else None, "ai_confidence": res["confidence"] if res else None,
            "ai_match": ai_match, "area": area, "address": address,
            "pickup_date": pdate.isoformat(), "slot": slot})
    except (ValueError, pickups.WorkflowError) as e:
        st.error(str(e))
        return
    st.session_state["last_booking"] = {"pid": pid, "est": pts}
    st.rerun()


def history():
    u = _me()
    st.title("Pickup history")
    cp.show_flash()
    flt = st.radio("Filter", FILTERS, horizontal=True)
    rows = [r for r in db.query("SELECT * FROM pickups WHERE user_id=? ORDER BY id DESC", (u["id"],)) if flt == "ALL" or r["status"] == flt]
    if not rows:
        st.info("Nothing here yet.")
    for r in rows:
        with st.container(border=True):
            a, b, c = st.columns([1, 5, 2])
            if r["photo_path"] and os.path.exists(r["photo_path"]):
                a.image(r["photo_path"], width=70)
            b.markdown(f"**#{r['id']} - {r['category']}** ×{r['quantity']}  \n{r['pickup_date']} · {r['slot']}")
            c.markdown(ui.pill(r["status"]), unsafe_allow_html=True)
            if r["status"] == "COMPLETED":
                st.caption(f"✅ {r['points_awarded']} points credited")
            with st.expander("Details & QR code"):
                d1, d2 = st.columns([2, 1])
                with d1:
                    st.write(f"**Item:** {r['category']} · {r['brand'] or '-'} · {r['condition']} · ×{r['quantity']}")
                    st.write(f"**Address:** {r['address']} ({r['area']})")
                    st.write(f"**Slot:** {r['pickup_date']} · {r['slot']}")
                    if r["weight_kg"]:
                        st.write(f"**Weight recorded:** {r['weight_kg']:.2f} kg")
                    if r["status"] == "CANCELLED" and r["cancel_reason"]:
                        st.write(f"**Cancelled:** {r['cancel_reason']}")
                    ev = pickups.events(r["id"])
                    if ev:
                        st.dataframe(pd.DataFrame(ev)[["created_at", "action", "by"]], hide_index=True)
                with d2:
                    cp.show_qr(r, key="hist")
            if r["status"] in ("PENDING", "APPROVED"):
                ck = f"confirm_cancel_{r['id']}"
                if not st.session_state.get(ck):
                    if st.button("Cancel request", key=f"cancel{r['id']}"):
                        st.session_state[ck] = True
                        st.rerun()
                else:
                    st.warning("Cancel this pickup? Its QR code will stop working.")
                    y, n = st.columns(2)
                    if y.button("Yes, cancel", key=f"yes{r['id']}", type="primary"):
                        try:
                            pickups.cancel(r["id"], u["id"], "Cancelled by customer")
                        except (pickups.WorkflowError, PermissionError) as e:
                            cp.flash(str(e), "error")
                        st.session_state.pop(ck, None)
                        st.rerun()
                    if n.button("Keep it", key=f"no{r['id']}"):
                        st.session_state.pop(ck, None)
                        st.rerun()


@st.dialog("Confirm redemption")
def _confirm_redeem(item):
    u = _me()
    st.markdown(f"### {item['icon']} {item['name']}")
    st.write(item["description"])
    st.write(f"Cost: **{item['cost']} pts**")
    st.write(f"Balance: {u['points']} → **{u['points'] - item['cost']} pts**")
    c1, c2 = st.columns(2)
    if c1.button("✅ Confirm redeem", type="primary"):
        try:
            code = rewards.redeem(u["id"], item["id"], item["cost"])
            cp.flash(f"🎁 Redeemed {item['name']}! Your code: {code}")
            st.rerun()
        except rewards.RewardError as e:
            st.error(str(e))
    if c2.button("Cancel"):
        st.rerun()


def rewards_page():
    u = _me()
    st.title("⭐ Rewards store")
    cp.show_flash()
    items = rewards.catalog(active_only=True)
    nxt = [i["cost"] for i in items if i["cost"] > u["points"] and (i["stock"] is None or i["stock"] > 0)]
    m1, m2, m3 = st.columns(3)
    m1.metric("Available balance", f"{u['points']} pts")
    m2.metric("Next reward in", f"{min(nxt) - u['points']} pts" if nxt else "-")
    m3.metric("Redemptions", db.one("SELECT COUNT(*) n FROM redemptions WHERE user_id=?", (u["id"],))["n"])
    st.subheader("Redeem your points")
    cols = st.columns(3)
    for i, it in enumerate(items):
        with cols[i % 3].container(border=True):
            st.markdown(f"## {it['icon']}")
            st.markdown(f"**{it['name']}**")
            st.caption(it["description"])
            st.markdown(f"**{it['cost']} pts**")
            st.progress(min(u["points"] / it["cost"], 1.0))
            out = it["stock"] is not None and it["stock"] <= 0
            if it["stock"] is not None:
                st.caption("Out of stock" if out else f"{it['stock']} left")
            if st.button("Redeem", key=f"redeem{it['id']}", disabled=out or u["points"] < it["cost"]):
                _confirm_redeem(it)
    t1, t2 = st.tabs(["Redemption history", "Points history"])
    with t1:
        reds = db.query("SELECT created_at, item, cost, code, status FROM redemptions WHERE user_id=? ORDER BY id DESC", (u["id"],))
        st.dataframe(pd.DataFrame(reds), hide_index=True) if reds else st.info("No redemptions yet.")
    with t2:
        led = db.query("SELECT created_at, reason, points FROM ledger WHERE user_id=? ORDER BY id DESC", (u["id"],))
        st.dataframe(pd.DataFrame(led), hide_index=True) if led else st.info("No points activity yet.")
