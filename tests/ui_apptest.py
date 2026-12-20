"""UI tests in REAL Streamlit (streamlit.testing.v1.AppTest): real widgets, real forms, real page code, real database.
Covers the login screen, user pages (book, history, rewards, chatbot), agent pages, admin pages (pickups, manual completion,
agents, analytics, rewards). Not covered (needs a browser): camera QR scan, file-upload widget, st.switch_page navigation, pixel layout."""
import os
import sys
import tempfile
import textwrap
from datetime import date, timedelta

os.environ["ECOCOLLECT_DATA_DIR"] = tempfile.mkdtemp()
for k in ("ANTHROPIC_API_KEY", "ECOCOLLECT_AI_CHAT"):
    os.environ.pop(k, None)
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, ROOT)
from streamlit.testing.v1 import AppTest  # noqa: E402
from core import agents, auth, db, pickups, qr, rewards  # noqa: E402

db.init_db()
APP = os.path.join(ROOT, "app.py")
T = 60


def page(module, func, email, pw, role):
    code = textwrap.dedent(f"""
        import sys
        sys.path.insert(0, {ROOT!r})
        from views import {module} as m
        m.{func}()
    """)
    at = AppTest.from_string(code, default_timeout=T)
    at.session_state["user"] = auth.login(email, pw, role)
    assert at.session_state["user"], f"login failed for {email}"
    return at.run()


def ok(at, what=""):
    assert not at.exception, f"{what}: {[e.value for e in at.exception]}"
    return at


def texts(at):
    out = [m.value for m in at.markdown] + [c.value for c in at.caption] + [s.value for s in at.success] + [e.value for e in at.error] \
        + [w.value for w in at.warning] + [i.value for i in at.info] + [t.value for t in at.title] + [s.value for s in at.subheader]
    return "\n".join(str(x) for x in out)


def btn(at, label):
    b = [b for b in at.button if b.label == label]
    assert b, f"button {label!r} not found in {[x.label for x in at.button]}"
    return b[0]


def tin(at, label):
    t = [t for t in at.text_input if t.label == label]
    assert t, f"text_input {label!r} not found in {[x.label for x in at.text_input]}"
    return t[0]


ADMIN = ("admin@ecocollect.com", "admin123", "ADMIN")

# ============================================================ 1. real app.py: login screen
at = ok(AppTest.from_file(APP, default_timeout=T).run(), "login screen")
assert [t.label for t in at.tabs] == ["User", "Pickup Agent", "Admin", "Create account"]
assert "Login ID (email or username)" in [t.label for t in at.text_input]
assert "api key" not in texts(at).lower()
# wrong password
tin_ = at.text_input(key="e_ADMIN"); tin_.set_value("admin@ecocollect.com"); at.text_input(key="p_ADMIN").set_value("wrong")
at.button(key="FormSubmitter:login_ADMIN-Log in").click(); at.run()
assert any("Invalid credentials" in e.value for e in at.error)
# register a user, then log in through the real forms
labels = [t.label for t in at.text_input]
at.text_input[labels.index("Full name")].set_value("Real User")
at.text_input[len(labels) - 1 - labels[::-1].index("Email")].set_value("real@x.com")   # last "Email" = register form
at.text_input[labels.index("Phone")].set_value("9000000001")
at.text_input[labels.index("Password (min 6 chars)")].set_value("secret1")
at.button(key="FormSubmitter:register-Register").click(); at.run()
assert any("Account created" in s.value for s in at.success), [e.value for e in at.error]
for role, email, pw, title_part in (("USER", "real@x.com", "secret1", "Hi, Real User"), ("AGENT", "agent@ecocollect.com", "agent123", "My pickups"),
                                    ("ADMIN", "admin@ecocollect.com", "admin123", "Manage pickups")):
    a = ok(AppTest.from_file(APP, default_timeout=T).run(), "login screen")
    a.text_input(key=f"e_{role}").set_value(email); a.text_input(key=f"p_{role}").set_value(pw)
    a.button(key=f"FormSubmitter:login_{role}-Log in").click(); a.run()
    ok(a, f"after {role} login")
    assert a.session_state["user"]["role"] == role and title_part in texts(a), (role, texts(a)[:200])
    assert "Logout" in [b.label for b in a.button]
    nav = {"USER": 5, "AGENT": 3, "ADMIN": 4}[role]
    assert len(a.session_state["_pages"]) == nav, (role, list(a.session_state["_pages"]))
    if role == "AGENT":
        t = texts(a).lower()
        assert "route" not in t and "google maps" not in t and "optimis" not in t and "distance" not in t   # route optimisation is gone
        assert "no pickups have been assigned to you yet" in t

