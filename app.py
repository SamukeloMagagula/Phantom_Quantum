"""
Quantum Breach Labs - v5
========================
Shell server: auth, sessions, role allocation, lab routing, dashboard, QR.

Knows nothing about specific crypto. Each lab module (labs/*.py) registers its
own routes under /api/labs/<lab_id>/ and provides a dashboard view.

Run with:
    python app.py
"""
import io
import os
import random
import secrets
import socket
import sqlite3
import threading
from contextlib import contextmanager

from flask import (
    Flask, request, jsonify, session, send_from_directory,
    Response, abort, redirect
)
from werkzeug.security import generate_password_hash, check_password_hash

# ---- Lab registry: register new labs here ---------------------------
from labs import classical, rsa_lab, qkd_lab
LABS = {
    classical.LAB_ID: classical,
    rsa_lab.LAB_ID:   rsa_lab,
    qkd_lab.LAB_ID:   qkd_lab,
}

# ---- Paths and config ------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC_ROOT = os.path.join(HERE, "static")
DB_PATH = os.path.join(HERE, "quantum_breach.db")
PORT = 8000

ROLES = ["alice", "bob", "eve"]
MAX_NAME_LENGTH = 40
MIN_PASSWORD_LENGTH = 8

# ---- Admin console (constant login) ----------------------------------
# Admin account is required via env var QB_ADMIN_PASSWORD. There is no
# hardcoded fallback — the server refuses to start without it so a clone
# of this repo cannot be run with default credentials.
ADMIN_USERNAME = "PhantomSupport"
ADMIN_PASSWORD = os.environ.get("QB_ADMIN_PASSWORD")
if not ADMIN_PASSWORD:
    raise RuntimeError(
        "QB_ADMIN_PASSWORD environment variable must be set. "
        "Example: export QB_ADMIN_PASSWORD='your-strong-password'"
    )

app = Flask(__name__, static_folder=None)
app.config["SECRET_KEY"] = secrets.token_hex(32)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


