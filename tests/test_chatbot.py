"""EcoBot tests: understanding, context, live data, honesty about missing features, no key warnings, optional-AI safety."""
import os
import sys
import tempfile
from datetime import date, timedelta

os.environ["ECOCOLLECT_DATA_DIR"] = tempfile.mkdtemp()
for k in ("ANTHROPIC_API_KEY", "ECOCOLLECT_AI_CHAT"):
    os.environ.pop(k, None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from core import assistant as A, auth, db, knowledge as K, pickups, rewards  # noqa: E402

db.init_db()
uid, _ = auth.register("Chat User", "chat@x.com", "9", "secret1")
admin = auth.login("admin@ecocollect.com", "admin123", "ADMIN")["id"]


def chat(*msgs, user=None):
    h, outs = [], []
    for m in msgs:
        h.append({"role": "user", "content": m})
        o = A.answer(h, user)
        h.append({"role": "assistant", "content": o["text"]})
        outs.append(o)
    return outs


def last(*msgs, user=None):
    return chat(*msgs, user=user)[-1]


# 1. every suggested question is understood as itself
for it in K.SCORED:
    assert A.understand(it.ask, {}).intent == it.id, (it.id, it.ask)

# 2. natural-language understanding (typos, different wordings)
CASES = [("how do i book a pickup", "book_steps"), ("hello, how can I schedule a pickup?", "book_steps"), ("how are points calcualted", "points_how"),
         ("what is a qr code", "qr_info"), ("my phone battery is swollen what do i do", "battery_safety"), ("How should I prepare my laptop?", "prepare"),
         ("is e-waste dangerous", "hazards"), ("can I reschedule my pickup", "unsupported"), ("will I get cash for my phone", "unsupported"),
         ("do you send sms notifications", "unsupported"), ("do points expire", "unsupported"), ("what rewards can i redeem", "rewards_catalog"),
         ("how many points for a laptop", "points_rates"), ("how to wipe my phone data", "data_wipe"), ("what are the e-waste rules in india", "laws"),
         ("how does the agent verify", "qr_agent"), ("admin manual completion", "admin_manual"), ("can admin add more agents", "admin_agents"),
         ("how do i cancel", "cancel_pickup"), ("who are you", "identity"), ("what can you do", "capabilities"), ("whats the status of pickup #12", "my_pickups"),
         ("how many points do i have", "my_points"), ("is it free", "pricing"), ("how can i dispose old tv", "disposal"),
         ("what happens to my e-waste after pickup", "recycling_process"), ("what is ecocollect", "about_app"), ("explain the pickup statuses", "status_flow"),
         ("agent dashboard", "agent_dashboard"), ("what does the admin dashboard have", "admin_dashboard"), ("how do I redeem", "redeem_how"),
         ("my qr is not working", "qr_info"), ("how to recycel old phone", "disposal"), ("is lithium battery harmful", "hazards"),
         ("what areas do you cover", "coverage"), ("how do i register", "account"), ("pickup time slots", "booking_details"), ("what is e waste", "what_is_ewaste"),
         ("benefits of recycling", "environment"), ("how long until the agent arrives", "pickup_time"), ("what is the weather today", "fallback"),
         ("tell me a joke", "fallback"), ("who won the cricket match", "fallback"), ("asdfgh qwerty", "fallback")]
for text, exp in CASES:
    got = A.understand(text, {}).intent
    assert got == exp, (text, got, exp)

# 3. small talk
assert last("hi")["intent"] == "greeting" and last("Good morning!")["intent"] == "greeting" and last("hey there")["intent"] == "greeting"
assert last("how are you?")["intent"] == "how_are_you" and last("thank you so much")["intent"] == "thanks" and last("bye")["intent"] == "bye"
o = last("hi, how do I book a pickup?")
assert o["intent"] == "book_steps" and o["text"].startswith("Hello!") and "Schedule Pickup" in o["text"]
assert chat("hello", "ok")[1]["intent"] == "ack"

# 4. context & follow-ups
c = chat("how do I prepare my phone", "what about laptops?", "and batteries?")
assert [x["subject"] for x in c] == ["phone", "laptop", "battery"] and all(x["intent"] == "prepare" for x in c)
assert "BitLocker" in c[1]["text"] and "tape" in c[2]["text"].lower()
c = chat("how many points for a laptop", "what about phones")
assert c[1]["intent"] == "points_rates" and "Mobiles" in c[1]["text"] and "100" in c[1]["text"]
c = chat("what is a qr code", "where can i find it?")
assert c[1]["intent"] == "qr_info" and "History" in c[1]["text"] and c[1]["text"] != c[0]["text"]
c = chat("how do i book a pickup", "tell me more")
assert "Categories" in c[1]["text"]
c = chat("how do i book a pickup", "yes", "yes")                      # accepts the bot's offers
assert c[1]["intent"] == "points_how" and c[2]["intent"] == "redeem_how"
c = chat("is a swollen battery dangerous", "why?")
assert c[1]["text"] != c[0]["text"]
# a clear new question beats the old context
assert chat("how do i prepare my phone", "how do I redeem my points?")[1]["intent"] == "redeem_how"
assert chat("what is a qr code", "no thanks")[1]["intent"] == "no"

# 5. answers describe the REAL implementation
t = last("how do i book a pickup")["text"]
for must in ("Book Pickup", "Schedule Pickup", "QR code", "Identify with AI", "time slot"):
    assert must.lower() in t.lower(), must
t = last("how are reward points calculated")["text"]
r = rewards.get_rules()
assert "Laptops 150" in t and "Working ×1.2" in t and f"+{r['bulk_bonus']}" in t and "200 points" in t, t
assert "Manual Pickup Completion (QR unavailable)" in last("what is manual completion")["text"]
assert "once" in last("how does qr work")["text"].lower()
assert "Pending" in last("what do the pickup statuses mean")["text"]
for q in ("how do i redeem", "what rewards are available"):
    assert "ECO-" in last(q)["text"] or "Plant a sapling" in last(q)["text"]
# live data: change the rules / catalog and the bot follows
rewards.save_rules(admin, [{"category": c_, "base_points": v["base"] + (1000 if c_ == "Laptops" else 0), "est_kg": v["kg"]} for c_, v in r["cats"].items()],
                   {**{f"cond_{k}": v for k, v in r["cond"].items()}, "ai_bonus": 10, "verified_bonus": 10, "bulk_threshold": 5, "bulk_bonus": 25})
assert "Laptops 1150" in last("how are points calculated")["text"]
rewards.catalog_add(admin, "Zebra Reward", "x", "🦓", 123, None)
assert "Zebra Reward" in last("what rewards can i get")["text"]
# the e-waste knowledge
assert "BitLocker" in last("how do i prepare my laptop for recycling")["text"]
assert "101" in last("my power bank is swollen")["text"] and "tape" in last("how do i prepare a battery")["text"].lower()
assert "mercury" in last("is a cfl bulb hazardous")["text"].lower()
assert "refrigerant" in last("how to dispose a fridge")["text"].lower() or "refrigerant" in last("how to prepare my fridge")["text"].lower()
assert "E-Waste (Management) Rules" in last("e-waste laws in india")["text"]

# 6. personal data is read from the database, only for the signed-in user
assert "0 points" in last("how many points do I have", user=uid)["text"]
assert "log in" in last("how many points do I have", user=None)["text"].lower()
pid = pickups.create_pickup(uid, {"category": "Mobiles", "condition": "Used", "quantity": 1, "address": "12 Test Street", "area": "Kompally",
                                  "pickup_date": (date.today() + timedelta(days=1)).isoformat(), "slot": pickups.SLOTS[0]})
t = last("what is the status of my pickups", user=uid)["text"]
assert f"#{pid}" in t and "Pending" in t
assert "Pending" in last(f"status of pickup #{pid}", user=uid)["text"]
other, _ = auth.register("Other", "other@x.com", "9", "secret1")
assert "couldn't find" in last(f"status of pickup #{pid}", user=other)["text"]       # cannot read someone else's pickup
db.execute("UPDATE users SET points=250 WHERE id=?", (uid,))
assert "250 points" in last("what is my balance", user=uid)["text"]

# 7. honest about features that do not exist
for q in ("can I track the agent live on a map", "do you have a mobile app", "can I transfer my points to a friend", "is there a referral program",
          "can I edit my booking", "will I get a whatsapp message"):
    t = last(q)["text"]
    assert A.understand(q, {}).intent == "unsupported", q
    assert any(w in t.lower() for w in ("no ", "n't", "isn't", "aren't")), (q, t)

# 8. no repeated fixed reply, no API-key talk anywhere
fb = [last("zxqv blorp")["text"], last("what is the capital of france")["text"], last("sing me a song")["text"]]
assert len(set(fb)) == 3
msgs = [{"role": "user", "content": "blah blah gibberish"}, {"role": "assistant", "content": "x"}, {"role": "user", "content": "blah blah gibberish"}]
assert A.respond(msgs[:1])["text"] != A.respond(msgs)["text"]
q0 = K.Q(text="", toks=[], user_id=uid)
for it in K.INTENTS:
    for q in (q0, K.Q(text="", toks=["x"], subject="battery")):
        txt = it.answer(q)
        assert "api key" not in txt.lower() and "anthropic" not in txt.lower() and txt.strip(), it.id
for s in A.WELCOME_SUGGESTIONS:
    assert A.understand(s, {}).intent in K.BY_ID
assert "api key" not in " ".join(x["text"].lower() for x in chat("hi", "zzzz", "?", "")).replace("  ", " ")

# 9. works without any key; optional AI is off by default and can never break the chat
assert not A.ai_enabled()
os.environ["ANTHROPIC_API_KEY"] = "sk-test-key-123456"
assert not A.ai_enabled()                                  # a key alone (used for photo AI) does not switch the chatbot
os.environ["ECOCOLLECT_AI_CHAT"] = "true"
assert A.ai_enabled()
def boom(h): raise RuntimeError("network down")
orig = A._llm
A._llm = boom
assert "book" in last("how do i book a pickup")["text"].lower()          # silently falls back to the local engine
A._llm = lambda h: "LLM ANSWER"
assert last("how do i book a pickup")["text"] == "LLM ANSWER"
assert "250 points" in last("how many points do i have", user=uid)["text"]  # personal-data answers never go to the LLM
assert last("hello")["intent"] == "greeting" and "EcoBot" in last("hello")["text"]
A._llm = orig
assert "FACTS ABOUT THE WEBSITE" in A.system_prompt()
os.environ.pop("ANTHROPIC_API_KEY"); os.environ.pop("ECOCOLLECT_AI_CHAT")

# 10. persisted history
A.save_message(uid, "user", "hi"); A.save_message(uid, "assistant", "hello", ["How do I book a pickup?"])
h = A.load_history(uid)
assert [m["role"] for m in h] == ["user", "assistant"] and h[1]["suggestions"] == ["How do I book a pickup?"]
assert A.load_history(other) == []
A.clear_history(uid)
assert A.load_history(uid) == []
print("CHATBOT TESTS PASSED")
