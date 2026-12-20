"""EcoBot - the EcoCollect recycling assistant (engine).

DEFAULT: a local, API-free knowledge-based engine (see core/knowledge.py for the facts). It understands natural language
(typo-tolerant phrase/keyword scoring), greetings and thanks, follow-ups ("what about laptops?", "tell me more", "yes"),
and reads live reward rules / catalog / the signed-in user's own points and pickups from the database.

OPTIONAL: set ANTHROPIC_API_KEY *and* ECOCOLLECT_AI_CHAT = "true" in .streamlit/secrets.toml to let Claude phrase answers
(grounded on the same facts). Without that switch the local engine is always used; users never see any key warning.
"""
import difflib
import json
import re
from dataclasses import dataclass, field

from core import config, db
from core.knowledge import (BY_ID, SCORED, SMALL_TALK, UNSUPPORTED, VOCAB, Q, find_subject, raw_tokens, stem,
                            word_weight)

THRESH = 2.6      # minimum score for a confident match
STRONG = 5.0      # a match this strong is never reinterpreted as a follow-up
MAX_HISTORY = 60

GREET_WORDS = {"hi", "hii", "hiii", "hello", "hey", "heya", "hola", "namaste", "namaskar", "yo", "hai", "helo", "greetings", "sup"}
GREET_PHRASES = {"good morning", "good afternoon", "good evening", "good day"}
THANK_WORDS = {"thanks", "thank", "thx", "ty", "thankyou", "tysm", "cheers", "appreciate", "awesome", "great", "perfect", "nice", "cool", "brilliant", "helpful", "wonderful", "superb"}
THANK_FILL = {"so", "very", "much", "a", "lot", "you", "for", "your", "help", "the", "all", "that", "is", "was", "really", "bro", "ecobot", "bot", "it", "good", "answer", "info",
              "information", "reply", "response", "ok", "okay", "again", "this", "u", "i", "appreciate", "many"}
BYE_WORDS = {"bye", "goodbye", "cya", "farewell", "ciao", "tata", "bye-bye"}
BYE_PHRASES = {"see you", "see ya", "see you later", "thats all", "that's all", "nothing else", "no more questions", "talk later", "take care", "good night"}
YES_WORDS = {"yes", "yeah", "yep", "yup", "sure", "please", "y", "ya", "definitely", "yess", "yea"}
YES_FILL = {"do", "it", "go", "ahead", "tell", "me", "that", "would", "be", "great", "i", "want", "show", "more", "ok", "okay", "thanks", "please", "sure", "yes", "of", "course"}
ACK_WORDS = {"ok", "okay", "alright", "fine", "understood", "k", "kk", "hmm", "hm", "oh", "ohh", "aha", "noted"}
ACK_PHRASES = {"got it", "i see", "makes sense", "i understand", "i got it"}
NO_WORDS = {"no", "nope", "nah", "n", "never", "nothing"}
NO_FILL = {"thanks", "thank", "you", "not", "now", "need", "i", "its", "ok", "okay", "that's", "thats", "all", "more", "problem", "i'm", "im", "good", "fine", "for", "the", "dont", "don't"}
MORE_CUES = {"more", "detail", "details", "elaborate", "explain", "example", "examples", "why", "else", "further", "continue", "clarify", "expand", "deeper"}
PRONOUNS = {"it", "that", "this", "they", "those", "them", "there"}
FILLER = {"a", "an", "the", "is", "are", "am", "was", "were", "to", "of", "for", "me", "my", "i", "you", "can", "could", "would", "please", "do", "does", "did", "so", "just",
          "about", "tell", "give", "show", "want", "know", "like", "need", "what", "ok", "okay", "hmm", "um", "well", "then", "now", "and", "or", "in", "on", "it", "that", "this",
          "with", "be", "have", "has", "will", "should", "us", "we", "our", "your", "if", "any", "some", "there", "more", "also", "too", "again", "ecobot", "bot", "how", "about"}
HOW_ARE_YOU = ("how are you", "how are u", "how r u", "how do you do", "hows it going", "how's it going", "how is it going", "whats up", "what's up", "how are you doing")


# ----------------------------------------------------------------------------- understanding
@dataclass
class Understanding:
    intent: str
    subject: str = None
    pid: int = None
    more: bool = False
    followup: bool = False
    greeted: bool = False
    score: float = 0.0
    candidates: list = field(default_factory=list)
    stems: list = field(default_factory=list)


