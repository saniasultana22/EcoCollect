"""UI smoke test in REAL Streamlit: renders the whole app for each role and every page function with a populated database,
failing on any exception, and checks that removed features (route optimisation, API-key warnings) do not appear."""
import os
import sys
import tempfile
import textwrap
from datetime import date, timedelta

os.environ["ECOCOLLECT_DATA_DIR"] = tempfile.mkdtemp()
for k in ("ANTHROPIC_API_KEY", "ECOCOLLECT_AI_CHAT", "GOOGLE_MAPS_API_KEY"):
    os.environ.pop(k, None)
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, ROOT)
from streamlit.testing.v1 import AppTest  # noqa: E402
from core import agents, auth, db, pickups  # noqa: E402

db.init_db()
admin = auth.login("admin@ecocollect.com", "admin123", "ADMIN")["id"]
uid, _ = auth.register("Smoke User", "smoke@x.com", "9000000009", "secret1")
ag = agents.create(admin, "Smoke Agent", "smoke.agent", "9000000010", "Smoke-Pass1", "Kompally", "TS00XX0000")
tomorrow = (date.today() + timedelta(days=1)).isoformat()
for cat, q in (("Mobiles", 1), ("Laptops", 2), ("Batteries", 6)):
    pid = pickups.create_pickup(uid, {"category": cat, "condition": "Used", "quantity": q, "address": "1 Smoke Street", "area": "Alwal", "pickup_date": tomorrow,
                                      "slot": pickups.SLOTS[0], "brand": "Acme", "description": "smoke"})
    pickups.approve(pid, admin); pickups.assign(pid, ag, admin)
pickups.complete(ag, 1, "Used", 0.3, "QR", token=pickups.get(1)["qr_token"])

PAGES = {("smoke@x.com", "secret1", "USER"): [("user", f) for f in ("dashboard", "book_pickup", "history", "rewards_page")] + [("chat", "recycling_assistant")],
         ("smoke.agent", "Smoke-Pass1", "AGENT"): [("agent", f) for f in ("my_pickups", "verify_pickup", "my_account")],
         ("admin@ecocollect.com", "admin123", "ADMIN"): [("admin", "manage_pickups"), ("admin", "analytics"), ("admin_rewards", "rewards_management"), ("admin_agents", "agents_management")]}
FORBIDDEN = ("google maps api", "optimis", "optimiz", "shortest distance", "fastest time", "no api key", "api key is not", "not configured")
n = 0
for (email, pw, role), pages in PAGES.items():
    a = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=60)           # the whole app, default page of the role
    a.session_state["user"] = auth.login(email, pw, role)
    a.run()
    assert not a.exception, (role, [e.value for e in a.exception])
    for module, func in pages:
        code = textwrap.dedent(f"import sys\nsys.path.insert(0, {ROOT!r})\nfrom views import {module} as m\nm.{func}()\n")
        t = AppTest.from_string(code, default_timeout=60)
        t.session_state["user"] = auth.login(email, pw, role)
        t.run()
        assert not t.exception, (role, func, [e.value for e in t.exception])
        blob = " ".join(str(x.value) for el in (t.markdown, t.caption, t.warning, t.error, t.info, t.title) for x in el).lower()
        for bad in FORBIDDEN:
            assert bad not in blob, (func, bad)
        n += 1
        print(f"  ok  {role:5} {module}.{func}")
print(f"UI SMOKE TESTS PASSED ({n} pages + 3 full-app runs)")
