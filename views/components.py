"""Shared UI pieces: QR display, flash messages, plain map link, page switching."""
from urllib.parse import quote_plus
import streamlit as st
from core import qr


def flash(msg, kind="success"):
    st.session_state["_flash"] = (kind, msg)


def show_flash():
    f = st.session_state.pop("_flash", None)
    if f:
        {"success": st.success, "error": st.error, "warning": st.warning}.get(f[0], st.info)(f[1])


def go(url_path):
    """Switch to another page of the signed-in role (pages are registered by app.py)."""
    page = st.session_state.get("_pages", {}).get(url_path)
    if page is not None:
        st.switch_page(page)


def map_link(address, label="📍 Open address in Google Maps"):
    """Plain web link to a map search for the address. No API key and no route calculation involved."""
    st.link_button(label, "https://www.google.com/maps/search/?api=1&query=" + quote_plus(address or ""))


def show_qr(p, width=200, key=""):
    """Pickup QR (+ readable code for manual entry + download). Disabled once used/cancelled."""
    if p["status"] == "COMPLETED":
        st.success(f"✅ Collected and verified on {p.get('completed_at') or ''}. This QR code has been used.")
        return
    if p["status"] == "CANCELLED":
        st.caption("QR code disabled - this pickup was cancelled.")
        return
    if not p.get("qr_token"):
        st.error("QR code missing - contact support.")
        return
    png = qr.png(p["qr_token"])
    st.image(png, width=width)
    st.caption("Show this to the pickup agent. If scanning fails, read out the code below. It works only once.")
    st.code(p["qr_token"], language=None)
    st.download_button("⬇️ Download QR", png, file_name=f"ecocollect_pickup_{p['id']}.png", mime="image/png", key=f"dlqr_{key}_{p['id']}")
    if p["status"] in ("PENDING", "APPROVED"):
        st.info("An agent will be assigned soon - verification works once the pickup is assigned.")
