"""Pickup workflow: booking, status transitions, QR verification and completion (with reward credit)."""
import hmac
from datetime import date
from core import db, qr, rewards
from core.areas import OTHER_AREA
from core.rewards import CATEGORIES, CONDITIONS

ACTIVE = ("PENDING", "APPROVED", "ASSIGNED", "IN_PROGRESS")
SLOTS = ["9:00 AM - 11:00 AM", "11:00 AM - 1:00 PM", "2:00 PM - 4:00 PM", "4:00 PM - 6:00 PM"]


class WorkflowError(Exception):
    pass


def _actor(actor_id, *roles):
    u = db.one("SELECT id,name,role,active FROM users WHERE id=?", (actor_id,))
    if not u or u["role"] not in roles:
        raise PermissionError("You are not allowed to do this.")
    if u.get("active") == 0:
        raise PermissionError("This account has been deactivated. Please contact the administrator.")
    return u


def _event(c, pid, actor_id, action, note=""):
    c.execute("INSERT INTO pickup_events(pickup_id,actor_id,action,note,created_at) VALUES(?,?,?,?,?)",
              (pid, actor_id, action, note, db.now()))


def get(pid):
    return db.one("""SELECT p.*, u.name AS customer, u.email, u.phone, a.name AS agent, COALESCE(a.active,1) AS agent_active FROM pickups p
                     JOIN users u ON u.id=p.user_id LEFT JOIN users a ON a.id=p.agent_id WHERE p.id=?""", (pid,))


def events(pid):
    return db.query("""SELECT e.created_at, e.action, COALESCE(u.name,'system') AS by, e.note FROM pickup_events e
                       LEFT JOIN users u ON u.id=e.actor_id WHERE e.pickup_id=? ORDER BY e.id""", (pid,))


def search(text="", statuses=None, agent_id=None):
    sql = """SELECT p.*, u.name AS customer, u.email, u.phone, a.name AS agent, COALESCE(a.active,1) AS agent_active FROM pickups p
             JOIN users u ON u.id=p.user_id LEFT JOIN users a ON a.id=p.agent_id WHERE 1=1"""
    params = []
    if statuses:
        sql += f" AND p.status IN ({','.join('?' * len(statuses))})"
        params += list(statuses)
    if agent_id:
        sql += " AND p.agent_id=?"
        params.append(agent_id)
    text = (text or "").strip()
    if text:
        like = f"%{text}%"
        sql += " AND (CAST(p.id AS TEXT)=? OR u.name LIKE ? OR u.email LIKE ? OR p.address LIKE ? OR p.area LIKE ? OR p.category LIKE ? OR p.brand LIKE ?)"
        params += [text.lstrip("#"), like, like, like, like, like, like]
    return db.query(sql + " ORDER BY p.id DESC", params)


# ---------------- booking ----------------
def create_pickup(user_id, d):
    _actor(user_id, "USER")
    if d["category"] not in CATEGORIES or d["condition"] not in CONDITIONS:
        raise WorkflowError("Choose a valid category and condition.")
    qty = d["quantity"]
    if not isinstance(qty, int) or not (1 <= qty <= 50):
        raise WorkflowError("Quantity must be between 1 and 50.")
    if len((d["address"] or "").strip()) < 5:
        raise WorkflowError("Please enter the full pickup address.")
    if not d.get("slot") or str(d["pickup_date"]) < date.today().isoformat():
        raise WorkflowError("Choose a pickup date (today or later) and a time slot.")
    if d["slot"] not in SLOTS:
        raise WorkflowError("Choose one of the available time slots.")
    ts = db.now()
    with db.tx() as c:  # booking row + QR token are written atomically
        pid = c.execute(
            """INSERT INTO pickups(user_id,category,brand,condition,quantity,description,photo_path,ai_label,ai_confidence,
               ai_match,area,address,pickup_date,slot,status,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'PENDING',?,?)""",
            (user_id, d["category"], d.get("brand", ""), d["condition"], qty, d.get("description", ""), d.get("photo_path"),
             d.get("ai_label"), d.get("ai_confidence"), int(bool(d.get("ai_match"))), d.get("area"), d["address"].strip(),
             str(d["pickup_date"]), d["slot"], ts, ts)).lastrowid
        c.execute("UPDATE pickups SET qr_token=? WHERE id=?", (qr.make_token(pid), pid))
        _event(c, pid, user_id, "BOOKED")
    return pid