# ============================================================ 2. ADMIN: agent management (real forms)
admin_id = auth.login(*ADMIN)["id"]
at = ok(page("admin_agents", "agents_management", *ADMIN), "agents page")
assert "Agent management" in texts(at)
labels = [t.label for t in at.text_input]
assert "Full name" in labels and "Login ID (email or username)" in labels
def fill_new(at, name, login, phone, pw, pw2=None, area="", veh=""):
    tin(at, "Full name").set_value(name); tin(at, "Login ID (email or username)").set_value(login); tin(at, "Phone number").set_value(phone)
    tin(at, "Service area (optional)").set_value(area); tin(at, "Vehicle number (optional)").set_value(veh)
    tin(at, "Password (min 8 characters, letters and numbers)").set_value(pw); tin(at, "Confirm password").set_value(pw2 or pw)
    btn(at, "Create agent").click(); return at.run()
at = fill_new(at, "Suresh Kumar", "suresh.k", "9876500001", "Strong-Pass1", "Different1")
assert any("do not match" in e.value for e in at.error) and not db.one("SELECT id FROM users WHERE email='suresh.k'")
assert tin(at, "Full name").value == "Suresh Kumar"                     # typed values survive an error
at = fill_new(at, "Suresh Kumar", "suresh.k", "9876500001", "Strong-Pass1", None, "Kompally", "ts09ab1234")
ok(at, "create agent")
row = db.one("SELECT * FROM users WHERE email='suresh.k'")
assert row and row["role"] == "AGENT" and row["active"] == 1 and "Strong-Pass1" not in row["password_hash"] and row["vehicle_no"] == "TS09AB1234"
assert any("created" in s.value for s in at.success) and tin(at, "Full name").value == ""   # success message + empty form
at = fill_new(at, "Duplicate", "SURESH.K", "9876500002", "Strong-Pass1")
assert any("already used" in e.value for e in at.error)
for i in range(3):                                                      # no limit of two: add more
    at = fill_new(at, f"Bulk Agent {i}", f"bulk{i}", f"98765001{i:02d}", f"Strong-Pass{i}")
    ok(at)
