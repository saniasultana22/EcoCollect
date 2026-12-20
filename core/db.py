"""SQLite layer: schema, safe migrations for older databases, transactions and seed data."""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from core import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, email TEXT UNIQUE, phone TEXT,
  password_hash TEXT, role TEXT DEFAULT 'USER', points INTEGER DEFAULT 0, created_at TEXT,
  active INTEGER DEFAULT 1, service_area TEXT, vehicle_no TEXT, updated_at TEXT, created_by INTEGER);
CREATE TABLE IF NOT EXISTS pickups(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, category TEXT, brand TEXT,
  condition TEXT, quantity INTEGER, description TEXT, photo_path TEXT,
  ai_label TEXT, ai_confidence REAL, ai_match INTEGER DEFAULT 0,
  area TEXT, address TEXT, lat REAL, lon REAL, pickup_date TEXT, slot TEXT,
  status TEXT DEFAULT 'PENDING', agent_id INTEGER, qr_token TEXT,
  points_awarded INTEGER DEFAULT 0, created_at TEXT, completed_at TEXT,
  geo_source TEXT, geo_quality TEXT, geo_address TEXT, weight_kg REAL, qr_used_at TEXT,
  verified_by INTEGER, verify_method TEXT, completion_note TEXT, cancel_reason TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS pickup_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, pickup_id INTEGER, actor_id INTEGER, action TEXT, note TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, pickup_id INTEGER,
  points INTEGER, reason TEXT, created_at TEXT, kind TEXT, actor_id INTEGER);
CREATE TABLE IF NOT EXISTS redemptions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, item TEXT, cost INTEGER,
  code TEXT, created_at TEXT, reward_id INTEGER, status TEXT DEFAULT 'ISSUED');