def address_text(p):
    """Printable full address of a pickup (used for the optional plain 'open in Maps' link)."""
    area = "" if p.get("area") in (None, "", OTHER_AREA) else f"{p['area']}, "
    return f"{p['address']}, {area}Hyderabad, Telangana, India"


# ---------------- status transitions ----------------
def _move(pid, allowed, new, actor_id, action, note="", extra_sql="", extra=()):
    with db.tx() as c:
        cur = c.execute(f"UPDATE pickups SET status=?, updated_at=?{extra_sql} WHERE id=? AND status IN ({','.join('?' * len(allowed))})",
                        (new, db.now(), *extra, pid, *allowed))
        if cur.rowcount != 1:
            raise WorkflowError("This pickup cannot be changed from its current status. Refresh and try again.")
        _event(c, pid, actor_id, action, note)


def approve(pid, actor_id):
    _actor(actor_id, "ADMIN")
    _move(pid, ("PENDING",), "APPROVED", actor_id, "APPROVED")


def assign(pid, agent_id, actor_id):
    """Assign (or reassign) a pickup to an ACTIVE agent taken from the database."""
    _actor(actor_id, "ADMIN")
    ag = db.one("SELECT id,name,active FROM users WHERE id=? AND role='AGENT'", (agent_id,))
    if not ag:
        raise WorkflowError("Choose a valid pickup agent.")
    if ag["active"] == 0:
        raise WorkflowError(f"{ag['name']} is deactivated and cannot receive new pickups. Activate the account or choose another agent.")
    p = db.one("""SELECT p.status, a.active AS cur_active FROM pickups p LEFT JOIN users a ON a.id=p.agent_id WHERE p.id=?""", (pid,))
    if not p:
        raise WorkflowError("Pickup not found.")
    allowed = ("PENDING", "APPROVED", "ASSIGNED")
    if p["status"] == "IN_PROGRESS" and p["cur_active"] == 0:  # rescue a pickup stuck with a deactivated agent
        allowed += ("IN_PROGRESS",)
    _move(pid, allowed, "ASSIGNED", actor_id, "ASSIGNED", f"to {ag['name']}", ", agent_id=?", (agent_id,))


def start(pid, agent_id):
    _actor(agent_id, "AGENT")
    p = db.one("SELECT agent_id FROM pickups WHERE id=?", (pid,))
    if not p or p["agent_id"] != agent_id:
        raise PermissionError("This pickup is not assigned to you.")
    _move(pid, ("ASSIGNED",), "IN_PROGRESS", agent_id, "STARTED")


def cancel(pid, actor_id, reason=""):
    u = _actor(actor_id, "ADMIN", "USER")
    p = db.one("SELECT user_id FROM pickups WHERE id=?", (pid,))
    if not p:
        raise WorkflowError("Pickup not found.")
    if u["role"] == "USER":
        if p["user_id"] != actor_id:
            raise PermissionError("You can only cancel your own pickups.")
        allowed = ("PENDING", "APPROVED")
    else:
        if len((reason or "").strip()) < 3:
            raise WorkflowError("Please give a reason for cancelling.")
        allowed = ACTIVE
    _move(pid, allowed, "CANCELLED", actor_id, "CANCELLED", reason, ", cancel_reason=?", (reason,))