assert len(agents.list_agents()) == 6
# the new agent can log in immediately through the real login form
a = ok(AppTest.from_file(APP, default_timeout=T).run())
a.text_input(key="e_AGENT").set_value("suresh.k"); a.text_input(key="p_AGENT").set_value("Strong-Pass1")
a.button(key="FormSubmitter:login_AGENT-Log in").click(); a.run()
assert a.session_state["user"]["name"] == "Suresh Kumar" and "My pickups" in texts(a)
# edit, deactivate (needs confirmation), reactivate, reset password
sid = row["id"]
at = ok(page("admin_agents", "agents_management", *ADMIN))
sel = at.selectbox(key="ag_sel"); names = [str(o) for o in sel.options]
sel.select_index([i for i, n in enumerate(sel.options) if "suresh.k" in str(n)][0]); at.run()
tin(at, "Service area").set_value("Alwal"); btn(at, "💾 Save details").click(); at.run(); ok(at)
assert db.one("SELECT service_area FROM users WHERE id=?", (sid,))["service_area"] == "Alwal"
assert btn(at, "⛔ Deactivate agent").disabled
at.checkbox(key=f"cd{sid}").check(); at.run(); btn(at, "⛔ Deactivate agent").click(); at.run(); ok(at)
assert db.one("SELECT active FROM users WHERE id=?", (sid,))["active"] == 0
a = ok(AppTest.from_file(APP, default_timeout=T).run())
a.text_input(key="e_AGENT").set_value("suresh.k"); a.text_input(key="p_AGENT").set_value("Strong-Pass1")
a.button(key="FormSubmitter:login_AGENT-Log in").click(); a.run()
assert any("deactivated" in e.value for e in a.error) and "user" not in a.session_state
# an already logged-in agent is thrown out on the next run once deactivated
a = AppTest.from_file(APP, default_timeout=T); a.session_state["user"] = {"id": sid, "name": "Suresh Kumar", "role": "AGENT"}; a.run()
assert "user" not in a.session_state and any("deactivated" in w.value for w in a.warning)
at = ok(page("admin_agents", "agents_management", *ADMIN)); at.selectbox(key="ag_sel").select_index([i for i, n in enumerate(at.selectbox(key="ag_sel").options) if "suresh.k" in str(n)][0]); at.run()
btn(at, "✅ Activate agent").click(); at.run(); assert db.one("SELECT active FROM users WHERE id=?", (sid,))["active"] == 1
at = ok(page("admin_agents", "agents_management", *ADMIN)); at.selectbox(key="ag_sel").select_index([i for i, n in enumerate(at.selectbox(key="ag_sel").options) if "suresh.k" in str(n)][0]); at.run()
pws = [t for t in at.text_input if t.label.startswith("New password")] + [t for t in at.text_input if t.label == "Confirm new password"]
pws[0].set_value("Reset-Pass77"); pws[1].set_value("Reset-Pass77"); btn(at, "🔑 Reset password").click(); at.run(); ok(at)
assert auth.authenticate("suresh.k", "Strong-Pass1", "AGENT")[0] is None and auth.authenticate("suresh.k", "Reset-Pass77", "AGENT")[0]

# ============================================================ 3. USER: book a pickup (real form), dashboard, history
USER = ("real@x.com", "secret1", "USER")
uid = auth.login(*USER)["id"]
at = ok(page("user", "dashboard", *USER), "user dashboard")
at = ok(page("user", "book_pickup", *USER), "book page")
assert "Exact location" not in texts(at) and "route" not in texts(at).lower()
cats = {s.label: s for s in at.selectbox}
cats["Category"].select("Laptops"); cats["Condition"].select("Working")
at.number_input[0].set_value(2)
[t for t in at.text_area if t.label.startswith("Pickup address")][0].set_value("12 Alpha Street, Kompally")
cats["Area"].select("Kompally")
btn(at, "Schedule Pickup").click(); at.run(); ok(at, "schedule")
assert "last_booking" in at.session_state
pid = at.session_state["last_booking"]["pid"]
p = pickups.get(pid)
assert p["category"] == "Laptops" and p["quantity"] == 2 and p["status"] == "PENDING" and qr.parse(p["qr_token"]) == pid
at = ok(page("user", "book_pickup", *USER)); at.session_state["last_booking"] = {"pid": pid, "est": 100}; at.run(); ok(at)
assert "Your pickup QR code" in texts(at) and "Show this to the pickup agent" in texts(at) and qr.parse(at.code[0].value) == pid   # QR shown with its text code
at = ok(page("user", "book_pickup", *USER))
[t for t in at.text_area if t.label.startswith("Pickup address")][0].set_value("x"); btn(at, "Schedule Pickup").click(); at.run()
assert any("full pickup address" in e.value for e in at.error)
at = ok(page("user", "history", *USER), "history"); assert f"#{pid}" in texts(at)
ok(page("user", "rewards_page", *USER), "rewards page")

