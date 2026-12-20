"""Core end-to-end test (no Streamlit, no network): booking -> QR -> assignment -> verification -> completion -> analytics -> rewards -> migration."""
import os
import sys
import tempfile
from datetime import date, timedelta

os.environ["ECOCOLLECT_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from core import auth, db, pickups, qr, rewards  # noqa: E402

db.init_db()

# --- users, booking, QR
uid, _ = auth.register("Minnu", "minnu@x.com", "9", "secret1")
admin = auth.login("admin@ecocollect.com", "admin123", "ADMIN")["id"]
agent = auth.login("agent@ecocollect.com", "agent123", "AGENT")["id"]
agent2 = auth.login("agent2@ecocollect.com", "agent123", "AGENT")["id"]
tomorrow = (date.today() + timedelta(days=1)).isoformat()
ids = []
for name, cat, q in [("Alpha", "Laptops", 1), ("Bravo", "Mobiles", 6), ("Charlie", "Batteries", 2), ("Delta", "Electronics", 1)]:
    pid = pickups.create_pickup(uid, {"category": cat, "condition": "Used", "quantity": q, "address": f"12 {name} Street",
                                      "area": "Kompally", "pickup_date": tomorrow, "slot": "9:00 AM - 11:00 AM", "ai_label": cat, "ai_confidence": .9, "ai_match": True})
    ids.append(pid)
    p = pickups.get(pid)
    assert p["qr_token"] and qr.parse(p["qr_token"]) == pid and p["status"] == "PENDING"
    assert qr.png(p["qr_token"])[:8] == b"\x89PNG\r\n\x1a\n"
for bad in (dict(quantity=0), dict(address="x"), dict(slot="midnight"), dict(pickup_date="2000-01-01")):
    d = {"category": "Laptops", "condition": "Used", "quantity": 1, "address": "12 Alpha Street", "pickup_date": tomorrow, "slot": "s", **bad}
    try: pickups.create_pickup(uid, d); raise SystemExit(f"validation failed for {bad}")
    except pickups.WorkflowError: pass

# --- QR decode round trip incl. image upload + normalisation
import cv2, numpy as np
tok = pickups.get(ids[0])["qr_token"]
img = cv2.imdecode(np.frombuffer(qr.png(tok), np.uint8), 1)
small = cv2.resize(img, None, fx=.4, fy=.4)
noisy = cv2.GaussianBlur(small, (3, 3), 0)
assert qr.decode(cv2.imencode(".png", noisy)[1].tobytes()) == tok
assert qr.normalize(f"  \n{tok.upper().replace('EWP','ewp')} \n") == tok

# --- workflow permissions & transitions
for fn in (lambda: pickups.approve(ids[0], agent), lambda: pickups.assign(ids[0], agent, uid)):
    try: fn(); raise SystemExit("permission not enforced")
    except PermissionError: pass
for pid in ids: pickups.approve(pid, admin)
for pid in ids[:3]: pickups.assign(pid, agent, admin)
pickups.assign(ids[3], agent2, admin)
try: pickups.approve(ids[0], admin); raise SystemExit("bad transition allowed")
except pickups.WorkflowError: pass

# --- verification rules
try: pickups.check_qr(agent2, pickups.get(ids[0])["qr_token"]); raise SystemExit("wrong agent accepted")
except pickups.WorkflowError as e: assert "assigned to" in str(e)
try: pickups.check_qr(agent, "EWP:1:abc:def"); raise SystemExit
except pickups.WorkflowError: pass
forged = tok[:-1] + ("0" if tok[-1] != "0" else "1")
try: pickups.check_qr(agent, forged); raise SystemExit("forged accepted")
except pickups.WorkflowError: pass

# --- agent starts, verifies via QR
pickups.start(ids[0], agent)
pts0 = pickups.complete(agent, 1, "Working", 2.1, "QR", token=pickups.get(ids[0])["qr_token"])
exp = rewards.compute_points("Laptops", 1, "Working", True, True)[0]
assert pts0 == exp == round(150 * 1.2) + 10 + 10
assert db.one("SELECT points FROM users WHERE id=?", (uid,))["points"] == pts0
try: pickups.complete(agent, 1, "Working", 2.1, "QR", token=tok); raise SystemExit("double reward")
except pickups.WorkflowError: pass
assert db.one("SELECT points FROM users WHERE id=?", (uid,))["points"] == pts0
# --- admin manual completion needs a note; bulk bonus applies
try: pickups.complete(admin, 6, "Used", 0.9, "ADMIN_MANUAL", pid=ids[1], note="")
except pickups.WorkflowError: pass
else: raise SystemExit("manual completion without note")
try: pickups.complete(admin, 6, "Used", None, "ADMIN_MANUAL", pid=ids[1], note="Customer handed over at depot")
except pickups.WorkflowError as e: assert "weight" in str(e).lower()
else: raise SystemExit("manual completion without weight")
p2 = pickups.complete(admin, 6, "Used", 0.9, "ADMIN_MANUAL", pid=ids[1], note="Customer handed over at depot")
assert p2 == 600 + 25 + 10 + 0       # base*qty + bulk + ai ; no verified bonus without QR
try: pickups.complete(admin, 6, "Used", 0.9, "ADMIN_MANUAL", pid=ids[1], note="second try for the same pickup")
except pickups.WorkflowError as e: assert "already completed" in str(e)
else: raise SystemExit("duplicate manual completion allowed")
assert db.one("SELECT COUNT(*) n FROM ledger WHERE pickup_id=? AND kind='PICKUP'", (ids[1],))["n"] == 1
# --- cancellation rules
try: pickups.cancel(ids[1], uid); raise SystemExit("cancel completed")
except pickups.WorkflowError: pass
pickups.cancel(ids[2], admin, "Customer unreachable")
assert pickups.get(ids[2])["status"] == "CANCELLED"

# --- rewards admin: bonus, deduct, rules, catalog, security
bal = db.one("SELECT points FROM users WHERE id=?", (uid,))["points"]
for fn in (lambda: rewards.adjust_points(uid, uid, 500, "hack"), lambda: rewards.save_rules(agent, [], {}), lambda: rewards.catalog_add(uid, "x" * 5, "", "", 10, None)):
    try: fn(); raise SystemExit("unauthorised admin op allowed")
    except PermissionError: pass
rewards.adjust_points(admin, uid, 100, "Eco-champion bonus")
try: rewards.adjust_points(admin, uid, -10**6, "too much")
except rewards.RewardError: pass
else: raise SystemExit("negative balance allowed")
rewards.adjust_points(admin, uid, -50, "Offline voucher handed over")
assert db.one("SELECT points FROM users WHERE id=?", (uid,))["points"] == bal + 50
r = rewards.get_rules()
rewards.save_rules(admin, [{"category": c, "base_points": v["base"] + (10 if c == "Others" else 0), "est_kg": v["kg"]} for c, v in r["cats"].items()],
                   {**{f"cond_{k}": v for k, v in r["cond"].items()}, "ai_bonus": 10, "verified_bonus": 10, "bulk_threshold": 5, "bulk_bonus": 25})
assert rewards.get_rules()["cats"]["Others"]["base"] == r["cats"]["Others"]["base"] + 10
rewards.catalog_add(admin, "Tree-planting certificate", "Digital certificate", "📜", 120, 1)

# --- user redemption
cat = {c["name"]: c for c in rewards.catalog()}
assert len(cat) >= 10 and cat["Plant a sapling"]["cost"] == 100
code = rewards.redeem(uid, cat["Plant a sapling"]["id"], 100)
assert code.startswith("ECO-") and db.one("SELECT points FROM users WHERE id=?", (uid,))["points"] == bal + 50 - 100
for fn, exc in ((lambda: rewards.redeem(uid, cat["Plant a sapling"]["id"], 90), rewards.RewardError),
                (lambda: rewards.redeem(uid, cat["Donate to e-waste education drive"]["id"], 1000), rewards.RewardError)):
    try: fn(); raise SystemExit("bad redemption allowed")
    except exc: pass
cert = [c for c in rewards.catalog() if c["name"].startswith("Tree")][0]
rewards.adjust_points(admin, uid, 200, "top-up for test")
b1 = db.one("SELECT points FROM users WHERE id=?", (uid,))["points"]
rewards.redeem(uid, cert["id"], 120)
try: rewards.redeem(uid, cert["id"], 120); raise SystemExit("stock ignored")
except rewards.RewardError as e: assert "stock" in str(e)
rid = db.one("SELECT id FROM redemptions WHERE item LIKE 'Tree%'")["id"]
rewards.set_redemption_status(admin, rid, "CANCELLED")          # refund + restock, only once
try: rewards.set_redemption_status(admin, rid, "CANCELLED"); raise SystemExit("double refund")
except rewards.RewardError: pass
assert db.one("SELECT points FROM users WHERE id=?", (uid,))["points"] == b1
assert rewards.integrity_problems() == []

# --- analytics inputs come from real rows
row = db.one("SELECT COUNT(*) n, SUM(weight_kg) kg, SUM(points_awarded) pts FROM pickups WHERE status='COMPLETED'")
assert row["n"] == 2 and abs(row["kg"] - 3.0) < 1e-9 and row["pts"] == pts0 + p2

# --- migration from a v1 database
import sqlite3
d2 = tempfile.mkdtemp(); os.environ["ECOCOLLECT_DATA_DIR"] = d2
c = sqlite3.connect(os.path.join(d2, "ecocollect.db"))
c.executescript("""CREATE TABLE users(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,email TEXT UNIQUE,phone TEXT,password_hash TEXT,role TEXT DEFAULT 'USER',points INTEGER DEFAULT 0,created_at TEXT);
CREATE TABLE pickups(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,category TEXT,brand TEXT,condition TEXT,quantity INTEGER,description TEXT,photo_path TEXT,ai_label TEXT,ai_confidence REAL,ai_match INTEGER DEFAULT 0,area TEXT,address TEXT,lat REAL,lon REAL,pickup_date TEXT,slot TEXT,status TEXT DEFAULT 'PENDING',agent_id INTEGER,qr_token TEXT,points_awarded INTEGER DEFAULT 0,created_at TEXT,completed_at TEXT);
CREATE TABLE ledger(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,pickup_id INTEGER,points INTEGER,reason TEXT,created_at TEXT);
CREATE TABLE redemptions(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,item TEXT,cost INTEGER,code TEXT,created_at TEXT);
INSERT INTO users(name,email,role,points) VALUES('Old','o@x.com','USER',160);
INSERT INTO pickups(user_id,category,quantity,condition,address,area,lat,lon,status,qr_token) VALUES(1,'Laptops',1,'Used','a b c d','Kompally',17.54,78.487,'ASSIGNED','EWP:1:aa:bb');
INSERT INTO pickups(user_id,category,quantity,condition,address,area,lat,lon,status,qr_token) VALUES(1,'Mobiles',1,'Used','a b c d','Alwal',17.51,78.41,'PENDING',NULL);
INSERT INTO ledger(user_id,pickup_id,points,reason) VALUES(1,1,160,'old');""")
c.commit(); c.close()
db._READY.clear(); db.init_db()
old = db.query("SELECT id,geo_source,qr_token FROM pickups ORDER BY id")
assert old[0]["geo_source"] == "area" and old[1]["geo_source"] == "user"
assert all(qr.parse(o["qr_token"]) == o["id"] for o in old)           # broken/missing QR tokens repaired
assert db.one("SELECT kind FROM ledger")["kind"] == "PICKUP" and rewards.integrity_problems() == []
print("CORE FLOW TESTS PASSED")