@app.errorhandler(401)
def _e401(e): return jsonify({"error": "Login required."}), 401
@app.errorhandler(403)
def _e403(e): return jsonify({"error": "Forbidden."}), 403
@app.errorhandler(404)
def _e404(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Not found."}), 404
    return e, 404


# ---- Database --------------------------------------------------------

_db_lock = threading.Lock()


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT,
                group_id INTEGER,
                is_teacher INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS app_state (
                key TEXT PRIMARY KEY,
                value TEXT
            );
        """)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS group_labs (
                group_id INTEGER PRIMARY KEY,
                lab_id TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS app_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                username TEXT,
                event TEXT NOT NULL,
                detail TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_log_ts ON app_log(ts);
            CREATE TABLE IF NOT EXISTS campaign (
                user_id INTEGER NOT NULL,
                mission_id TEXT NOT NULL,
                best_score INTEGER NOT NULL DEFAULT 0,
                completions INTEGER NOT NULL DEFAULT 0,
                first_done_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, mission_id)
            );
            CREATE TABLE IF NOT EXISTS daily (
                user_id INTEGER NOT NULL,
                day TEXT NOT NULL,
                score INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, day)
            );
        """)
        # xp column on users (idempotent)
        try:
            conn.execute("ALTER TABLE users ADD COLUMN xp INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        # Seed the active lab default if missing (used as fallback for the ungrouped)
        existing = conn.execute("SELECT value FROM app_state WHERE key='active_lab'").fetchone()
        if not existing:
            conn.execute("INSERT INTO app_state (key, value) VALUES ('active_lab', ?)",
                         (classical.LAB_ID,))
        # Seed the constant admin account (is_teacher column reused as admin flag)
        admin = conn.execute("SELECT id FROM users WHERE username=?", (ADMIN_USERNAME,)).fetchone()
        if not admin:
            conn.execute(
                "INSERT INTO users (username, password_hash, is_teacher) VALUES (?, ?, 1)",
                (ADMIN_USERNAME, generate_password_hash(ADMIN_PASSWORD)))
        else:
            # Keep the password in sync with the configured constant
            conn.execute("UPDATE users SET password_hash=?, is_teacher=1 WHERE username=?",
                         (generate_password_hash(ADMIN_PASSWORD), ADMIN_USERNAME))
        # Per-lab tables
        for lab in LABS.values():
            lab.init_db(conn)


# ---- Role + group allocation -----------------------------------------

_role_pool = []
_pool_lock = threading.Lock()


def _next_role_and_group():
    global _role_pool
    with _pool_lock:
        if not _role_pool:
            _role_pool = ROLES.copy()
            random.shuffle(_role_pool)
        role = _role_pool.pop()
        with db() as conn:
            count = conn.execute(
                "SELECT COUNT(*) AS c FROM users WHERE role IS NOT NULL"
            ).fetchone()["c"]
        group_id = (count // 3) + 1
        return role, group_id


# ---- Auth helpers ----------------------------------------------------

def current_user():
    uid = session.get("user_id")
    if uid is None:
        return None
    with db() as conn:
        row = conn.execute(
            "SELECT id, username, role, group_id, is_teacher, xp FROM users WHERE id = ?",
            (uid,)
        ).fetchone()
    return dict(row) if row else None


def require_login():
    u = current_user()
    if not u: abort(401)
    return u


def log_event(username, event, detail=""):
    """Append to the app event log. Never raises."""
    try:
        with _db_lock, db() as conn:
            conn.execute("INSERT INTO app_log (username, event, detail) VALUES (?,?,?)",
                         (username, event, str(detail)[:400]))
    except Exception:
        pass


def require_admin():
    u = current_user()
    if not u or not u["is_teacher"]: abort(403)
    return u


def require_student():
    u = current_user()
    if not u: abort(401)
    if u["is_teacher"]: abort(403)
    return u


def default_lab_id():
    with db() as conn:
        r = conn.execute("SELECT value FROM app_state WHERE key='active_lab'").fetchone()
    return r["value"] if r else classical.LAB_ID


def active_lab_id(user=None):
    """Per-group active lab. Falls back to the app default for the ungrouped."""
    if user and user.get("group_id"):
        with db() as conn:
            r = conn.execute("SELECT lab_id FROM group_labs WHERE group_id=?",
                             (user["group_id"],)).fetchone()
        if r and r["lab_id"] in LABS:
            return r["lab_id"]
    return default_lab_id()


# ---- Auth + session API ----------------------------------------------

@app.route("/api/signup", methods=["POST"])
def signup():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    if not username or len(username) > MAX_NAME_LENGTH:
        return jsonify({"error": f"Username 1-{MAX_NAME_LENGTH} characters."}), 400
    if len(password) < MIN_PASSWORD_LENGTH:
        return jsonify({"error": f"Password must be at least {MIN_PASSWORD_LENGTH} characters."}), 400
    if username.lower() == ADMIN_USERNAME.lower():
        return jsonify({"error": "That username is reserved."}), 403

    pwhash = generate_password_hash(password)
    try:
        with _db_lock, db() as conn:
            cur = conn.execute(
                "INSERT INTO users (username, password_hash, is_teacher) VALUES (?, ?, 0)",
                (username, pwhash)
            )
            user_id = cur.lastrowid
    except sqlite3.IntegrityError:
        return jsonify({"error": "That username is taken."}), 409

    session.clear()
    session["user_id"] = user_id
    log_event(username, "signup", "")
    return jsonify({"username": username, "isAdmin": False})


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    with db() as conn:
        row = conn.execute(
            "SELECT id, password_hash, is_teacher FROM users WHERE username = ?",
            (username,)
        ).fetchone()
    if not row or not check_password_hash(row["password_hash"], password):
        return jsonify({"error": "Wrong username or password."}), 401

    session.clear()
    session["user_id"] = row["id"]
    log_event(username, "login", "admin" if row["is_teacher"] else "")
    return jsonify({"username": username, "isAdmin": bool(row["is_teacher"])})


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"ok": True})


@app.route("/api/me", methods=["GET"])
def me():
    u = current_user()
    if not u:
        return jsonify({"loggedIn": False, "activeLab": default_lab_id()})
    return jsonify({
        "loggedIn": True,
        "username": u["username"],
        "role": u["role"],
        "groupId": u["group_id"],
        "isAdmin": bool(u["is_teacher"]),
        "isTeacher": bool(u["is_teacher"]),
        "xp": u.get("xp", 0),
        "activeLab": active_lab_id(u),
    })


