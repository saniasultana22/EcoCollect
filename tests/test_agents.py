"""Dynamic agent management: create any number of agents, unique logins, hashed passwords, edit, activate/deactivate,
reset credentials, assignment only to active agents, agents see only their own pickups, pickup completion by a new agent."""
import os
import sys
import tempfile
from datetime import date, timedelta

os.environ["ECOCOLLECT_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from core import agents, auth, db, pickups, rewards  # noqa: E402

db.init_db()


def raises(exc, fn, contains=None):
    try:
        fn()
    except exc as e:
        if contains:
            assert contains.lower() in str(e).lower(), (contains, str(e))
        return
    raise AssertionError(f"expected {exc.__name__}")


admin = auth.login("admin@ecocollect.com", "admin123", "ADMIN")["id"]
uid, _ = auth.register("Cust", "cust@x.com", "9000000000", "secret1")
assert len(agents.list_agents()) == 2  # the two demo agents of a fresh database

# ---- create: no limit of two, every agent has unique login + hashed password
new_ids = []
for i in range(1, 7):
    new_ids.append(agents.create(admin, f"Agent {i}", f"agent.user{i}" if i % 2 else f"new{i}@mail.com", f"98765432{i:02d}", f"Passw0rd{i}", "Kompally", f"ts09ab{i:04d}"))
assert len(agents.list_agents()) == 8 and len(set(new_ids)) == 6
row = db.one("SELECT password_hash, vehicle_no FROM users WHERE id=?", (new_ids[0],))
assert "Passw0rd1" not in row["password_hash"] and "$" in row["password_hash"] and row["vehicle_no"] == "TS09AB0001"
hashes = {db.one("SELECT password_hash h FROM users WHERE id=?", (i,))["h"] for i in new_ids}
assert len(hashes) == 6                                  # per-user salts: even equal passwords would differ
# validation
raises(agents.AgentError, lambda: agents.create(admin, "Test Agent", "AGENT.USER1", "9876543210", "Passw0rd9"), "already used")   # case-insensitive unique
raises(agents.AgentError, lambda: agents.create(admin, "Test Agent", "agent@ecocollect.com", "9876543210", "Passw0rd9"), "already used")
raises(agents.AgentError, lambda: agents.create(admin, "Test Agent", "has space", "9876543210", "Passw0rd9"), "login id")
raises(agents.AgentError, lambda: agents.create(admin, "Test Agent", "okuser", "12", "Passw0rd9"), "phone")
raises(agents.AgentError, lambda: agents.create(admin, "Test Agent", "okuser", "9876543210", "short1"), "8 characters")
raises(agents.AgentError, lambda: agents.create(admin, "Test Agent", "okuser", "9876543210", "onlyletters"), "numbers")
raises(agents.AgentError, lambda: agents.create(admin, "", "okuser", "9876543210", "Passw0rd9"), "name")
# only admins may manage agents
a1 = new_ids[0]
for who in (uid, a1):
    raises(PermissionError, lambda: agents.create(who, "Evil Agent", "evil01", "9876543210", "Passw0rd9"))
    raises(PermissionError, lambda: agents.set_active(who, a1, False))
    raises(PermissionError, lambda: agents.reset_password(who, a1, "Hacked123"))

# ---- login works immediately (username and email style), only for the right role
u, err = auth.authenticate("agent.user1", "Passw0rd1", "AGENT")
assert u and u["id"] == a1 and not err
assert auth.authenticate("  AGENT.USER1 ", "Passw0rd1", "AGENT")[0]
assert auth.authenticate("new2@mail.com", "Passw0rd2", "AGENT")[0]
assert auth.authenticate("agent.user1", "Passw0rd1", "USER")[0] is None and auth.authenticate("agent.user1", "Passw0rd1", "ADMIN")[0] is None
assert auth.authenticate("agent.user1", "wrong", "AGENT") == (None, "Invalid credentials for this role.")

# ---- booking + assignment uses the database agents
tomorrow = (date.today() + timedelta(days=1)).isoformat()
def book(cat="Mobiles", q=1):
    pid = pickups.create_pickup(uid, {"category": cat, "condition": "Used", "quantity": q, "address": "12 Test Street", "area": "Kompally",
                                      "pickup_date": tomorrow, "slot": pickups.SLOTS[0]})
    pickups.approve(pid, admin)
    return pid
p1, p2, p3 = book(), book("Laptops"), book("Batteries", 2)
a2 = new_ids[1]
pickups.assign(p1, a1, admin); pickups.assign(p2, a2, admin)
assert [r["id"] for r in pickups.search(agent_id=a1)] == [p1] and [r["id"] for r in pickups.search(agent_id=a2)] == [p2]
raises(pickups.WorkflowError, lambda: pickups.assign(p3, 99999, admin), "valid pickup agent")
raises(PermissionError, lambda: pickups.assign(p3, a1, uid))
# an agent can't touch or verify another agent's pickup
raises(PermissionError, lambda: pickups.start(p2, a1), "not assigned to you")
raises(pickups.WorkflowError, lambda: pickups.check_qr(a1, pickups.get(p2)["qr_token"]), "assigned to")

# ---- edit details
agents.update(admin, a1, "Agent One Renamed", "agent.one", "9111111111", "Alwal", "ts01aa0001")
assert auth.authenticate("agent.user1", "Passw0rd1", "AGENT")[0] is None            # old login id no longer exists
assert auth.authenticate("agent.one", "Passw0rd1", "AGENT")[0]["name"] == "Agent One Renamed"
raises(agents.AgentError, lambda: agents.update(admin, a1, "Agent One", "new2@mail.com", "9111111111"), "already used")
agents.update(admin, a1, "Agent One Renamed", "agent.one", "9111111111", "Alwal")     # same login id is fine

# ---- deactivate: cannot log in, cannot be assigned, existing session is rejected, actions are blocked
sess = auth.authenticate("agent.one", "Passw0rd1", "AGENT")[0]
open_ = agents.set_active(admin, a1, False)
assert [o["id"] for o in open_] == [p1]
u, err = auth.authenticate("agent.one", "Passw0rd1", "AGENT")
assert u is None and err == auth.INACTIVE_MSG
assert auth.authenticate("agent.one", "wrongpass", "AGENT")[1] == "Invalid credentials for this role."   # no leak without the password
assert auth.login("agent.one", "Passw0rd1", "AGENT") is None
assert auth.session_user(sess) is None and auth.is_deactivated(sess)
raises(pickups.WorkflowError, lambda: pickups.assign(p3, a1, admin), "deactivated")
assert a1 not in [a["id"] for a in agents.active_agents()] and a1 in [a["id"] for a in agents.list_agents()]
raises(PermissionError, lambda: pickups.start(p1, a1), "deactivated")
raises(PermissionError, lambda: pickups.complete(a1, 1, "Used", 0.3, "QR", token=pickups.get(p1)["qr_token"]), "deactivated")
# open pickup of the inactive agent can be moved to an active agent
pickups.assign(p1, new_ids[2], admin)
assert pickups.get(p1)["agent_id"] == new_ids[2]
# an IN_PROGRESS pickup stuck with an inactive agent can be rescued; with an active agent it cannot be reassigned
pickups.start(p2, a2)
raises(pickups.WorkflowError, lambda: pickups.assign(p2, new_ids[3], admin), "cannot be changed")
agents.set_active(admin, a2, False)
pickups.assign(p2, new_ids[3], admin)
assert pickups.get(p2)["status"] == "ASSIGNED" and pickups.get(p2)["agent_id"] == new_ids[3]
# reactivate -> can log in again
agents.set_active(admin, a1, True)
assert auth.authenticate("agent.one", "Passw0rd1", "AGENT")[0]

# ---- reset credentials (also clears a lock-out)
for _ in range(auth.MAX_FAILS):
    auth.authenticate("new2@mail.com", "bad", "AGENT")
assert auth.authenticate("new2@mail.com", "Passw0rd2", "AGENT")[0] is None            # locked out
agents.reset_password(admin, a2, "Brand-New9")
assert auth.authenticate("new2@mail.com", "Passw0rd2", "AGENT")[0] is None            # old password is dead
assert auth.authenticate("new2@mail.com", "Brand-New9", "AGENT")[1] == auth.INACTIVE_MSG   # lock-out cleared; a2 is still deactivated here
agents.set_active(admin, a2, True)
assert auth.authenticate("new2@mail.com", "Brand-New9", "AGENT")[0]
raises(agents.AgentError, lambda: agents.reset_password(admin, a2, "weak"), "8 characters")
raises(agents.AgentError, lambda: agents.reset_password(admin, uid, "Brand-New9"), "not found")   # not an agent

# ---- an agent changes their own password
assert auth.change_password(a1, "nope", "Another-Pass1") == "Your current password is not correct."
assert "8 characters" in auth.change_password(a1, "Passw0rd1", "short")
assert auth.change_password(a1, "Passw0rd1", "Another-Pass1") is None
assert auth.authenticate("agent.one", "Passw0rd1", "AGENT")[0] is None and auth.authenticate("agent.one", "Another-Pass1", "AGENT")[0]

# ---- new agent completes a pickup: QR verification, points once, status + ledger consistent
agent3 = new_ids[2]                       # holds p1 (Mobiles x1, Used)
tok = pickups.get(p1)["qr_token"]
before = db.one("SELECT points FROM users WHERE id=?", (uid,))["points"]
pts = pickups.complete(agent3, 1, "Used", 0.25, "QR", token=tok)
assert pts == rewards.compute_points("Mobiles", 1, "Used", False, True)[0]
row = pickups.get(p1)
assert row["status"] == "COMPLETED" and row["verified_by"] == agent3 and row["weight_kg"] == 0.25 and row["verify_method"] == "QR"
assert db.one("SELECT points FROM users WHERE id=?", (uid,))["points"] == before + pts
raises(pickups.WorkflowError, lambda: pickups.complete(agent3, 1, "Used", 0.25, "QR", token=tok), "already verified")
assert db.one("SELECT points FROM users WHERE id=?", (uid,))["points"] == before + pts and rewards.integrity_problems() == []

# ---- seeding never resurrects renamed / deactivated demo agents
demo = db.one("SELECT id FROM users WHERE email='agent@ecocollect.com'")["id"]
agents.update(admin, demo, "Ravi K", "ravi.k", "9999999999")
agents.set_active(admin, demo, False)
db._READY.clear(); db.init_db()
assert db.one("SELECT COUNT(*) n FROM users WHERE email='agent@ecocollect.com'")["n"] == 0
assert db.one("SELECT active FROM users WHERE id=?", (demo,))["active"] == 0
print("AGENT MANAGEMENT TESTS PASSED")