def _fix_typos(raw):
    known = set(VOCAB)
    skip = GREET_WORDS | THANK_WORDS | BYE_WORDS | YES_WORDS | NO_WORDS | FILLER | MORE_CUES
    out = []
    for t in raw:
        s = stem(t)
        if s in known or len(s) < 5 or s.isdigit() or t in skip:
            out.append(s)
            continue
        m = difflib.get_close_matches(s, VOCAB, n=1, cutoff=0.84)
        out.append(m[0] if m else s)
    return out


def _strip_greeting(raw):
    t, greeted, changed = list(raw), False, True
    while changed and t:
        changed = False
        if t[0] in GREET_WORDS:
            t, greeted, changed = t[1:], True, True
        elif len(t) > 1 and f"{t[0]} {t[1]}" in GREET_PHRASES:
            t, greeted, changed = t[2:], True, True
        elif greeted and t[0] in ("there", "ecobot", "bot", "team", "again", "everyone"):
            t, changed = t[1:], True
    return greeted, t


def _score(toks):
    blob, tokset, res = " " + " ".join(toks) + " ", set(toks), []
    for it in SCORED:
        s = 0.0
        for p in it.p_stems:
            if p in blob:
                n = len(p.split())
                s += (3.5 + 1.2 * (n - 1)) if n > 1 else 2.0
        for w in it.w_stems & tokset:
            s += word_weight(w)
        res.append((s, it.id))
    res.sort(key=lambda x: -x[0])
    return res


def understand(text, ctx=None):
    """Message + previous context -> Understanding. Pure function (no database access)."""
    ctx = ctx or {}
    raw = raw_tokens(text)
    if not raw:
        return Understanding("empty")
    greeted, rest = _strip_greeting(raw)
    low = " ".join(rest)
    m = re.search(r"#\s*(\d+)|\bpickup\s*(?:no\.?|number|id)?\s*(\d+)|\brequest\s*(?:no\.?|number|id)?\s*(\d+)", (text or "").lower())
    pid = int(next(g for g in m.groups() if g)) if m else None
    rs = set(rest)

    # ---- small talk
    if not rest:
        return Understanding("greeting", greeted=True)
    if len(rest) <= 6 and any(low.startswith(p) or low == p for p in HOW_ARE_YOU):
        return Understanding("how_are_you", greeted=greeted)
    if len(rest) <= 6 and rs & THANK_WORDS and rs <= THANK_WORDS | THANK_FILL:
        return Understanding("thanks")
    if len(rest) <= 4 and (rs & BYE_WORDS or low in BYE_PHRASES):
        return Understanding("bye")
    if len(rest) <= 4 and rs & YES_WORDS and rs <= YES_WORDS | YES_FILL:
        return Understanding("yes", greeted=greeted)
    if len(rest) <= 3 and (rs <= ACK_WORDS or low in ACK_PHRASES):
        return Understanding("ack")
    if len(rest) <= 4 and rs & NO_WORDS and rs <= NO_WORDS | NO_FILL:
        return Understanding("no")

    # ---- content questions
    toks = _fix_typos(rest)
    subject = find_subject(toks)
    ranked = _score(toks)
    best_score, best = ranked[0]
    if subject and BY_ID[best].subject_sensitive:
        best_score += 1.5
    cands = [i for s, i in ranked[:4] if s >= 1.2]
    content = [t for t in rest if t not in FILLER]
    cue = bool(rs & MORE_CUES)
    u = Understanding(best, subject, pid, greeted=greeted, score=best_score, candidates=cands, stems=toks)
    last = ctx.get("intent")
    if last in BY_ID and last not in SMALL_TALK and not (pid and best == "my_pickups"):
        # 1) "what about laptops?" - the same question about a new device
        if subject and BY_ID[last].subject_sensitive and best_score < STRONG and len(content) <= 5:
            u.intent = best if (BY_ID[best].subject_sensitive and best_score >= THRESH) else last
            u.followup = True
            return u
        # 2) "tell me more", "why?", "give an example"
        if best_score < STRONG and (cue or (best_score < THRESH and len(content) <= 3)):
            u.intent, u.more, u.followup, u.subject = last, True, True, subject or ctx.get("subject")
            return u
        # 3) "where can I find it?"
        if best_score < THRESH and rs & PRONOUNS:
            u.intent, u.more, u.followup, u.subject = last, True, True, subject or ctx.get("subject")
            return u
    if pid and best_score < STRONG:
        u.intent = "my_pickups"
    elif best_score < THRESH:
        u.intent = "fallback"
    return u