# ---- Lab metadata & routing -----------------------------------------

@app.route("/api/labs", methods=["GET"])
def labs_list():
    return jsonify({
        "active": active_lab_id(current_user()),
        "labs": [
            {"id": lab.LAB_ID, "name": lab.LAB_NAME, "tagline": lab.LAB_TAGLINE}
            for lab in LABS.values()
        ],
    })


@app.route("/api/labs/active", methods=["POST"])
def labs_set_active():
    u = require_login()
    data = request.get_json(silent=True) or {}
    lab_id = data.get("labId")
    if lab_id not in LABS:
        return jsonify({"error": "Unknown lab."}), 400
    if u["is_teacher"]:
        # Admin sets the app-wide default (fallback for the ungrouped).
        with _db_lock, db() as conn:
            conn.execute("UPDATE app_state SET value=? WHERE key='active_lab'", (lab_id,))
    else:
        if not u["group_id"]:
            return jsonify({"error": "Get a role first - lab choice is per group."}), 400
        with _db_lock, db() as conn:
            conn.execute("""INSERT INTO group_labs (group_id, lab_id) VALUES (?,?)
                            ON CONFLICT(group_id) DO UPDATE SET lab_id=excluded.lab_id""",
                         (u["group_id"], lab_id))
        log_event(u["username"], "lab_switch", "group %s -> %s" % (u["group_id"], lab_id))
    return jsonify({"active": lab_id})


# ---- Game: join (assign role) ----------------------------------------

@app.route("/api/join", methods=["POST"])
def join():
    u = require_student()
    if u["role"]:
        return jsonify({"role": u["role"], "groupId": u["group_id"]})
    role, group_id = _next_role_and_group()
    with _db_lock, db() as conn:
        conn.execute("UPDATE users SET role=?, group_id=? WHERE id=?",
                     (role, group_id, u["id"]))
    log_event(u["username"], "role_join", f"{role} / group {group_id}")
    return jsonify({"role": role, "groupId": group_id})


# ---- Admin console (LOGS + STATS, PhantomSupport only) ---------------

@app.route("/api/dashboard", methods=["GET"])
def dashboard():
    """Live lab data peek for the admin (per selected lab)."""
    u = require_admin()
    lab_id = request.args.get("lab") or default_lab_id()
    if lab_id not in LABS:
        lab_id = default_lab_id()
    with db() as conn:
        users = conn.execute("""
            SELECT id, username, role, group_id, is_teacher, xp, created_at FROM users
            ORDER BY is_teacher DESC, group_id, role
        """).fetchall()
        lab_data = LABS[lab_id].dashboard_view(conn)
    return jsonify({
        "users": [dict(r) for r in users],
        "activeLab": lab_id,
        "lab": lab_data,
    })


@app.route("/api/admin/logs", methods=["GET"])
def admin_logs():
    require_admin()
    limit = min(int(request.args.get("limit", 200) or 200), 1000)
    event = request.args.get("event") or None
    q = "SELECT ts, username, event, detail FROM app_log"
    args = []
    if event:
        q += " WHERE event = ?"
        args.append(event)
    q += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        rows = conn.execute(q, args).fetchall()
        events = [r["event"] for r in conn.execute(
            "SELECT DISTINCT event FROM app_log ORDER BY event").fetchall()]
    return jsonify({"logs": [dict(r) for r in rows], "events": events})


@app.route("/api/admin/stats", methods=["GET"])
def admin_stats():
    require_admin()
    with db() as conn:
        def one(q, *a):
            return conn.execute(q, a).fetchone()[0]
        stats = {
            "users": one("SELECT COUNT(*) FROM users WHERE is_teacher=0"),
            "groups": one("SELECT COUNT(DISTINCT group_id) FROM users WHERE group_id IS NOT NULL"),
            "classicalMessages": one("SELECT COUNT(*) FROM lab_classical_messages"),
            "rsaMessages": one("SELECT COUNT(*) FROM lab_rsa_messages"),
            "qkdSessions": one("SELECT COUNT(*) FROM lab_qkd_sessions"),
            "missionCompletions": one("SELECT COALESCE(SUM(completions),0) FROM campaign"),
            "missionsCleared": one("SELECT COUNT(*) FROM campaign"),
            "dailiesPlayed": one("SELECT COUNT(*) FROM daily"),
            "totalXp": one("SELECT COALESCE(SUM(xp),0) FROM users WHERE is_teacher=0"),
            "logEntries": one("SELECT COUNT(*) FROM app_log"),
        }
        top = conn.execute("""
            SELECT username, xp FROM users WHERE is_teacher=0
            ORDER BY xp DESC, username LIMIT 10""").fetchall()
    return jsonify({"stats": stats, "topXp": [dict(r) for r in top]})