# ============================================================ 4. ADMIN: approve, assign (DB agents only), cancel rules
at = ok(page("admin", "manage_pickups", *ADMIN), "pickups")
btn(at, "✅ Approve").click(); at.run(); assert pickups.get(pid)["status"] == "APPROVED"
at = ok(page("admin", "manage_pickups", *ADMIN))
dd = at.selectbox(key="assign_ag")
assert len(dd.options) == len(agents.active_agents()) == 6 and "Assign to (active agents only)" == dd.label
agents.set_active(admin_id, db.one("SELECT id FROM users WHERE email='bulk0'")["id"], False)
at = ok(page("admin", "manage_pickups", *ADMIN)); dd = at.selectbox(key="assign_ag")
assert len(dd.options) == 5 and not any("Bulk Agent 0" in str(o) for o in dd.options)    # inactive agents are not offered
target = [i for i, o in enumerate(dd.options) if "Suresh Kumar" in str(o)][0]
dd.select_index(target); btn(at, "🚚 Assign agent").click(); at.run(); ok(at)
assert pickups.get(pid)["agent_id"] == sid and pickups.get(pid)["status"] == "ASSIGNED"

# ============================================================ 5. AGENT: sees only own pickups, details, start, verify by QR
other_pid = pickups.create_pickup(uid, {"category": "Mobiles", "condition": "Used", "quantity": 1, "address": "99 Beta Road", "area": "Alwal",
                                        "pickup_date": (date.today() + timedelta(days=1)).isoformat(), "slot": pickups.SLOTS[1], "brand": "Acme", "description": "cracked screen"})
pickups.approve(other_pid, admin_id)
pickups.assign(other_pid, db.one("SELECT id FROM users WHERE email='bulk1'")["id"], admin_id)
AG = ("suresh.k", "Reset-Pass77", "AGENT")
at = ok(page("agent", "my_pickups", *AG), "agent pickups")
t = texts(at)
assert f"Pickup #{pid}" in t and f"Pickup #{other_pid}" not in t and "Real User" in t and "9000000001" in t and "12 Alpha Street" in t
for field in ("Brand:", "Qty: 2", "Condition: Working", "Laptops"):
    assert field in t, field
assert [m.label for m in at.metric] == ["Assigned", "In progress", "Completed today", "Total completed"]
assert "▶ Start pickup" in [b.label for b in at.button] and "✅ Verify QR & complete" in [b.label for b in at.button]
btn(at, "▶ Start pickup").click(); at.run(); ok(at); assert pickups.get(pid)["status"] == "IN_PROGRESS"
at = ok(page("agent", "my_pickups", *AG)); btn(at, "✅ Verify QR & complete").click(); at.run(); ok(at)
assert at.session_state["verify_pid"] == pid
# verification page: wrong customer QR is refused, right one completes once
tok = pickups.get(pid)["qr_token"]; other_tok = pickups.get(other_pid)["qr_token"]
at = AppTest.from_function(lambda: __import__("views.agent", fromlist=["x"]).verify_pickup(), default_timeout=T) if False else None
def verify_run(token, click=False, expect=None, weight=None):
    code = f"import sys\nsys.path.insert(0, {ROOT!r})\nfrom views import agent as m\nm.verify_pickup()\n"
    a = AppTest.from_string(code, default_timeout=T)
    a.session_state["user"] = auth.login(*AG); a.session_state["verify_pid"] = expect
    a.run()
    tin(a, "Code shown under the QR (EWP:...)").set_value(token); a.run()
    if click:
        if weight:
            [n for n in a.number_input if n.label == "Actual weight (kg)"][0].set_value(weight)
        btn(a, "✅ Verify & credit points").click(); a.run()
    return ok(a)