CREATE TABLE IF NOT EXISTS reward_rules(category TEXT PRIMARY KEY, base_points INTEGER, est_kg REAL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS reward_catalog(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, description TEXT, icon TEXT,
  cost INTEGER, stock INTEGER, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS chat_messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, role TEXT, content TEXT, meta TEXT, created_at TEXT);
"""

# Columns added after the first release: applied to older databases automatically.
NEW_COLUMNS = {
    "users": [
        ("active", "INTEGER DEFAULT 1"),
        ("service_area", "TEXT"),
        ("vehicle_no", "TEXT"),
        ("updated_at", "TEXT"),
        ("created_by", "INTEGER"),
    ],
    "pickups": [
        ("geo_source", "TEXT"),
        ("geo_quality", "TEXT"),
        ("geo_address", "TEXT"),
        ("weight_kg", "REAL"),
        ("qr_used_at", "TEXT"),
        ("verified_by", "INTEGER"),
        ("verify_method", "TEXT"),
        ("completion_note", "TEXT"),
        ("cancel_reason", "TEXT"),
        ("updated_at", "TEXT"),
    ],
    "ledger": [
        ("kind", "TEXT"),
        ("actor_id", "INTEGER"),
    ],
    "redemptions": [
        ("reward_id", "INTEGER"),
        ("status", "TEXT DEFAULT 'ISSUED'"),
    ],
}

_READY = set()


def db_path():
    return os.path.join(config.data_dir(), "ecocollect.db")


def uploads_dir():
    d = os.path.join(config.data_dir(), "uploads")
    os.makedirs(d, exist_ok=True)
    return d


def now():
    return datetime.now().isoformat(timespec="seconds")


def _conn():
    c = sqlite3.connect(
        db_path(),
        timeout=15,
        isolation_level=None
    )
    c.row_factory = sqlite3.Row
    return c


def query(sql, params=()):
    c = _conn()
    try:
        return [dict(r) for r in c.execute(sql, params).fetchall()]
    finally:
        c.close()


def one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql, params=()):
    c = _conn()
    try:
        return c.execute(sql, params).lastrowid
    finally:
        c.close()


@contextmanager
def tx():
    """One atomic write transaction. Any exception rolls everything back."""
    c = _conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.execute("COMMIT")
    except BaseException:
        try:
            c.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        c.close()


def _migrate():
    for table, cols in NEW_COLUMNS.items():
        have = {
            r["name"]
            for r in query(f"PRAGMA table_info({table})")
        }

        for name, decl in cols:
            if name not in have:
                execute(
                    f"ALTER TABLE {table} ADD COLUMN {name} {decl}"
                )

    # Backfill values for rows created by earlier releases.
    execute("UPDATE users SET active=1 WHERE active IS NULL")

    execute(
        "CREATE INDEX IF NOT EXISTS ix_pickups_agent "
        "ON pickups(agent_id, status)"
    )

    execute(
        "CREATE INDEX IF NOT EXISTS ix_chat_user "
        "ON chat_messages(user_id, id)"
    )

    execute(
        "UPDATE ledger SET kind='PICKUP' "
        "WHERE kind IS NULL AND pickup_id IS NOT NULL AND points>0"
    )

    execute(
        "UPDATE ledger SET kind='REDEEM' "
        "WHERE kind IS NULL AND points<0"
    )

    execute(
        "UPDATE ledger SET kind='ADJUST' "
        "WHERE kind IS NULL"
    )

    execute(
        "UPDATE redemptions SET status='ISSUED' "
        "WHERE status IS NULL"
    )

    from core.areas import AREAS

    centres = {
        (round(a, 5), round(b, 5))
        for a, b in AREAS.values()
    }

    for r in query(
        "SELECT id, lat, lon FROM pickups "
        "WHERE geo_source IS NULL AND lat IS NOT NULL AND lon IS NOT NULL"
    ):
        src = (
            "area"
            if (
                round(r["lat"], 5),
                round(r["lon"], 5)
            ) in centres
            else "user"
        )

        execute(
            "UPDATE pickups SET geo_source=? WHERE id=?",
            (src, r["id"])
        )

    try:
        execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_ledger_pickup "
            "ON ledger(pickup_id) WHERE kind='PICKUP'"
        )

        execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_redemption_code "
            "ON redemptions(code)"
        )

    except sqlite3.Error:
        # Legacy duplicates are preserved.
        pass


def _repair_qr_tokens():
    """Repair missing or unverifiable QR tokens for open pickups."""
    from core import qr

    for r in query(
        "SELECT id, qr_token FROM pickups "
        "WHERE status NOT IN ('COMPLETED','CANCELLED')"
    ):
        if not r["qr_token"] or qr.parse(r["qr_token"]) != r["id"]:

            execute(
                "UPDATE pickups SET qr_token=? WHERE id=?",
                (qr.make_token(r["id"]), r["id"])
            )

            execute(
                "INSERT INTO pickup_events "
                "(pickup_id, actor_id, action, note, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    r["id"],
                    None,
                    "QR_REISSUED",
                    "Token repaired during upgrade",
                    now()
                )
            )


def init_db():
    path = db_path()

    if path in _READY:
        return

    c = _conn()
    try:
        c.executescript(SCHEMA)
    finally:
        c.close()

    execute("PRAGMA journal_mode=WAL")

    _migrate()

    from core import auth, rewards

    # Demo accounts are inserted only if their email does not exist.
    # INSERT OR IGNORE prevents duplicate-email IntegrityError.
    seeds = [
        ("Admin", "admin@ecocollect.com", "admin123", "ADMIN"),
        ("Agent Ravi", "agent@ecocollect.com", "agent123", "AGENT"),
        ("Agent Meena", "agent2@ecocollect.com", "agent123", "AGENT"),
    ]

    for name, email, pw, role in seeds:

        existing = one(
            "SELECT id FROM users WHERE email=?",
            (email,)
        )

        if existing:
            continue

        execute(
            """
            INSERT OR IGNORE INTO users
            (name, email, phone, password_hash, role, created_at, active)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            (
                name,
                email,
                "9999999999",
                auth.hash_password(pw),
                role,
                now()
            )
        )

    rewards.seed_defaults()

    _repair_qr_tokens()

    _READY.add(path)