@app.route("/api/admin/reset", methods=["POST"])
def admin_reset():
    """Wipe lab state + role assignments. Keeps users, XP, and campaign progress."""
    u = require_admin()
    global _role_pool
    with _db_lock, db() as conn:
        conn.execute("UPDATE users SET role=NULL, group_id=NULL WHERE is_teacher=0")
        conn.execute("DELETE FROM group_labs")
        for lab in LABS.values():
            lab.reset(conn)
    with _pool_lock:
        _role_pool = []
    log_event(u["username"], "reset", "lab data + roles wiped")
    return jsonify({"ok": True})


# ---- Solo campaign ----------------------------------------------------
# Mission registry: id -> xp on first clear. Repeat clears earn 5 XP
# (keeps replays worthwhile without inflating ranks).

MISSIONS = {
    "sym-first-crack":   20,
    "sym-speed-breaker": 30,
    "sym-emoji-smoke":   25,
    "asym-keymaker":     30,
    "asym-factor":       35,
    "asym-scale-wall":   20,
    "qkd-clean":         25,
    "qkd-spy-hunt":      40,
    "qkd-one-time-pad":  30,
}
REPLAY_XP = 5
DAILY_XP = 25


@app.route("/api/campaign/progress", methods=["GET"])
def campaign_progress():
    u = require_login()
    import datetime
    today = datetime.date.today().isoformat()
    with db() as conn:
        rows = conn.execute(
            "SELECT mission_id, best_score, completions FROM campaign WHERE user_id=?",
            (u["id"],)).fetchall()
        d = conn.execute("SELECT 1 FROM daily WHERE user_id=? AND day=?",
                         (u["id"], today)).fetchone()
        dcount = conn.execute("SELECT COUNT(*) AS c FROM daily WHERE user_id=?",
                              (u["id"],)).fetchone()["c"]
        xp = conn.execute("SELECT xp FROM users WHERE id=?", (u["id"],)).fetchone()["xp"]
    return jsonify({
        "xp": xp,
        "missions": {r["mission_id"]: {"best": r["best_score"], "completions": r["completions"]}
                     for r in rows},
        "dailyDoneToday": bool(d),
        "dailiesTotal": dcount,
        "missionXp": MISSIONS,
    })


@app.route("/api/campaign/complete", methods=["POST"])
def campaign_complete():
    u = require_login()
    data = request.get_json(silent=True) or {}
    mid = data.get("missionId")
    try:
        score = max(0, min(int(data.get("score", 0)), 1000))
    except (TypeError, ValueError):
        score = 0
    if mid not in MISSIONS:
        return jsonify({"error": "Unknown mission."}), 400
    with _db_lock, db() as conn:
        row = conn.execute("SELECT completions, best_score FROM campaign WHERE user_id=? AND mission_id=?",
                           (u["id"], mid)).fetchone()
        if row:
            gained = REPLAY_XP
            conn.execute("""UPDATE campaign SET completions=completions+1,
                            best_score=MAX(best_score, ?) WHERE user_id=? AND mission_id=?""",
                         (score, u["id"], mid))
        else:
            gained = MISSIONS[mid]
            conn.execute("""INSERT INTO campaign (user_id, mission_id, best_score, completions)
                            VALUES (?,?,?,1)""", (u["id"], mid, score))
        conn.execute("UPDATE users SET xp = xp + ? WHERE id=?", (gained, u["id"]))
        xp = conn.execute("SELECT xp FROM users WHERE id=?", (u["id"],)).fetchone()["xp"]
    log_event(u["username"], "mission_complete", "%s score=%s +%sxp" % (mid, score, gained))
    return jsonify({"ok": True, "xpGained": gained, "xp": xp,
                    "firstClear": gained != REPLAY_XP})


