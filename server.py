#!/usr/bin/env python3
"""PeopleHub local API with server-side authentication and role checks."""

import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import sys
import time
from datetime import date, datetime
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("PEOPLEHUB_DB_PATH", str(ROOT / "peoplehub.sqlite3")))
HOST = "127.0.0.1"
PORT = int(os.environ.get("PEOPLEHUB_PORT", "8765"))
COOKIE_NAME = "peoplehub_session"
COOKIE_SECURE = os.environ.get("PEOPLEHUB_COOKIE_SECURE", "").lower() in ("1", "true", "yes")
MAX_BODY = 8 * 1024 * 1024
PASSWORD_ITERATIONS = 600_000
LEGACY_PASSWORD_ITERATIONS = 310_000
MIN_PASSWORD_LENGTH = 12
SESSION_SECONDS = int(os.environ.get("PEOPLEHUB_SESSION_IDLE_SECONDS", "43200"))
if SESSION_SECONDS < 60:
    raise RuntimeError("PEOPLEHUB_SESSION_IDLE_SECONDS must be at least 60.")
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 5
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ROLES = ("Admin", "HR", "Employee")
ROLE_PERMISSIONS = {
    "Admin": frozenset(("state:read_all", "state:write_all", "users:manage")),
    "HR": frozenset(("state:read_all", "state:write_hr")),
    "Employee": frozenset(("state:read_self", "leave:create_self")),
}
COOKIE_SAMESITE = "Lax"
_DUMMY_SALT = hashlib.sha256(b"PeopleHub password timing salt v1").digest()[:16]


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = int(status)
        self.message = message


