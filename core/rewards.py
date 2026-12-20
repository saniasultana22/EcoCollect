"""Admin-configurable reward rules, atomic point crediting/debiting, reward catalog and redemptions."""
import math
import secrets
from core import db

CATEGORIES = ["Mobiles", "Laptops", "Batteries", "Charger & Cables", "Electronics", "Others"]
CONDITIONS = ["Working", "Used", "Damaged / Not working"]
DEFAULT_RULES = {"Mobiles": (100, 0.2), "Laptops": (150, 2.5), "Batteries": (40, 0.1),
                 "Charger & Cables": (20, 0.15), "Electronics": (120, 8.0), "Others": (30, 1.0)}
DEFAULT_SETTINGS = {"cond_Working": "1.2", "cond_Used": "1.0", "cond_Damaged / Not working": "0.8",
                    "ai_bonus": "10", "verified_bonus": "10", "bulk_threshold": "5", "bulk_bonus": "25"}
DEFAULT_CATALOG = [
    ("Plant a sapling", "A tree planted in your name by our green partners.", "🌱", 100, None),
    ("Eco-friendly tote bag", "Reusable cotton tote bag.", "👜", 150, 200),
    ("₹50 mobile recharge", "Prepaid recharge code, valid on all major networks.", "📱", 200, None),
    ("Steel water bottle", "750 ml reusable stainless-steel bottle.", "🥤", 250, 100),
    ("Eco-friendly gift", "Bamboo desk set with seed-paper notebook.", "🎁", 300, 100),
    ("₹100 shopping voucher", "Digital voucher for partner online stores.", "🛍️", 400, None),
    ("₹150 mobile recharge", "Prepaid recharge code, valid on all major networks.", "📲", 500, None),
    ("Premium eco gift hamper", "Solar power bank, bamboo cutlery and a plant kit.", "🌿", 500, 50),
    ("₹250 shopping voucher", "Digital voucher for partner online stores.", "💳", 750, None),
    ("Donate to e-waste education drive", "We fund recycling awareness in a school on your behalf.", "🎓", 1000, None),
]


class RewardError(Exception):
    pass


def seed_defaults():
    with db.tx() as c:
        for cat, (pts, kg) in DEFAULT_RULES.items():
            c.execute("INSERT OR IGNORE INTO reward_rules(category,base_points,est_kg) VALUES(?,?,?)", (cat, pts, kg))
        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
        if c.execute("SELECT COUNT(*) FROM reward_catalog").fetchone()[0] == 0:
            for name, desc, icon, cost, stock in DEFAULT_CATALOG:
                c.execute("INSERT INTO reward_catalog(name,description,icon,cost,stock,active) VALUES(?,?,?,?,?,1)",
                          (name, desc, icon, cost, stock))


def get_rules():
    cats = {r["category"]: {"base": int(r["base_points"]), "kg": float(r["est_kg"])} for r in db.query("SELECT * FROM reward_rules")}
    s = {r["key"]: r["value"] for r in db.query("SELECT * FROM settings")}
    g = lambda k: s.get(k, DEFAULT_SETTINGS[k])
    return {"cats": cats, "cond": {c: float(g(f"cond_{c}")) for c in CONDITIONS},
            "ai_bonus": int(float(g("ai_bonus"))), "verified_bonus": int(float(g("verified_bonus"))),
            "bulk_threshold": int(float(g("bulk_threshold"))), "bulk_bonus": int(float(g("bulk_bonus")))}


def compute_points(category, qty, condition, ai_match=False, verified=True, rules=None):
    """points = base x qty x condition (+ bulk bonus) (+ AI-match bonus) (+ verified-pickup bonus)."""
    r = rules or get_rules()
    core_pts = math.floor(r["cats"][category]["base"] * qty * r["cond"][condition] + 0.5)
    bulk = r["bulk_bonus"] if r["bulk_threshold"] > 0 and qty >= r["bulk_threshold"] else 0
    parts = {"Base × quantity × condition": core_pts, "Bulk bonus": bulk,
             "AI-match bonus": r["ai_bonus"] if ai_match else 0,
             "Verified-pickup bonus": r["verified_bonus"] if verified else 0}
    return sum(parts.values()), parts


def estimate(category, qty, condition, ai_match=False, verified=True):
    return compute_points(category, qty, condition, ai_match, verified)[0]


def est_kg(category, qty, rules=None):
    return (rules or get_rules())["cats"][category]["kg"] * qty


# ---------- point movements (always inside a transaction, always with a ledger row) ----------
def credit(c, user_id, pts, kind, reason, pickup_id=None, actor_id=None):
    if pts == 0:
        return
    cur = c.execute("UPDATE users SET points=points+? WHERE id=? AND points+?>=0", (pts, user_id, pts))
    if cur.rowcount != 1:
        raise RewardError("Insufficient points or unknown user.")
    c.execute("INSERT INTO ledger(user_id,pickup_id,points,reason,created_at,kind,actor_id) VALUES(?,?,?,?,?,?,?)",
              (user_id, pickup_id, pts, reason, db.now(), kind, actor_id))


def _admin(actor_id):
    u = db.one("SELECT id,role FROM users WHERE id=?", (actor_id,))
    if not u or u["role"] != "ADMIN":
        raise PermissionError("Only an administrator can do this.")
    return u


def adjust_points(actor_id, user_id, delta, reason):
    """Admin bonus (+) or deduction (-). A reason is mandatory and the balance can never go negative."""
    _admin(actor_id)
    if not isinstance(delta, int) or delta == 0 or abs(delta) > 100000:
        raise RewardError("Enter a non-zero whole number of points (max 100000).")
    if len((reason or "").strip()) < 3:
        raise RewardError("A reason is required.")
    if not db.one("SELECT id FROM users WHERE id=? AND role='USER'", (user_id,)):
        raise RewardError("Choose a valid user.")
    with db.tx() as c:
        credit(c, user_id, delta, "BONUS" if delta > 0 else "DEDUCT", reason.strip(), None, actor_id)