def next_context(u, ctx):
    ctx = dict(ctx or {})
    if u.intent in ("fallback", "empty"):
        return ctx
    if u.intent in ("yes", "no", "ack"):
        ctx["offer"] = None
        return ctx
    if u.intent in SMALL_TALK:
        return ctx
    ctx["intent"] = u.intent
    ctx["subject"] = u.subject or (ctx.get("subject") if u.followup else None)
    off = BY_ID[u.intent].offer
    ctx["offer"] = off[0] if off and not u.more else None
    return ctx


def context_from_history(history):
    """Rebuild the conversation context by replaying earlier user messages (cheap, no database access)."""
    ctx = {}
    for m in history[-MAX_HISTORY:]:
        if m["role"] == "user":
            ctx = next_context(_resolve(understand(m["content"], ctx), ctx), ctx)
    return ctx


def _resolve(u, ctx):
    """Turn a bare 'yes' into the offered intent."""
    if u.intent == "yes":
        if ctx.get("offer"):
            return Understanding(ctx["offer"], ctx.get("subject"), greeted=u.greeted, followup=False)
        return u
    return u


# ----------------------------------------------------------------------------- responses
SCOPE_HINT = "I can help with **using EcoCollect** (booking, QR codes, statuses, rewards, dashboards) and **e-waste topics** (preparing devices, batteries, hazards, disposal, laws)."
FALLBACKS = ["I'm not sure I understood {echo}. {hint}", "Hmm, {echo} is outside what I know well. {hint}",
             "I couldn't match {echo} to something I can answer reliably. {hint}"]


def _echo(text):
    t = re.sub(r"[*_`\[\]<>#]", "", (text or "")).strip()
    t = (t[:57] + "...") if len(t) > 60 else t
    return f"“{t}”" if t else "that"


def _fallback_text(u, n_prev, text=""):
    t = FALLBACKS[n_prev % len(FALLBACKS)].format(hint=SCOPE_HINT, echo=_echo(text))
    if u.candidates:
        t += "\n\nDid you mean one of these?\n" + "\n".join(f"• {BY_ID[c].ask}" for c in u.candidates[:3])
    else:
        t += "\n\nTry asking, for example:\n• How do I book a pickup?\n• How are reward points calculated?\n• How do I prepare my old phone for recycling?"
    return t


def _pack(text, intent, u, ctx, related):
    new_ctx = next_context(Understanding(intent, u.subject, followup=u.followup, more=u.more), ctx)
    return {"text": text, "intent": intent, "subject": u.subject, "ctx": new_ctx,
            "suggestions": [BY_ID[r].ask for r in related if r in BY_ID][:3]}


DEFAULT_SUGGEST = ["book_steps", "points_how", "prepare"]


def respond(history, user_id=None, ctx=None):
    """Answer the last user message in `history` using the local engine."""
    text = history[-1]["content"]
    ctx = ctx if ctx is not None else context_from_history(history[:-1])
    u = _resolve(understand(text, ctx), ctx)
    n_prev = sum(1 for m in history[:-1] if m["role"] == "assistant")
    if u.intent == "yes":
        return _pack("Sure - what would you like to know? You can ask about booking, QR codes, rewards or recycling tips.", "yes", u, ctx, DEFAULT_SUGGEST)
    if u.intent == "no":
        return _pack("No problem! If anything else comes up, just ask. 🌿", "no", u, ctx, [])
    if u.intent == "empty":
        return _pack("Type a question and I'll do my best to help! For example: *How do I book a pickup?*", "empty", u, ctx, DEFAULT_SUGGEST)
    if u.intent == "fallback":
        return _pack(_fallback_text(u, n_prev, text), "fallback", u, ctx, ["capabilities"] + DEFAULT_SUGGEST[:2])
    it = BY_ID[u.intent]
    q = Q(text=text, toks=u.stems, subject=u.subject, user_id=user_id, pid=u.pid, more=u.more, followup=u.followup)
    prefix = "Hello! 👋 " if u.greeted and u.intent not in SMALL_TALK else ""
    if u.more:
        if it.more:
            body = it.more(q)
        else:
            rel = [BY_ID[r].ask for r in it.related[:3]]
            body = "That's all the detail I have on this one. I can go further on:\n" + "\n".join(f"• {a}" for a in rel) if rel else it.answer(q)
    else:
        body = it.answer(q)
        if it.offer:
            body += f"\n\n{it.offer[1]}"
    related = it.related if it.id not in SMALL_TALK else DEFAULT_SUGGEST
    return _pack(prefix + body, u.intent, u, ctx, related)


