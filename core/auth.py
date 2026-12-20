"""Accounts: registration, login (email or username), deactivated-account handling, password hashing."""
import hashlib
import hmac
import os
import re
import time
from core import db

_FAILS = {}  # login id -> (count, first_failure_time); in-memory brute-force throttle
MAX_FAILS, WINDOW = 5, 600
EMAIL_RE = r"[^@\s]+@[^@\s]+\.[^@\s]+"

INACTIVE_MSG = "This account has been deactivated. Please contact the EcoCollect administrator."


def hash_password(pw, salt=None):
    salt = salt or os.urandom(16).hex()
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 120_000).hex()
    return f"{salt}${h}"


def verify_password(pw, stored):
    try:
        salt = stored.split("$")[0]
        return hmac.compare_digest(hash_password(pw, salt), stored)
    except (ValueError, AttributeError):
        return False


def password_problem(pw, strict=False):
    """Return a message if the password is too weak, else None. strict (agents/admin-created): 8+ chars, letter + digit."""
    if strict:
        if len(pw or "") < 8 or not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
            return "Password must be at least 8 characters and contain both letters and numbers."
    elif len(pw or "") < 6:
        return "Password must be at least 6 characters."
    return None


def register(name, email, phone, password):
    email = email.strip().lower()
    if not name.strip() or not re.match(EMAIL_RE, email):
        return None, "Enter your name and a valid email."
    if len(password) < 6:
        return None, "Password must be at least 6 characters."
    if db.one("SELECT id FROM users WHERE lower(email)=?", (email,)):
        return None, "This email is already registered."
    uid = db.execute(
        "INSERT INTO users(name,email,phone,password_hash,role,created_at,active) VALUES(?,?,?,?,?,?,1)",
        (name.strip(), email, phone.strip(), hash_password(password), "USER", db.now()))
    return uid, None


def locked(login_id):
    n, t0 = _FAILS.get(login_id.strip().lower(), (0, 0))
    return n >= MAX_FAILS and time.time() - t0 < WINDOW


def clear_lock(login_id):
    _FAILS.pop(login_id.strip().lower(), None)


def authenticate(login_id, password, role):
    """Return (user_dict, None) on success or (None, message). Deactivated accounts are only revealed after a correct password."""
    key = (login_id or "").strip().lower()
    if not key or not password:
        return None, "Enter your login ID and password."
    if locked(key):
        return None, "Too many failed attempts. Please wait 10 minutes and try again."
    u = db.one("SELECT * FROM users WHERE lower(email)=?", (key,))
    if not u or u["role"] != role or not verify_password(password, u["password_hash"]):
        n, t0 = _FAILS.get(key, (0, time.time()))
        _FAILS[key] = (n + 1, t0 if time.time() - t0 < WINDOW else time.time())
        return None, "Invalid credentials for this role."
    if u.get("active") == 0:
        return None, INACTIVE_MSG
    _FAILS.pop(key, None)
    return {"id": u["id"], "name": u["name"], "role": u["role"]}, None


def login(email, password, role):
    """Backwards-compatible wrapper: the user dict or None."""
    return authenticate(email, password, role)[0]


def session_user(user):
    """Re-validate a session user against the database (role changes, deleted or deactivated accounts)."""
    if not user:
        return None
    u = db.one("SELECT id,name,role,active FROM users WHERE id=?", (user["id"],))
    if not u or u["role"] != user["role"] or u.get("active") == 0:
        return None
    return {"id": u["id"], "name": u["name"], "role": u["role"]}


def is_deactivated(user):
    if not user:
        return False
    u = db.one("SELECT active FROM users WHERE id=?", (user["id"],))
    return bool(u and u["active"] == 0)


def change_password(user_id, old, new):
    """Let a signed-in person change their own password (needs the current one)."""
    u = db.one("SELECT id,role,password_hash FROM users WHERE id=?", (user_id,))
    if not u or not verify_password(old or "", u["password_hash"]):
        return "Your current password is not correct."
    msg = password_problem(new, strict=u["role"] in ("AGENT", "ADMIN"))
    if msg:
        return msg
    if verify_password(new, u["password_hash"]):
        return "Choose a password different from the current one."
    db.execute("UPDATE users SET password_hash=?, updated_at=? WHERE id=?", (hash_password(new), db.now(), user_id))
    return None