def redeem(user_id, reward_id, expected_cost):
    """Atomic redemption: balance, stock and ledger change together or not at all."""
    if not db.one("SELECT id FROM users WHERE id=? AND role='USER'", (user_id,)):
        raise PermissionError("Only customers can redeem rewards.")
    code = "ECO-" + secrets.token_hex(4).upper()
    with db.tx() as c:
        r = c.execute("SELECT * FROM reward_catalog WHERE id=? AND active=1", (reward_id,)).fetchone()
        if not r:
            raise RewardError("This reward is no longer available.")
        if r["cost"] != expected_cost:
            raise RewardError("The cost of this reward just changed - please review and try again.")
        if r["stock"] is not None and c.execute("UPDATE reward_catalog SET stock=stock-1 WHERE id=? AND stock>0", (reward_id,)).rowcount != 1:
            raise RewardError("Sorry, this reward is out of stock.")
        credit(c, user_id, -r["cost"], "REDEEM", f"Redeemed: {r['name']}", None, user_id)
        c.execute("INSERT INTO redemptions(user_id,item,cost,code,created_at,reward_id,status) VALUES(?,?,?,?,?,?,'ISSUED')",
                  (user_id, r["name"], r["cost"], code, db.now(), reward_id))
    return code


def set_redemption_status(actor_id, redemption_id, new_status):
    """ISSUED -> FULFILLED, or ISSUED -> CANCELLED (refunds points once, restocks)."""
    _admin(actor_id)
    if new_status not in ("FULFILLED", "CANCELLED"):
        raise RewardError("Invalid status.")
    with db.tx() as c:
        r = c.execute("SELECT * FROM redemptions WHERE id=?", (redemption_id,)).fetchone()
        if not r or c.execute("UPDATE redemptions SET status=? WHERE id=? AND status='ISSUED'", (new_status, redemption_id)).rowcount != 1:
            raise RewardError("Only redemptions that are still ISSUED can be changed.")
        if new_status == "CANCELLED":
            credit(c, r["user_id"], r["cost"], "REFUND", f"Refund: {r['item']} ({r['code']})", None, actor_id)
            if r["reward_id"]:
                c.execute("UPDATE reward_catalog SET stock=stock+1 WHERE id=? AND stock IS NOT NULL", (r["reward_id"],))


# ---------- admin configuration ----------
def save_rules(actor_id, cat_rows, settings):
    _admin(actor_id)
    for r in cat_rows:
        if r["category"] not in CATEGORIES or not (0 <= int(r["base_points"]) <= 10000) or not (0 <= float(r["est_kg"]) <= 1000):
            raise RewardError(f"Invalid values for {r.get('category')}.")
    for c_ in CONDITIONS:
        if not (0 <= float(settings[f"cond_{c_}"]) <= 5):
            raise RewardError("Condition multipliers must be between 0 and 5.")
    for k in ("ai_bonus", "verified_bonus", "bulk_bonus"):
        if not (0 <= int(settings[k]) <= 10000):
            raise RewardError("Bonuses must be between 0 and 10000.")
    if not (0 <= int(settings["bulk_threshold"]) <= 1000):
        raise RewardError("Bulk threshold must be between 0 and 1000.")
    with db.tx() as c:
        for r in cat_rows:
            c.execute("UPDATE reward_rules SET base_points=?, est_kg=? WHERE category=?", (int(r["base_points"]), float(r["est_kg"]), r["category"]))
        for k, v in settings.items():
            c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (k, str(v)))


def catalog(active_only=True):
    return db.query("SELECT * FROM reward_catalog" + (" WHERE active=1" if active_only else "") + " ORDER BY cost, id")


def _check_item(name, cost, stock):
    if not (2 <= len((name or "").strip()) <= 60):
        raise RewardError("Reward name must be 2-60 characters.")
    if not isinstance(cost, int) or not (1 <= cost <= 100000):
        raise RewardError("Cost must be a whole number between 1 and 100000.")
    if stock is not None and (not isinstance(stock, int) or stock < 0):
        raise RewardError("Stock must be empty (unlimited) or a non-negative whole number.")


def catalog_add(actor_id, name, description, icon, cost, stock):
    _admin(actor_id)
    _check_item(name, cost, stock)
    db.execute("INSERT INTO reward_catalog(name,description,icon,cost,stock,active) VALUES(?,?,?,?,?,1)",
               (name.strip(), (description or "").strip(), (icon or "🎁").strip()[:4], cost, stock))


def catalog_update(actor_id, rows):
    _admin(actor_id)
    for r in rows:
        _check_item(r["name"], r["cost"], r["stock"])
    with db.tx() as c:
        for r in rows:
            c.execute("UPDATE reward_catalog SET name=?, description=?, icon=?, cost=?, stock=?, active=? WHERE id=?",
                      (r["name"].strip(), r["description"], r["icon"], r["cost"], r["stock"], int(bool(r["active"])), r["id"]))


def integrity_problems():
    """Users whose balance differs from the sum of their ledger (should always be empty)."""
    return db.query("""SELECT u.id, u.name, u.points AS balance, COALESCE(SUM(l.points),0) AS ledger_total
                       FROM users u LEFT JOIN ledger l ON l.user_id=u.id WHERE u.role='USER'
                       GROUP BY u.id HAVING u.points != COALESCE(SUM(l.points),0)""")