@app.route("/api/campaign/daily", methods=["POST"])
def campaign_daily():
    u = require_login()
    import datetime
    today = datetime.date.today().isoformat()
    data = request.get_json(silent=True) or {}
    try:
        score = max(0, min(int(data.get("score", 0)), 1000))
    except (TypeError, ValueError):
        score = 0
    with _db_lock, db() as conn:
        exists = conn.execute("SELECT 1 FROM daily WHERE user_id=? AND day=?",
                              (u["id"], today)).fetchone()
        if exists:
            return jsonify({"ok": True, "xpGained": 0, "alreadyDone": True})
        conn.execute("INSERT INTO daily (user_id, day, score) VALUES (?,?,?)",
                     (u["id"], today, score))
        conn.execute("UPDATE users SET xp = xp + ? WHERE id=?", (DAILY_XP, u["id"]))
        xp = conn.execute("SELECT xp FROM users WHERE id=?", (u["id"],)).fetchone()["xp"]
    log_event(u["username"], "daily_complete", "score=%s +%sxp" % (score, DAILY_XP))
    return jsonify({"ok": True, "xpGained": DAILY_XP, "xp": xp, "alreadyDone": False})


@app.route("/api/campaign/leaderboard", methods=["GET"])
def campaign_leaderboard():
    require_login()
    with db() as conn:
        rows = conn.execute("""SELECT username, xp FROM users
                               WHERE is_teacher=0 AND xp > 0
                               ORDER BY xp DESC, username LIMIT 10""").fetchall()
    return jsonify({"top": [dict(r) for r in rows]})


# ---- Register lab routes --------------------------------------------

for _lab in LABS.values():
    _lab.register_routes(app)


# ---- Host info + QR --------------------------------------------------

def get_local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = "127.0.0.1"
    finally:
        s.close()
    return ip


@app.route("/api/hostinfo", methods=["GET"])
def hostinfo():
    ip = get_local_ip()
    return jsonify({"ip": ip, "port": PORT, "url": f"http://{ip}:{PORT}"})


@app.route("/api/qr", methods=["GET"])
def qr():
    try:
        import qrcode
    except ImportError:
        return jsonify({"error": "qrcode not installed"}), 501
    url = f"http://{get_local_ip()}:{PORT}"
    img = qrcode.make(url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(buf.getvalue(), mimetype="image/png")


# ---- Static file serving --------------------------------------------
# The new frontend is a single-page app: every URL serves index.html and JS
# handles routing client-side. Anything under /static/ is fetched as-is.

@app.route("/")
def root():
    return send_from_directory(STATIC_ROOT, "index.html")


@app.route("/static/<path:filename>")
def static_files(filename):
    # Block path traversal by relying on send_from_directory's safety.
    return send_from_directory(STATIC_ROOT, filename)


# SPA fallback - any non-API GET that wasn't matched returns index.html, so
# refreshing /lab1/alice works without server-side knowledge of the route.
@app.route("/<path:_unused>")
def spa_catch_all(_unused):
    if request.path.startswith("/api/"):
        abort(404)
    return send_from_directory(STATIC_ROOT, "index.html")


# ---- Startup ---------------------------------------------------------

def print_banner():
    ip = get_local_ip()
    bar = "=" * 60
    print()
    print(bar)
    print("  QUANTUM BREACH LABS v5 - running")
    print(bar)
    print()
    print(f"  Host (this laptop):    http://localhost:{PORT}")
    print(f"  Players (same Wi-Fi):  http://{ip}:{PORT}")
    print()
    print("  ADMIN CONSOLE LOGIN:   PhantomSupport  (logs + stats only)")
    print()
    print(f"  Labs available:")
    for lab in LABS.values():
        active_marker = " (active)" if lab.LAB_ID == active_lab_id() else ""
        print(f"     - {lab.LAB_NAME}{active_marker}")
    print()
    print(f"  Database:              {DB_PATH}")
    print()
    print("  Press Ctrl+C to stop.")
    print(bar)
    print()


if __name__ == "__main__":
    init_db()
    print_banner()
    try:
        from waitress import serve
        serve(app, host="0.0.0.0", port=PORT, threads=8)
    except ImportError:
        print("  (waitress not found - using Flask dev server)\n")
        app.run(host="0.0.0.0", port=PORT, debug=False)