a = verify_run(other_tok, expect=pid); assert any("assigned to" in e.value for e in a.error)         # not this agent's pickup
a = verify_run("EWP:1:aa:bb", expect=pid); assert any("Not a valid" in e.value or "outdated" in e.value for e in a.error)
a = verify_run(tok, expect=pid); assert any("QR valid" in s.value for s in a.success) and "Actual weight (kg)" in [n.label for n in a.number_input]
before = db.one("SELECT points FROM users WHERE id=?", (uid,))["points"]
a = verify_run(tok, click=True, expect=pid, weight=3.5)
p = pickups.get(pid)
assert p["status"] == "COMPLETED" and p["weight_kg"] == 3.5 and p["verified_by"] == sid and p["verify_method"] == "QR"
assert db.one("SELECT points FROM users WHERE id=?", (uid,))["points"] == before + p["points_awarded"] and p["points_awarded"] > 0
a = verify_run(tok, expect=None); assert any("already verified" in e.value for e in a.error)           # no duplicate reward
assert db.one("SELECT points FROM users WHERE id=?", (uid,))["points"] == before + p["points_awarded"]
at = ok(page("agent", "my_pickups", *AG)); assert "Completed today" in [m.label for m in at.metric] and [m.value for m in at.metric][2] == "1"
ok(page("agent", "my_account", *AG), "agent account page")

# ============================================================ 6. ADMIN: Manual Pickup Completion (QR unavailable)
at = ok(page("admin", "manage_pickups", *ADMIN))
sel = at.selectbox[2] if len(at.selectbox) > 2 else None
sels = [s for s in at.selectbox if s.label == "Select pickup"][0]
sels.select_index([i for i, o in enumerate(sels.options) if f"#{other_pid} " in str(o)][0]); at.run(); ok(at)
t = texts(at)
assert any("Manual Pickup Completion (QR unavailable)" in e.label for e in at.expander) and "Complete manually" not in t
assert "only when the customer's QR code cannot be verified" in t
go = btn(at, "Complete pickup & credit points")
assert go.disabled                                                                      # needs the confirmation tick
at.checkbox(key=f"mok{other_pid}").check(); at.run()
btn(at, "Complete pickup & credit points").click(); at.run()                            # no note, no weight
assert at.error and pickups.get(other_pid)["status"] != "COMPLETED"                  # both note and weight are mandatory
at = ok(page("admin", "manage_pickups", *ADMIN)); sels = [s for s in at.selectbox if s.label == "Select pickup"][0]
sels.select_index([i for i, o in enumerate(sels.options) if f"#{other_pid} " in str(o)][0]); at.run()
[n for n in at.number_input if n.label.startswith("Actual collected weight")][0].set_value(0.4); at.run()
at.checkbox(key=f"mok{other_pid}").check(); at.run(); btn(at, "Complete pickup & credit points").click(); at.run()
assert any("note" in e.value.lower() for e in at.error) and pickups.get(other_pid)["status"] != "COMPLETED"
[t_ for t_ in at.text_area if t_.label.startswith("Completion note")][0].set_value("Customer lost the QR; handed over at the depot"); at.run()
at.checkbox(key=f"mok{other_pid}").check(); at.run(); btn(at, "Complete pickup & credit points").click(); at.run(); ok(at)
q = pickups.get(other_pid); bal = db.one("SELECT points FROM users WHERE id=?", (uid,))["points"]
assert q["status"] == "COMPLETED" and q["verify_method"] == "ADMIN_MANUAL" and q["weight_kg"] == 0.4 and q["points_awarded"] > 0 and "depot" in q["completion_note"]
assert db.one("SELECT COUNT(*) n FROM ledger WHERE pickup_id=? AND kind='PICKUP'", (other_pid,))["n"] == 1
try:
    pickups.complete(admin_id, 1, "Used", 0.4, "ADMIN_MANUAL", pid=other_pid, note="again again")
    raise SystemExit("duplicate manual completion")
except pickups.WorkflowError:
    pass