# ---------------- QR verification & completion ----------------
def check_qr(agent_id, token):
    """Validate a scanned/typed code for this agent. Returns the pickup or raises WorkflowError with a clear reason."""
    _actor(agent_id, "AGENT")
    t = qr.normalize(token)
    pid = qr.parse(t)
    if pid is None:
        raise WorkflowError("Not a valid EcoCollect pickup code. Scan the whole QR or re-type the code exactly.")
    p = get(pid)
    if not p or not p["qr_token"] or not hmac.compare_digest(p["qr_token"].encode(), t.encode()):
        raise WorkflowError("This QR code is outdated or does not match the pickup record.")
    if p["status"] == "COMPLETED":
        raise WorkflowError(f"Pickup #{pid} was already verified on {p['completed_at']}. No duplicate rewards.")
    if p["status"] == "CANCELLED":
        raise WorkflowError(f"Pickup #{pid} was cancelled.")
    if p["agent_id"] != agent_id:
        raise WorkflowError(f"Pickup #{pid} is assigned to {p['agent'] or 'nobody yet'}, not to you.")
    if p["status"] not in ("ASSIGNED", "IN_PROGRESS"):
        raise WorkflowError(f"Pickup #{pid} is {p['status']} - it must be assigned before verification.")
    return p


def complete(actor_id, qty, condition, weight_kg=None, method="QR", token=None, pid=None, note=""):
    """Mark COMPLETED and credit reward points exactly once. method: 'QR' (agent) or 'ADMIN_MANUAL' (admin)."""
    if method == "QR":
        _actor(actor_id, "AGENT")
        p = check_qr(actor_id, token)
        allowed = ("ASSIGNED", "IN_PROGRESS")
    else:
        _actor(actor_id, "ADMIN")
        if len((note or "").strip()) < 5:
            raise WorkflowError("A note explaining the manual completion is required.")
        p = get(pid)
        if not p:
            raise WorkflowError("Pickup not found.")
        if p["status"] == "COMPLETED":
            raise WorkflowError(f"Pickup #{pid} was already completed on {p['completed_at']}. No points were added again.")
        if p["status"] == "CANCELLED":
            raise WorkflowError(f"Pickup #{pid} was cancelled and cannot be completed.")
        if weight_kg is None or not (0 < float(weight_kg) <= 500):
            raise WorkflowError("Enter the actual collected weight in kg (more than 0, up to 500).")
        allowed = ("APPROVED", "ASSIGNED", "IN_PROGRESS")
    if not isinstance(qty, int) or not (1 <= qty <= 50) or condition not in CONDITIONS:
        raise WorkflowError("Enter a valid quantity (1-50) and condition.")
    rules = rewards.get_rules()
    if weight_kg is None:
        weight_kg = rewards.est_kg(p["category"], qty, rules)
    if not (0 < float(weight_kg) <= 500):
        raise WorkflowError("Weight must be between 0 and 500 kg.")
    pts, _ = rewards.compute_points(p["category"], qty, condition, bool(p["ai_match"]), method == "QR", rules)
    ts = db.now()
    with db.tx() as c:
        cur = c.execute(f"""UPDATE pickups SET status='COMPLETED', quantity=?, condition=?, weight_kg=?, points_awarded=?,
                completed_at=?, qr_used_at=?, verified_by=?, verify_method=?, completion_note=?, updated_at=?
                WHERE id=? AND completed_at IS NULL AND status IN ({','.join('?' * len(allowed))})""",
                        (qty, condition, float(weight_kg), pts, ts, ts if method == "QR" else None, actor_id, method, note, ts, p["id"], *allowed))
        if cur.rowcount != 1:
            raise WorkflowError("This pickup was already completed or changed. No points were added.")
        rewards.credit(c, p["user_id"], pts, "PICKUP", f"Pickup #{p['id']} verified ({method})", p["id"], actor_id)
        _event(c, p["id"], actor_id, "COMPLETED", f"{method}: {qty} item(s), {float(weight_kg):.2f} kg, {pts} pts. {note}".strip())
    return pts
