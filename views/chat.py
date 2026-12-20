"""USER page: the EcoBot chat interface (history is saved per user)."""
import time
import streamlit as st
from core import assistant

AVATARS = {"assistant": "♻️", "user": "🧑"}


def _ask(text):
    st.session_state["_ask"] = text


def _stream(text):
    for i, word in enumerate(text.split(" ")):
        yield word + " "
        if i % 2 == 0:
            time.sleep(0.012)


def _chips(items, tag):
    if not items:
        return
    st.caption("Quick questions")
    cols = st.columns(len(items))
    for i, (col, s) in enumerate(zip(cols, items)):
        col.button(s, key=f"chip_{tag}_{i}", on_click=_ask, args=(s,), use_container_width=True)


def recycling_assistant():
    me = st.session_state.user
    uid = me["id"]
    st.title("♻️ AI Recycling Assistant")
    st.caption("Ask me about booking pickups, QR codes, rewards, or how to recycle e-waste safely. I remember what we've talked about in this chat.")
    if "chat_msgs" not in st.session_state:
        st.session_state["chat_msgs"] = assistant.load_history(uid)
    msgs = st.session_state["chat_msgs"]

    if msgs and st.button("🗑️ Clear chat", key="clear_chat"):
        assistant.clear_history(uid)
        st.session_state["chat_msgs"] = []
        st.session_state.pop("_stream_idx", None)
        st.rerun()

    typed = st.chat_input("Ask about EcoCollect or e-waste, e.g. “How do I book a pickup?”")
    q = typed or st.session_state.pop("_ask", None)
    if q and q.strip():
        q = q.strip()[:1000]
        msgs.append({"role": "user", "content": q})
        assistant.save_message(uid, "user", q)
        try:
            with st.spinner("EcoBot is typing..."):
                out = assistant.answer(msgs, uid)
        except Exception:  # never show a stack trace in the chat
            out = {"text": "Sorry, something went wrong while preparing that answer. Please try asking again.", "suggestions": []}
        msgs.append({"role": "assistant", "content": out["text"], "suggestions": out["suggestions"]})
        assistant.save_message(uid, "assistant", out["text"], out["suggestions"])
        st.session_state["_stream_idx"] = len(msgs) - 1

    if not msgs:
        with st.chat_message("assistant", avatar=AVATARS["assistant"]):
            st.markdown(assistant.welcome(me["name"]))
        _chips(assistant.WELCOME_SUGGESTIONS, "welcome")
        return
    stream_idx = st.session_state.pop("_stream_idx", None)
    for i, m in enumerate(msgs):
        with st.chat_message(m["role"], avatar=AVATARS[m["role"]]):
            if i == stream_idx and m["role"] == "assistant":
                st.write_stream(_stream(m["content"]))
            else:
                st.markdown(m["content"])
    last = msgs[-1]
    if last["role"] == "assistant":
        _chips(last.get("suggestions", []), f"s{len(msgs)}")