assert db.one("SELECT points FROM users WHERE id=?", (uid,))["points"] == bal and rewards.integrity_problems() == []
at = ok(page("admin", "manage_pickups", *ADMIN)); sels = [s for s in at.selectbox if s.label == "Select pickup"][0]
sels.select_index([i for i, o in enumerate(sels.options) if f"#{other_pid} " in str(o)][0]); at.run()
assert not any("Manual Pickup Completion" in e.label for e in at.expander)        # completed pickups offer no completion

# ============================================================ 7. ADMIN: analytics + rewards pages render with the new data
at = ok(page("admin", "analytics", *ADMIN), "analytics")
assert [m.value for m in at.metric][1] == "2"                                           # two completed pickups
ok(page("admin_rewards", "rewards_management", *ADMIN), "rewards management")

# ============================================================ 8. USER: the chatbot in the real chat UI
def chat_page(user=USER):
    return page("chat", "recycling_assistant", *user)
at = ok(chat_page(), "chat page")
t = texts(at).lower()
assert "ecobot" in t and "api key" not in t and "no api" not in t and not at.warning                  # no yellow warning
assert [b.label for b in at.button if b.label.startswith("How")][:2] == ["How do I book a pickup?", "How are reward points calculated?"]
at.chat_input[0].set_value("hi").run(); ok(at)
bot = [m for m in at.chat_message if m.name == "assistant"]
assert "EcoBot" in bot[-1].markdown[0].value
at.chat_input[0].set_value("How do I book a pickup?").run(); ok(at)
assert "Schedule Pickup" in [m for m in at.chat_message if m.name == "assistant"][-1].markdown[0].value
at.chat_input[0].set_value("what about points?").run()
at.chat_input[0].set_value("how many points do i have").run(); ok(at)
last = [m for m in at.chat_message if m.name == "assistant"][-1].markdown[0].value
assert str(db.one("SELECT points FROM users WHERE id=?", (uid,))["points"]) in last
assert len(at.chat_message) == 8 and len(db.query("SELECT 1 FROM chat_messages WHERE user_id=?", (uid,))) == 8
chip = [b for b in at.button if b.key and b.key.startswith("chip_")][0]
chip.click(); at.run(); ok(at); assert len(at.chat_message) == 10                         # quick-question chips ask the bot
# history survives a "new session" (re-login), and Clear chat empties it
at2 = ok(chat_page()); assert len(at2.chat_message) == 10
btn(at2, "🗑️ Clear chat").click(); at2.run(); assert len(at2.chat_message) == 1 and not db.query("SELECT 1 FROM chat_messages WHERE user_id=?", (uid,))
# another user never sees this user's chat
other, _ = auth.register("Other", "other@x.com", "9", "secret1")
assert len(ok(chat_page(("other@x.com", "secret1", "USER"))).chat_message) == 1

# ============================================================ 9. full app: "Verify QR & complete" navigates to the Verify page with the pickup pre-selected
nav_agent = auth.login("agent@ecocollect.com", "agent123", "AGENT")["id"]
np_ = pickups.create_pickup(uid, {"category": "Mobiles", "condition": "Used", "quantity": 1, "address": "12 Nav Street", "area": "Alwal",
                                  "pickup_date": (date.today() + timedelta(days=1)).isoformat(), "slot": pickups.SLOTS[0]})
pickups.approve(np_, admin_id); pickups.assign(np_, nav_agent, admin_id)
a = AppTest.from_file(APP, default_timeout=T); a.session_state["user"] = {"id": nav_agent, "name": "Agent Ravi", "role": "AGENT"}; a.run()
btn(a, "✅ Verify QR & complete").click(); a.run(); ok(a)
assert "Verify pickup (QR)" in texts(a) and a.session_state["verify_pid"] == np_ and a.selectbox[0].value["id"] == np_

print("REAL-STREAMLIT UI TESTS PASSED")