def connect_db():
    db = sqlite3.connect(str(DB_PATH), timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def table_exists(db, name):
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def initialize_db():
    """Apply repeatable, non-destructive schema upgrades and preserve legacy data."""
    db = connect_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 80),
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                role TEXT NOT NULL CHECK(role IN ('Admin','HR','Employee')),
                employee_id INTEGER,
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
                password_salt BLOB NOT NULL,
                password_hash BLOB NOT NULL,
                password_iterations INTEGER NOT NULL DEFAULT 600000,
                recovery_salt BLOB NOT NULL,
                recovery_hash BLOB NOT NULL,
                recovery_iterations INTEGER NOT NULL DEFAULT 600000,
                created_at INTEGER NOT NULL
            )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS app_state (
                id INTEGER PRIMARY KEY CHECK(id=1),
                payload TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            )"""
        )

        if table_exists(db, "admin_account"):
            legacy = db.execute("SELECT * FROM admin_account WHERE id=1").fetchone()
            user_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if legacy and user_count == 0:
                db.execute(
                    """INSERT INTO users(
                        id,name,email,role,employee_id,active,password_salt,password_hash,
                        password_iterations,recovery_salt,recovery_hash,recovery_iterations,created_at
                    ) VALUES (1,?,?,'Admin',NULL,1,?,?,?,?,?,?,?)""",
                    (
                        legacy["name"], legacy["email"], legacy["password_salt"],
                        legacy["password_hash"], LEGACY_PASSWORD_ITERATIONS,
                        legacy["recovery_salt"], legacy["recovery_hash"],
                        LEGACY_PASSWORD_ITERATIONS, int(time.time()),
                    ),
                )

        if not table_exists(db, "sessions"):
            db.execute(
                """CREATE TABLE sessions (
                    token_hash BLOB PRIMARY KEY,
                    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL,
                    created_at INTEGER NOT NULL
                )"""
            )
        else:
            columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
            if "user_id" not in columns or "created_at" not in columns:
                db.execute("ALTER TABLE sessions RENAME TO sessions_before_security")
                db.execute(
                    """CREATE TABLE sessions (
                        token_hash BLOB PRIMARY KEY,
                        user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                        expires_at INTEGER NOT NULL,
                        created_at INTEGER NOT NULL
                    )"""
                )
                old_columns = {row[1] for row in db.execute("PRAGMA table_info(sessions_before_security)")}
                old_created = "created_at" if "created_at" in old_columns else "0"
                db.execute(
                    """INSERT INTO sessions(token_hash,user_id,expires_at,created_at)
                       SELECT token_hash,
                              CASE WHEN EXISTS(SELECT 1 FROM users WHERE id=1) THEN 1 ELSE NULL END,
                              expires_at,""" + old_created + " FROM sessions_before_security"
                )
                db.execute("DROP TABLE sessions_before_security")

        db.execute(
            """CREATE TABLE IF NOT EXISTS login_attempts (
                attempt_key BLOB PRIMARY KEY,
                window_started INTEGER NOT NULL,
                failures INTEGER NOT NULL,
                blocked_until INTEGER NOT NULL DEFAULT 0
            )"""
        )
        db.execute("CREATE INDEX IF NOT EXISTS sessions_expiry_idx ON sessions(expires_at)")
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS one_employee_login_idx "
            "ON users(employee_id) WHERE role='Employee' AND employee_id IS NOT NULL"
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def derive_secret(secret, salt, iterations=PASSWORD_ITERATIONS):
    return hashlib.pbkdf2_hmac(
        "sha256", secret.encode("utf-8"), bytes(salt), int(iterations), dklen=32
    )


def new_recovery_code():
    return secrets.token_hex(10).upper()


def valid_email(value):
    return isinstance(value, str) and len(value) <= 254 and bool(EMAIL_RE.fullmatch(value.strip()))


def require_text(value, label, limit, allow_empty=False):
    if not isinstance(value, str):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Invalid request data.")
    value = value.strip()
    if (not value and not allow_empty) or len(value) > limit or "\x00" in value:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Invalid request data.")
    return value


def require_password(value):
    if not isinstance(value, str) or not MIN_PASSWORD_LENGTH <= len(value) <= 256:
        raise ApiError(
            HTTPStatus.BAD_REQUEST,
            "Password must contain 12 to 256 characters.",
        )
    return value


def require_positive_id(value):
    if type(value) is not int or value < 1:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Invalid request data.")
    return value


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def reject_json_constant(_value):
    raise ValueError("invalid JSON constant")


def validate_json_tree(value, depth=0):
    if depth > 20:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Request data is too deeply nested.")
    if isinstance(value, dict):
        if len(value) > 500 or any(not isinstance(k, str) or len(k) > 100 for k in value):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Invalid request data.")
        for item in value.values():
            validate_json_tree(item, depth + 1)
    elif isinstance(value, list):
        if len(value) > 10000:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Too many items in request data.")
        for item in value:
            validate_json_tree(item, depth + 1)
    elif isinstance(value, str):
        # Profile photos are stored as data URLs in the existing state blob.
        # Their exact MIME and encoded form is checked on the photo fields below.
        if len(value) > 1_500_000 or "\x00" in value:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Invalid request data.")
    elif value is None or type(value) in (bool, int):
        return
    elif type(value) is float and math.isfinite(value):
        return
    else:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Invalid request data.")


def validate_state(payload):
    if not isinstance(payload, dict):
        raise ApiError(HTTPStatus.BAD_REQUEST, "State payload must be a JSON object.")
    validate_json_tree(payload)
    required = {"profile": dict, "employees": list, "attendance": list, "leaves": list}
    if not all(isinstance(payload.get(key), expected) for key, expected in required.items()):
        raise ApiError(HTTPStatus.BAD_REQUEST, "State payload is incomplete or invalid.")
    if len(payload["employees"]) > 5000 or len(payload["attendance"]) > 50000 or len(payload["leaves"]) > 20000:
        raise ApiError(HTTPStatus.BAD_REQUEST, "State payload contains too many records.")

    profile = payload["profile"]
    for key, limit in (("name", 80), ("role", 80), ("email", 254), ("department", 120), ("phone", 40)):
        if key in profile and (not isinstance(profile[key], str) or len(profile[key]) > limit):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Profile data is invalid.")
    if "photo" in profile and profile["photo"] and not valid_profile_photo(profile["photo"]):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Profile photo data is invalid.")

    employee_ids = set()
    for item in payload["employees"]:
        if not isinstance(item, dict):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Employee data is invalid.")
        employee_id = require_positive_id(item.get("id"))
        if employee_id in employee_ids:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Employee IDs must be unique.")
        employee_ids.add(employee_id)
        for key, limit in (("name", 80), ("email", 254), ("title", 80), ("department", 120), ("type", 40), ("joined", 10)):
            if not isinstance(item.get(key), str) or len(item[key]) > limit:
                raise ApiError(HTTPStatus.BAD_REQUEST, "Employee data is invalid.")
        if not valid_email(item["email"]) or not DATE_RE.fullmatch(item["joined"]):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Employee data is invalid.")
        try:
            date.fromisoformat(item["joined"])
        except ValueError:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Employee data is invalid.")
        if type(item.get("active")) is not bool:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Employee data is invalid.")
        if item.get("photo") and not valid_profile_photo(item["photo"]):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Employee photo data is invalid.")

    for collection in ("attendance", "leaves"):
        seen = set()
        for item in payload[collection]:
            if not isinstance(item, dict):
                raise ApiError(HTTPStatus.BAD_REQUEST, "State record is invalid.")
            record_id = require_positive_id(item.get("id"))
            if record_id in seen:
                raise ApiError(HTTPStatus.BAD_REQUEST, "Record IDs must be unique.")
            seen.add(record_id)
            require_positive_id(item.get("employee"))
            if item["employee"] not in employee_ids:
                raise ApiError(HTTPStatus.BAD_REQUEST, "State record refers to an unknown employee.")
    for row in payload["attendance"]:
        if not isinstance(row.get("date"), str) or not DATE_RE.fullmatch(row["date"]):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Attendance data is invalid.")
        try:
            date.fromisoformat(row["date"])
        except ValueError:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Attendance data is invalid.")
        if row.get("status") not in ("Present", "Remote", "Absent"):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Attendance data is invalid.")
    for row in payload["leaves"]:
        if not isinstance(row.get("status"), str) or row["status"] not in ("Pending", "Approved", "Rejected"):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Leave data is invalid.")
        if type(row.get("days")) is not int or not 1 <= row["days"] <= 366:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Leave data is invalid.")
        for key in ("start", "end", "created"):
            if key in row and (not isinstance(row[key], str) or not DATE_RE.fullmatch(row[key])):
                raise ApiError(HTTPStatus.BAD_REQUEST, "Leave data is invalid.")
            if key in row:
                try:
                    date.fromisoformat(row[key])
                except ValueError:
                    raise ApiError(HTTPStatus.BAD_REQUEST, "Leave data is invalid.")
        if not isinstance(row.get("reason", ""), str) or len(row.get("reason", "")) > 500:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Leave data is invalid.")

    if "activity" in payload:
        if not isinstance(payload["activity"], list) or len(payload["activity"]) > 200:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Activity data is invalid.")
        for row in payload["activity"]:
            if not isinstance(row, dict) or not isinstance(row.get("text", ""), str) or len(row.get("text", "")) > 500:
                raise ApiError(HTTPStatus.BAD_REQUEST, "Activity data is invalid.")
            if row.get("employeeId") is not None and type(row["employeeId"]) is not int:
                raise ApiError(HTTPStatus.BAD_REQUEST, "Activity data is invalid.")
    if "leaveHistory" in payload:
        if not isinstance(payload["leaveHistory"], list) or len(payload["leaveHistory"]) > 20000:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Leave history is invalid.")
        for row in payload["leaveHistory"]:
            if not isinstance(row, dict):
                raise ApiError(HTTPStatus.BAD_REQUEST, "Leave history is invalid.")
            for key in ("action", "reviewer", "note", "date"):
                if key in row and (not isinstance(row[key], str) or len(row[key]) > 500):
                    raise ApiError(HTTPStatus.BAD_REQUEST, "Leave history is invalid.")
    if "allowances" in payload:
        allowances = payload["allowances"]
        if not isinstance(allowances, dict) or len(allowances) > 50:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Leave policy data is invalid.")
        for key, value in allowances.items():
            if not isinstance(key, str) or len(key) > 80 or type(value) is not int or not 0 <= value <= 366:
                raise ApiError(HTTPStatus.BAD_REQUEST, "Leave policy data is invalid.")
    if "notificationsEnabled" in payload and type(payload["notificationsEnabled"]) is not bool:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Workspace preferences are invalid.")
    if "weekStart" in payload and payload["weekStart"] not in ("Monday", "Sunday"):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Workspace preferences are invalid.")
    if "nextEmployeeId" in payload:
        next_id = require_positive_id(payload["nextEmployeeId"])
        if employee_ids and next_id <= max(employee_ids):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Employee ID counter is invalid.")


def valid_profile_photo(value):
    return isinstance(value, str) and len(value) <= 1_500_000 and bool(
        re.fullmatch(r"data:image/(?:png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+", value)
    )


def public_user(row):
    return {
        "id": row["id"], "name": row["name"], "email": row["email"],
        "role": row["role"], "employeeId": row["employee_id"],
        "active": bool(row["active"]),
    }


def add_days_and_leave_balance(state, employee_id, leave_type, start, end):
    try:
        start_date = date.fromisoformat(start)
        end_date = date.fromisoformat(end)
    except (TypeError, ValueError):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Enter a valid leave date range.")
    if start_date < date.today() or end_date < start_date:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Enter a valid leave date range.")
    if (end_date - start_date).days > 365:
        raise ApiError(HTTPStatus.BAD_REQUEST, "A leave request cannot span more than one year.")
    days = 0
    current = start_date
    while current <= end_date:
        if current.weekday() < 5:
            days += 1
        current = date.fromordinal(current.toordinal() + 1)
    if not days:
        raise ApiError(HTTPStatus.BAD_REQUEST, "The selected range contains no weekdays.")
    if days > 366:
        raise ApiError(HTTPStatus.BAD_REQUEST, "A leave request cannot exceed 366 weekdays.")
    if any(
        row["employee"] == employee_id and row.get("status") in ("Pending", "Approved")
        and not (end < row.get("start", "") or start > row.get("end", ""))
        for row in state.get("leaves", [])
    ):
        raise ApiError(HTTPStatus.CONFLICT, "This request overlaps an existing leave request.")
    if leave_type != "Unpaid leave":
        allowance = state.get("allowances", {}).get(leave_type)
        if type(allowance) is int:
            used = sum(
                row.get("days", 0) for row in state.get("leaves", [])
                if row.get("employee") == employee_id and row.get("type") == leave_type
                and row.get("status") == "Approved"
                and row.get("start", "")[:4] == str(start_date.year)
            )
            if days > max(0, allowance - used):
                raise ApiError(HTTPStatus.BAD_REQUEST, "The requested leave exceeds the available balance.")
    return days


class PeopleHubHandler(BaseHTTPRequestHandler):
    server_version = "PeopleHub"
    sys_version = ""

    def version_string(self):
        return "PeopleHub"

    def log_message(self, fmt, *args):
        # Log only the method, clean path and status; never query strings or payloads.
        method = self.command if self.command.isalpha() else "REQUEST"
        path = urlsplit(self.path).path[:200]
        status = args[1] if len(args) > 1 else ""
        sys.stderr.write("PeopleHub %s %s %s\n" % (method, path, status))

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self' data:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'",
        )
        renewal_cookie = getattr(self, "_renew_cookie", None)
        if renewal_cookie:
            self.send_header("Set-Cookie", renewal_cookie)
        super().end_headers()

    def send_json(self, status, payload, extra_headers=None):
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        if extra_headers:
            for key, value in extra_headers:
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(encoded)

    def send_error(self, code, message=None, explain=None):
        code = int(code)
        if code == HTTPStatus.NOT_IMPLEMENTED:
            code = HTTPStatus.METHOD_NOT_ALLOWED
        messages = {
            400: "Invalid request.",
            404: "Not found.",
            405: "Method not allowed.",
            413: "Request body is too large.",
            415: "Content-Type must be application/json.",
            500: "Internal server error.",
        }
        headers = [("Allow", "GET, POST, PUT, DELETE, OPTIONS")] if code == HTTPStatus.METHOD_NOT_ALLOWED else None
        self.send_json(code, {"error": messages.get(code, "Request failed.")}, headers)

    def handle_api_error(self, exc):
        self.send_json(exc.status, {"error": exc.message})

    def handle_unexpected_error(self):
        # Avoid stack traces, SQL details, payloads, or personal data in responses/logs.
        self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Internal server error."})

    def read_json(self):
        if self.headers.get_content_type() != "application/json":
            raise ApiError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Content-Type must be application/json.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Invalid request length.")
        if length <= 0:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Request body is empty.")
        if length > MAX_BODY:
            raise ApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Request body is too large.")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Request body is incomplete.")
        try:
            payload = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=reject_duplicate_keys,
                parse_constant=reject_json_constant,
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be valid JSON.")
        if not isinstance(payload, dict):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be a JSON object.")
        validate_json_tree(payload)
        return payload

    def require_same_origin(self):
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if origin:
            parsed = urlsplit(origin)
            if parsed.scheme not in ("http", "https") or parsed.netloc.lower() != host.lower() or parsed.path or parsed.query or parsed.fragment:
                raise ApiError(HTTPStatus.FORBIDDEN, "Cross-origin requests are not allowed.")
        elif self.headers.get("X-Requested-With") != "PeopleHub":
            raise ApiError(HTTPStatus.FORBIDDEN, "Request verification failed.")
        if origin and self.headers.get("X-Requested-With") != "PeopleHub":
            raise ApiError(HTTPStatus.FORBIDDEN, "Request verification failed.")

    def session_token(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
            return cookie[COOKIE_NAME].value if COOKIE_NAME in cookie else None
        except Exception:
            return None

    def current_user(self):
        token = self.session_token()
        if not token or len(token) > 256:
            return None
        token_hash = hashlib.sha256(token.encode("utf-8")).digest()
        now = int(time.time())
        with connect_db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id
                   WHERE s.token_hash=? AND s.expires_at>? AND u.active=1""",
                (token_hash, now),
            ).fetchone()
            if row:
                db.execute("UPDATE sessions SET expires_at=? WHERE token_hash=?", (now + SESSION_SECONDS, token_hash))
                flags = ["HttpOnly", "SameSite=" + COOKIE_SAMESITE, "Path=/", "Max-Age=" + str(SESSION_SECONDS)]
                if COOKIE_SECURE:
                    flags.append("Secure")
                self._renew_cookie = "{}={}; {}".format(COOKIE_NAME, token, "; ".join(flags))
            db.execute("DELETE FROM sessions WHERE expires_at<=?", (now,))
        return row

    def require_session(self):
        user = self.current_user()
        if not user:
            raise ApiError(HTTPStatus.UNAUTHORIZED, "Authentication is required.")
        return user

    def require_permission(self, user, permission):
        if permission not in ROLE_PERMISSIONS.get(user["role"], ()):
            raise ApiError(HTTPStatus.FORBIDDEN, "You are not allowed to perform this action.")

    def issue_session(self, user_id):
        self._renew_cookie = None
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("ascii")).digest()
        now = int(time.time())
        expiry = now + SESSION_SECONDS
        old_token = self.session_token()
        with connect_db() as db:
            if old_token:
                old_hash = hashlib.sha256(old_token.encode("utf-8")).digest()
                db.execute("DELETE FROM sessions WHERE token_hash=?", (old_hash,))
            db.execute("DELETE FROM sessions WHERE expires_at<=?", (now,))
            db.execute(
                "INSERT INTO sessions(token_hash,user_id,expires_at,created_at) VALUES (?,?,?,?)",
                (token_hash, user_id, expiry, now),
            )
        flags = ["HttpOnly", "SameSite=" + COOKIE_SAMESITE, "Path=/", "Max-Age=" + str(SESSION_SECONDS)]
        if COOKIE_SECURE:
            flags.append("Secure")
        return "{}={}; {}".format(COOKIE_NAME, token, "; ".join(flags))

    def clear_session(self):
        self._renew_cookie = None
        token = self.session_token()
        if token:
            with connect_db() as db:
                db.execute(
                    "DELETE FROM sessions WHERE token_hash=?",
                    (hashlib.sha256(token.encode("utf-8")).digest(),),
                )
        flags = ["HttpOnly", "SameSite=" + COOKIE_SAMESITE, "Path=/", "Max-Age=0"]
        if COOKIE_SECURE:
            flags.append("Secure")
        return "{}=; {}".format(COOKIE_NAME, "; ".join(flags))

    def account_count(self):
        with connect_db() as db:
            return db.execute("SELECT COUNT(*) FROM users WHERE active=1").fetchone()[0]

    def app_state(self):
        with connect_db() as db:
            row = db.execute("SELECT payload FROM app_state WHERE id=1").fetchone()
        if not row:
            return None
        try:
            state = json.loads(row["payload"])
        except (TypeError, json.JSONDecodeError):
            raise ApiError(HTTPStatus.INTERNAL_SERVER_ERROR, "Saved PeopleHub data could not be read.")
        if not isinstance(state, dict):
            raise ApiError(HTTPStatus.INTERNAL_SERVER_ERROR, "Saved PeopleHub data could not be read.")
        try:
            validate_state(state)
        except ApiError:
            raise ApiError(HTTPStatus.INTERNAL_SERVER_ERROR, "Saved PeopleHub data did not pass validation.")
        return state

    def save_app_state(self, state):
        encoded = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
        with connect_db() as db:
            db.execute(
                """INSERT INTO app_state(id,payload,updated_at) VALUES (1,?,?)
                   ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at""",
                (encoded, int(time.time())),
            )
            active_employee_ids = {
                employee["id"] for employee in state.get("employees", [])
                if employee.get("active") is True
            }
            employee_accounts = db.execute(
                "SELECT id,employee_id FROM users WHERE role='Employee' AND active=1"
            ).fetchall()
            for account in employee_accounts:
                if account["employee_id"] not in active_employee_ids:
                    db.execute("UPDATE users SET active=0 WHERE id=?", (account["id"],))
                    db.execute("DELETE FROM sessions WHERE user_id=?", (account["id"],))

    def employee_state(self, state, user):
        employee_id = user["employee_id"]
        employee = next((e for e in state.get("employees", []) if e.get("id") == employee_id), None)
        if not employee:
            raise ApiError(HTTPStatus.FORBIDDEN, "This employee account is not linked to an active employee record.")
        profile = {
            "name": employee.get("name", user["name"]),
            "role": employee.get("title", "Employee"),
            "email": employee.get("email", user["email"]),
            "department": employee.get("department", ""),
            "phone": employee.get("phone", ""),
            "photo": employee.get("photo", ""),
        }
        allowed = ("profile", "employees", "attendance", "leaves", "leaveHistory", "activity",
                   "allowances", "notificationsEnabled", "weekStart", "nextEmployeeId")
        projected = {key: state[key] for key in allowed if key in state}
        projected["profile"] = profile
        projected["employees"] = [employee]
        projected["attendance"] = [r for r in state.get("attendance", []) if r.get("employee") == employee_id]
        projected["leaves"] = [r for r in state.get("leaves", []) if r.get("employee") == employee_id]
        projected["leaveHistory"] = [r for r in state.get("leaveHistory", []) if r.get("employee") == employee_id or r.get("leaveId") in {x.get("id") for x in projected["leaves"]}]
        projected["activity"] = [r for r in state.get("activity", []) if r.get("employeeId") == employee_id]
        projected["nextEmployeeId"] = employee_id + 1
        return projected

    def employee_exists(self, employee_id, active_only=True):
        state = self.app_state()
        return bool(state and any(
            e.get("id") == employee_id and (not active_only or e.get("active") is True)
            for e in state.get("employees", [])
        ))

    def normalized_user_fields(self, payload, creating=False):
        name = require_text(payload.get("name"), "name", 80)
        email = require_text(payload.get("email"), "email", 254).lower()
        if not valid_email(email):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Enter a valid account email.")
        role = payload.get("role")
        if role not in ROLES:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Select a valid account role.")
        if creating:
            password = require_password(payload.get("password"))
            active = True
        else:
            password = payload.get("password")
            if password is not None:
                password = require_password(password)
            active = payload.get("active")
            if type(active) is not bool:
                raise ApiError(HTTPStatus.BAD_REQUEST, "Account active status is invalid.")
        employee_id = payload.get("employeeId")
        if role == "Employee":
            employee_id = require_positive_id(employee_id)
            if not self.employee_exists(employee_id, active_only=active):
                raise ApiError(HTTPStatus.BAD_REQUEST, "Select an active employee record.")
        elif employee_id is not None:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Only Employee accounts can be linked to an employee record.")
        return name, email, role, employee_id, password, active

    def rate_limit_key(self, purpose, email):
        address = self.client_address[0] if self.client_address else "local"
        raw = (purpose + "\0" + email.lower() + "\0" + address).encode("utf-8", "replace")
        return hashlib.sha256(raw).digest()

    def login_blocked(self, key):
        now = int(time.time())
        with connect_db() as db:
            row = db.execute(
                "SELECT * FROM login_attempts WHERE attempt_key=?", (key,)
            ).fetchone()
            if not row:
                return False
            if row["blocked_until"] > now:
                return True
            if now - row["window_started"] >= LOGIN_WINDOW_SECONDS:
                db.execute("DELETE FROM login_attempts WHERE attempt_key=?", (key,))
                return False
            return False

    def record_login_failure(self, key):
        now = int(time.time())
        with connect_db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM login_attempts WHERE attempt_key=?", (key,)).fetchone()
            if not row or now - row["window_started"] >= LOGIN_WINDOW_SECONDS:
                db.execute(
                    """INSERT INTO login_attempts(attempt_key,window_started,failures,blocked_until)
                       VALUES (?,?,1,0) ON CONFLICT(attempt_key) DO UPDATE SET
                       window_started=excluded.window_started,failures=1,blocked_until=0""",
                    (key, now),
                )
                return
            failures = row["failures"] + 1
            blocked_until = now + LOGIN_WINDOW_SECONDS if failures >= LOGIN_MAX_FAILURES else 0
            db.execute(
                "UPDATE login_attempts SET failures=?,blocked_until=? WHERE attempt_key=?",
                (failures, blocked_until, key),
            )

    def do_GET(self):
        path = urlsplit(self.path).path
        try:
            if path == "/api/auth/status":
                user = self.current_user()
                return self.send_json(HTTPStatus.OK, {
                    "setupRequired": self.account_count() == 0,
                    "authenticated": user is not None,
                    "user": public_user(user) if user else None,
                    "idleTimeoutSeconds": SESSION_SECONDS,
                })
            if path == "/api/state":
                user = self.require_session()
                state = self.app_state()
                if state is None:
                    return self.send_json(HTTPStatus.OK, {"initialized": False, "state": None})
                if user["role"] == "Employee":
                    self.require_permission(user, "state:read_self")
                    state = self.employee_state(state, user)
                else:
                    self.require_permission(user, "state:read_all")
                return self.send_json(HTTPStatus.OK, {"initialized": True, "state": state})
            if path == "/api/users":
                user = self.require_session()
                self.require_permission(user, "users:manage")
                with connect_db() as db:
                    rows = db.execute("SELECT * FROM users ORDER BY id").fetchall()
                return self.send_json(HTTPStatus.OK, {"users": [public_user(row) for row in rows]})
            if path == "/":
                body = (ROOT / "index.html").read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
        except ApiError as exc:
            self.handle_api_error(exc)
        except Exception:
            self.handle_unexpected_error()

    def do_POST(self):
        path = urlsplit(self.path).path
        try:
            self.require_same_origin()
            payload = self.read_json()
            if path == "/api/auth/setup":
                name = require_text(payload.get("name"), "name", 80)
                email = require_text(payload.get("email"), "email", 254).lower()
                if not valid_email(email):
                    raise ApiError(HTTPStatus.BAD_REQUEST, "Enter a valid account email.")
                password = require_password(payload.get("password"))
                salt, recovery_salt = secrets.token_bytes(16), secrets.token_bytes(16)
                recovery_code = new_recovery_code()
                now = int(time.time())
                with connect_db() as db:
                    if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                        raise ApiError(HTTPStatus.CONFLICT, "An administrator account already exists.")
                    cursor = db.execute(
                        """INSERT INTO users(
                            name,email,role,employee_id,active,password_salt,password_hash,
                            password_iterations,recovery_salt,recovery_hash,recovery_iterations,created_at
                        ) VALUES (?,?,'Admin',NULL,1,?,?,?,?,?,?,?)""",
                        (name, email, salt, derive_secret(password, salt), PASSWORD_ITERATIONS,
                         recovery_salt, derive_secret(recovery_code, recovery_salt), PASSWORD_ITERATIONS, now),
                    )
                    user_id = cursor.lastrowid
                cookie = self.issue_session(user_id)
                with connect_db() as db:
                    user = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
                return self.send_json(
                    HTTPStatus.CREATED,
                    {"recoveryCode": recovery_code, "user": public_user(user), "idleTimeoutSeconds": SESSION_SECONDS},
                    [("Set-Cookie", cookie)],
                )
            if path == "/api/auth/login":
                email = require_text(payload.get("email"), "email", 254).lower()
                password = payload.get("password")
                if not isinstance(password, str) or len(password) > 256:
                    password = ""
                key = self.rate_limit_key("login", email)
                if self.login_blocked(key):
                    raise ApiError(HTTPStatus.TOO_MANY_REQUESTS, "Too many attempts. Try again later.")
                with connect_db() as db:
                    user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
                valid = False
                if user:
                    iterations = int(user["password_iterations"])
                    valid = hmac.compare_digest(
                        derive_secret(password, user["password_salt"], iterations),
                        user["password_hash"],
                    )
                    if iterations < PASSWORD_ITERATIONS:
                        derive_secret(password, _DUMMY_SALT, PASSWORD_ITERATIONS - iterations)
                else:
                    derive_secret(password, _DUMMY_SALT, PASSWORD_ITERATIONS)
                if not user or not user["active"] or not valid:
                    self.record_login_failure(key)
                    raise ApiError(HTTPStatus.UNAUTHORIZED, "Email or password is incorrect.")
                with connect_db() as db:
                    if user["password_iterations"] < PASSWORD_ITERATIONS:
                        salt = secrets.token_bytes(16)
                        db.execute(
                            "UPDATE users SET password_salt=?,password_hash=?,password_iterations=? WHERE id=?",
                            (salt, derive_secret(password, salt), PASSWORD_ITERATIONS, user["id"]),
                        )
                    db.execute("DELETE FROM login_attempts WHERE attempt_key=?", (key,))
                cookie = self.issue_session(user["id"])
                return self.send_json(
                    HTTPStatus.OK,
                    {"user": public_user(user), "idleTimeoutSeconds": SESSION_SECONDS},
                    [("Set-Cookie", cookie)],
                )
            if path == "/api/auth/reset":
                email = require_text(payload.get("email"), "email", 254).lower()
                code = require_text(payload.get("recoveryCode"), "recoveryCode", 64).upper()
                password = require_password(payload.get("password"))
                key = self.rate_limit_key("reset", email)
                if self.login_blocked(key):
                    raise ApiError(HTTPStatus.TOO_MANY_REQUESTS, "Too many attempts. Try again later.")
                with connect_db() as db:
                    user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
                valid = False
                if user:
                    valid = hmac.compare_digest(
                        derive_secret(code, user["recovery_salt"], user["recovery_iterations"]),
                        user["recovery_hash"],
                    )
                else:
                    derive_secret(code, _DUMMY_SALT, PASSWORD_ITERATIONS)
                if not user or not user["active"] or not valid:
                    self.record_login_failure(key)
                    raise ApiError(HTTPStatus.UNAUTHORIZED, "Account email or recovery code is incorrect.")
                salt, recovery_salt = secrets.token_bytes(16), secrets.token_bytes(16)
                new_code = new_recovery_code()
                with connect_db() as db:
                    db.execute(
                        """UPDATE users SET password_salt=?,password_hash=?,password_iterations=?,
                           recovery_salt=?,recovery_hash=?,recovery_iterations=? WHERE id=?""",
                        (salt, derive_secret(password, salt), PASSWORD_ITERATIONS,
                         recovery_salt, derive_secret(new_code, recovery_salt), PASSWORD_ITERATIONS, user["id"]),
                    )
                    db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
                    db.execute("DELETE FROM login_attempts WHERE attempt_key=?", (key,))
                cookie = self.issue_session(user["id"])
                with connect_db() as db:
                    updated = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
                return self.send_json(
                    HTTPStatus.OK,
                    {"recoveryCode": new_code, "user": public_user(updated), "idleTimeoutSeconds": SESSION_SECONDS},
                    [("Set-Cookie", cookie)],
                )
            if path == "/api/auth/password":
                user = self.require_session()
                old_password = payload.get("currentPassword")
                if not isinstance(old_password, str) or len(old_password) > 256 or not hmac.compare_digest(
                    derive_secret(old_password, user["password_salt"], int(user["password_iterations"])),
                    user["password_hash"],
                ):
                    raise ApiError(HTTPStatus.UNAUTHORIZED, "Current password is incorrect.")
                new_password = require_password(payload.get("newPassword"))
                salt = secrets.token_bytes(16)
                with connect_db() as db:
                    db.execute("UPDATE users SET password_salt=?,password_hash=?,password_iterations=? WHERE id=?",
                               (salt, derive_secret(new_password, salt), PASSWORD_ITERATIONS, user["id"]))
                    db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
                cookie = self.issue_session(user["id"])
                return self.send_json(HTTPStatus.OK, {"ok": True}, [("Set-Cookie", cookie)])
            if path == "/api/auth/logout":
                was_authenticated = self.current_user() is not None
                return self.send_json(
                    HTTPStatus.OK, {"ok": True, "wasAuthenticated": was_authenticated},
                    [("Set-Cookie", self.clear_session())]
                )
            if path == "/api/users":
                actor = self.require_session()
                self.require_permission(actor, "users:manage")
                name, email, role, employee_id, password, active = self.normalized_user_fields(payload, creating=True)
                salt, recovery_salt = secrets.token_bytes(16), secrets.token_bytes(16)
                recovery_code = new_recovery_code()
                now = int(time.time())
                try:
                    with connect_db() as db:
                        cursor = db.execute(
                            """INSERT INTO users(
                                name,email,role,employee_id,active,password_salt,password_hash,
                                password_iterations,recovery_salt,recovery_hash,recovery_iterations,created_at
                            ) VALUES (?,?,?,?,1,?,?,?,?,?,?,?)""",
                            (name, email, role, employee_id, salt, derive_secret(password, salt), PASSWORD_ITERATIONS,
                             recovery_salt, derive_secret(recovery_code, recovery_salt), PASSWORD_ITERATIONS, now),
                        )
                        user_id = cursor.lastrowid
                except sqlite3.IntegrityError:
                    raise ApiError(HTTPStatus.CONFLICT, "An account already exists for this email or employee.")
                with connect_db() as db:
                    created = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
                return self.send_json(HTTPStatus.CREATED, {"user": public_user(created), "recoveryCode": recovery_code})
            if path == "/api/leave-requests":
                user = self.require_session()
                self.require_permission(user, "leave:create_self")
                if not user["employee_id"]:
                    raise ApiError(HTTPStatus.FORBIDDEN, "This account is not linked to an employee record.")
                leave_type = require_text(payload.get("type"), "type", 80)
                start = require_text(payload.get("start"), "start", 10)
                end = require_text(payload.get("end"), "end", 10)
                reason = require_text(payload.get("reason"), "reason", 500)
                if not DATE_RE.fullmatch(start) or not DATE_RE.fullmatch(end):
                    raise ApiError(HTTPStatus.BAD_REQUEST, "Enter a valid leave date range.")
                state = self.app_state()
                if not state:
                    raise ApiError(HTTPStatus.CONFLICT, "PeopleHub has not been initialized.")
                allowed_types = set(state.get("allowances", {})) | {"Unpaid leave"}
                if leave_type not in allowed_types:
                    raise ApiError(HTTPStatus.BAD_REQUEST, "Select a valid leave type.")
                employee = next((e for e in state.get("employees", []) if e.get("id") == user["employee_id"] and e.get("active")), None)
                if not employee:
                    raise ApiError(HTTPStatus.FORBIDDEN, "This employee account is not linked to an active employee record.")
                days = add_days_and_leave_balance(state, user["employee_id"], leave_type, start, end)
                leave = {
                    "id": max((r.get("id", 0) for r in state.get("leaves", [])), default=0) + 1,
                    "employee": user["employee_id"], "type": leave_type,
                    "start": start, "end": end, "days": days, "reason": reason,
                    "status": "Pending", "created": date.today().isoformat(),
                    "reviewer": None, "reviewedAt": None, "reviewNote": "",
                }
                state.setdefault("leaves", []).insert(0, leave)
                state.setdefault("activity", []).insert(
                    0, {"text": "Created a {} request for {}".format(leave_type.lower(), employee["name"]),
                        "employeeId": user["employee_id"], "date": datetime.utcnow().isoformat() + "Z"}
                )
                state["activity"] = state["activity"][:40]
                validate_state(state)
                self.save_app_state(state)
                return self.send_json(HTTPStatus.CREATED, {"leave": leave})
            raise ApiError(HTTPStatus.NOT_FOUND, "Not found.")
        except ApiError as exc:
            self.handle_api_error(exc)
        except Exception:
            self.handle_unexpected_error()

    def do_PUT(self):
        path = urlsplit(self.path).path
        try:
            self.require_same_origin()
            payload = self.read_json()
            user = self.require_session()
            if path == "/api/state":
                state = self.app_state()
                if user["role"] == "Employee":
                    raise ApiError(HTTPStatus.FORBIDDEN, "Employee accounts can submit leave requests only.")
                if state is None and user["role"] != "Admin":
                    raise ApiError(HTTPStatus.FORBIDDEN, "Only an administrator can initialize PeopleHub.")
                validate_state(payload)
                if user["role"] == "HR":
                    self.require_permission(user, "state:write_hr")
                    if state is not None:
                        protected = ("profile", "allowances", "notificationsEnabled", "weekStart")
                        if any(payload.get(key) != state.get(key) for key in protected):
                            raise ApiError(HTTPStatus.FORBIDDEN, "HR accounts cannot change administrator settings.")
                else:
                    self.require_permission(user, "state:write_all")
                self.save_app_state(payload)
                return self.send_json(HTTPStatus.OK, {"saved": True})
            match = re.fullmatch(r"/api/users/(\d+)", path)
            if match:
                actor = user
                self.require_permission(actor, "users:manage")
                target_id = int(match.group(1))
                name, email, role, employee_id, password, active = self.normalized_user_fields(payload)
                with connect_db() as db:
                    target = db.execute("SELECT * FROM users WHERE id=?", (target_id,)).fetchone()
                    if not target:
                        raise ApiError(HTTPStatus.NOT_FOUND, "Account not found.")
                    if target["role"] == "Admin" and target["active"] and (role != "Admin" or not active):
                        other_admin = db.execute(
                            "SELECT 1 FROM users WHERE id<>? AND role='Admin' AND active=1 LIMIT 1", (target_id,)
                        ).fetchone()
                        if not other_admin:
                            raise ApiError(HTTPStatus.CONFLICT, "The last active administrator cannot be disabled or demoted.")
                    if password is not None:
                        salt, recovery_salt = secrets.token_bytes(16), secrets.token_bytes(16)
                        recovery_code = new_recovery_code()
                        db.execute(
                            """UPDATE users SET name=?,email=?,role=?,employee_id=?,active=?,
                               password_salt=?,password_hash=?,password_iterations=?,recovery_salt=?,
                               recovery_hash=?,recovery_iterations=? WHERE id=?""",
                            (name, email, role, employee_id, int(active), salt, derive_secret(password, salt),
                             PASSWORD_ITERATIONS, recovery_salt, derive_secret(recovery_code, recovery_salt),
                             PASSWORD_ITERATIONS, target_id),
                        )
                    else:
                        recovery_code = None
                        db.execute(
                            "UPDATE users SET name=?,email=?,role=?,employee_id=?,active=? WHERE id=?",
                            (name, email, role, employee_id, int(active), target_id),
                        )
                    if password is not None or role != target["role"] or not active:
                        db.execute("DELETE FROM sessions WHERE user_id=?", (target_id,))
                    updated = db.execute("SELECT * FROM users WHERE id=?", (target_id,)).fetchone()
                return self.send_json(HTTPStatus.OK, {"user": public_user(updated), "recoveryCode": recovery_code})
            raise ApiError(HTTPStatus.NOT_FOUND, "Not found.")
        except sqlite3.IntegrityError:
            self.handle_api_error(ApiError(HTTPStatus.CONFLICT, "An account already exists for this email or employee."))
        except ApiError as exc:
            self.handle_api_error(exc)
        except Exception:
            self.handle_unexpected_error()

    def do_DELETE(self):
        path = urlsplit(self.path).path
        try:
            self.require_same_origin()
            actor = self.require_session()
            self.require_permission(actor, "users:manage")
            match = re.fullmatch(r"/api/users/(\d+)", path)
            if not match:
                raise ApiError(HTTPStatus.NOT_FOUND, "Not found.")
            target_id = int(match.group(1))
            if target_id == actor["id"]:
                raise ApiError(HTTPStatus.CONFLICT, "You cannot delete your own administrator account.")
            with connect_db() as db:
                target = db.execute("SELECT * FROM users WHERE id=?", (target_id,)).fetchone()
                if not target:
                    raise ApiError(HTTPStatus.NOT_FOUND, "Account not found.")
                if target["role"] == "Admin" and target["active"]:
                    other_admin = db.execute(
                        "SELECT 1 FROM users WHERE id<>? AND role='Admin' AND active=1 LIMIT 1", (target_id,)
                    ).fetchone()
                    if not other_admin:
                        raise ApiError(HTTPStatus.CONFLICT, "The last active administrator cannot be deleted.")
                db.execute("DELETE FROM users WHERE id=?", (target_id,))
            return self.send_json(HTTPStatus.OK, {"deleted": True})
        except ApiError as exc:
            self.handle_api_error(exc)
        except Exception:
            self.handle_unexpected_error()

    def do_OPTIONS(self):
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Allow", "GET, POST, PUT, DELETE, OPTIONS")
        self.end_headers()


def main():
    initialize_db()
    print("PeopleHub running at http://127.0.0.1:{}".format(PORT))
    print("SQLite database: {}".format(DB_PATH))
    ThreadingHTTPServer((HOST, PORT), PeopleHubHandler).serve_forever()


if __name__ == "__main__":
    main()