def welcome(name=None):
    who = f" {name.split()[0]}" if name else ""
    return (f"Hi{who}! 👋 I'm **EcoBot**, your EcoCollect recycling assistant. Ask me how to book a pickup, how QR verification and reward points work, "
            "or how to recycle phones, laptops and batteries safely.")


WELCOME_SUGGESTIONS = ["How do I book a pickup?", "How are reward points calculated?", "How do I prepare my old phone for recycling?",
                       "How do I handle a swollen or damaged battery?"]


# ----------------------------------------------------------------------------- optional external AI (off by default)
def ai_enabled():
    from core.ai import api_key
    flag = (config.get_secret("ECOCOLLECT_AI_CHAT", "") or "").lower() in ("1", "true", "yes", "on")
    return bool(flag and api_key())


def system_prompt():
    from core import rewards
    r = rewards.get_rules()
    q = Q(text="", toks=[])
    facts = "\n\n".join(BY_ID[i].answer(q) for i in ("about_app", "roles", "book_steps", "booking_details", "qr_info", "qr_agent", "status_flow", "points_how", "redeem_how", "admin_manual"))
    nope = "; ".join(k[0] for k, _ in UNSUPPORTED)
    return ("You are EcoBot, the assistant inside the EcoCollect e-waste pickup website (India). Answer clearly and briefly (under 170 words) and kindly, "
            "using the facts below for anything about the website. If the user asks about a website feature that is not in the facts "
            f"(for example: {nope}), say it does not exist - never invent features, prices or dates. You may also answer general e-waste questions "
            "(safe preparation, batteries, hazards, recycling, India's E-Waste (Management) Rules); if unsure, say so.\n\n"
            f"CURRENT REWARD SETTINGS: {json.dumps(r['cats'])}; condition multipliers {r['cond']}; bonuses ai={r['ai_bonus']}, verified={r['verified_bonus']}, "
            f"bulk={r['bulk_bonus']} from {r['bulk_threshold']} items.\n\nFACTS ABOUT THE WEBSITE:\n{facts}")


def _llm(history):
    import anthropic
    from core.ai import MODEL, api_key
    msgs = [{"role": m["role"], "content": m["content"]} for m in history[-12:] if m.get("content")]
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    r = anthropic.Anthropic(api_key=api_key()).messages.create(model=MODEL, max_tokens=500, system=system_prompt(), messages=msgs)
    return r.content[0].text


def answer(history, user_id=None):
    """Full answer dict {text, intent, suggestions, ctx}. Small talk and personal-data questions always use the local engine."""
    ctx = context_from_history(history[:-1])
    out = respond(history, user_id, ctx)
    if ai_enabled() and out["intent"] not in SMALL_TALK | {"my_points", "my_pickups", "yes", "no", "empty"}:
        try:
            out["text"] = _llm(history)
        except Exception:
            pass  # silently keep the local answer
    return out


def reply(history, user_id=None):
    """Just the answer text."""
    return answer(history, user_id)["text"]


# ----------------------------------------------------------------------------- persisted chat history
def load_history(user_id, limit=40):
    out = []
    for r in reversed(db.query("SELECT role, content, meta FROM chat_messages WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit))):
        try:
            meta = json.loads(r["meta"]) if r["meta"] else {}
        except ValueError:
            meta = {}
        out.append({"role": r["role"], "content": r["content"], "suggestions": meta.get("suggestions", [])})
    while out and out[0]["role"] != "user":   # keep history starting with a user turn
        out.pop(0)
    return out


def save_message(user_id, role, content, suggestions=None):
    db.execute("INSERT INTO chat_messages(user_id,role,content,meta,created_at) VALUES(?,?,?,?,?)",
               (user_id, role, content, json.dumps({"suggestions": suggestions or []}), db.now()))


def clear_history(user_id):
    db.execute("DELETE FROM chat_messages WHERE user_id=?", (user_id,))
