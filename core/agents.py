"""Dynamic pickup-agent management (admin only): create, edit, activate/deactivate, reset credentials."""
import re
from core import auth, db

LOGIN_RE = r"^[a-z0-9][a-z0-9._@+\-]{2,59}$"


class AgentError(Exception):
    pass


def _admin(actor_id):
    u = db.one("SELECT id,role FROM users WHERE id=?", (actor_id,))
    if not u or u["role"] != "ADMIN":
        raise PermissionError("Only an administrator can manage agents.")
    return u


def _agent(agent_id):
    a = db.one("SELECT * FROM users WHERE id=? AND role='AGENT'", (agent_id,))
    if not a:
        raise AgentError("Agent not found.")
    return a


def _clean(name, login_id, phone):
    name, login_id, phone = (name or "").strip(), (login_id or "").strip().lower(), (phone or "").strip()
    if len(name) < 2 or len(name) > 80:
        raise AgentError("Enter the agent's full name (2-80 characters).")
    if not re.match(LOGIN_RE, login_id) or ("@" in login_id and not re.match(auth.EMAIL_RE, login_id)):
        raise AgentError("Login ID must be a valid email or a username of 3-60 letters, digits, dots, dashes or underscores (no spaces).")
    digits = re.sub(r"\D", "", phone)
    if not re.fullmatch(r"[\d+\-\s()]+", phone) or not (7 <= len(digits) <= 15):
        raise AgentError("Enter a valid phone number (7-15 digits).")
    return name, login_id, phone


def list_agents(active=None):
    """All agents with live workload numbers. active: True / False / None (all)."""
    sql = """SELECT a.id, a.name, a.email AS login_id, a.phone, a.service_area, a.vehicle_no,
                    COALESCE(a.active,1) AS active, a.created_at,
                    (SELECT COUNT(*) FROM pickups p WHERE p.agent_id=a.id AND p.status IN ('ASSIGNED','IN_PROGRESS')) AS open_pickups,
                    (SELECT COUNT(*) FROM pickups p WHERE p.agent_id=a.id AND p.status='COMPLETED') AS completed
             FROM users a WHERE a.role='AGENT'"""
    if active is not None:
        sql += f" AND COALESCE(a.active,1)={1 if active else 0}"
    return db.query(sql + " ORDER BY a.name COLLATE NOCASE, a.id")


def active_agents():
    return list_agents(active=True)


def create(actor_id, name, login_id, phone, password, service_area="", vehicle_no="", active=True):
    _admin(actor_id)
    name, login_id, phone = _clean(name, login_id, phone)
    msg = auth.password_problem(password, strict=True)
    if msg:
        raise AgentError(msg)
    if (password or "").lower() in (login_id, login_id.split("@")[0]):
        raise AgentError("The password must not be the same as the login ID.")
    if db.one("SELECT id FROM users WHERE lower(email)=?", (login_id,)):
        raise AgentError("This login ID is already used by another account.")
    try:
        return db.execute(
            """INSERT INTO users(name,email,phone,password_hash,role,created_at,active,service_area,vehicle_no,updated_at,created_by)
               VALUES(?,?,?,?,'AGENT',?,?,?,?,?,?)""",
            (name, login_id, phone, auth.hash_password(password), db.now(), 1 if active else 0,
             (service_area or "").strip()[:80], (vehicle_no or "").strip().upper()[:20], db.now(), actor_id))
    except Exception as e:  # UNIQUE race
        if "UNIQUE" in str(e).upper():
            raise AgentError("This login ID is already used by another account.") from None
        raise


def update(actor_id, agent_id, name, login_id, phone, service_area="", vehicle_no=""):
    _admin(actor_id)
    _agent(agent_id)
    name, login_id, phone = _clean(name, login_id, phone)
    if db.one("SELECT id FROM users WHERE lower(email)=? AND id!=?", (login_id, agent_id)):
        raise AgentError("This login ID is already used by another account.")
    db.execute("UPDATE users SET name=?, email=?, phone=?, service_area=?, vehicle_no=?, updated_at=? WHERE id=? AND role='AGENT'",
               (name, login_id, phone, (service_area or "").strip()[:80], (vehicle_no or "").strip().upper()[:20], db.now(), agent_id))


def open_pickups(agent_id):
    return db.query("""SELECT p.id, p.status, p.pickup_date, p.slot, u.name AS customer FROM pickups p JOIN users u ON u.id=p.user_id
                       WHERE p.agent_id=? AND p.status IN ('ASSIGNED','IN_PROGRESS') ORDER BY p.id""", (agent_id,))


def set_active(actor_id, agent_id, active):
    """Activate / deactivate. A deactivated agent cannot log in (an open session ends on its next action) and
    cannot be assigned new pickups. Returns the open pickups still assigned, for the admin to reassign."""
    _admin(actor_id)
    _agent(agent_id)
    db.execute("UPDATE users SET active=?, updated_at=? WHERE id=?", (1 if active else 0, db.now(), agent_id))
    return [] if active else open_pickups(agent_id)


def reset_password(actor_id, agent_id, new_password):
    _admin(actor_id)
    a = _agent(agent_id)
    msg = auth.password_problem(new_password, strict=True)
    if msg:
        raise AgentError(msg)
    if (new_password or "").lower() in (a["email"], a["email"].split("@")[0]):
        raise AgentError("The password must not be the same as the login ID.")
    db.execute("UPDATE users SET password_hash=?, updated_at=? WHERE id=?", (auth.hash_password(new_password), db.now(), agent_id))
    auth.clear_lock(a["email"])  # a locked-out agent can try again immediately with the new password
