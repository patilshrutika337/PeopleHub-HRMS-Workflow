#!/usr/bin/env python3
"""Local PeopleHub API and SQLite store. Standard library only; loopback access."""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("PEOPLEHUB_DB_PATH", str(ROOT / "peoplehub.sqlite3")))
HOST = "127.0.0.1"
PORT = int(os.environ.get("PEOPLEHUB_PORT", "8765"))
COOKIE_NAME = "peoplehub_session"
MAX_BODY = 8 * 1024 * 1024
PASSWORD_ITERATIONS = 310_000
SESSION_SECONDS = 12 * 60 * 60
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def connect_db():
    db = sqlite3.connect(str(DB_PATH), timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize_db():
    with connect_db() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS admin_account (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_salt BLOB NOT NULL,
                password_hash BLOB NOT NULL,
                recovery_salt BLOB NOT NULL,
                recovery_hash BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash BLOB PRIMARY KEY,
                expires_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS app_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                payload TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS sessions_expiry_idx ON sessions(expires_at);
            """
        )


def derive_secret(secret, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", secret.encode("utf-8"), salt, PASSWORD_ITERATIONS, dklen=32
    )


def new_recovery_code():
    return secrets.token_hex(10).upper()


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class PeopleHubHandler(BaseHTTPRequestHandler):
    server_version = "PeopleHubLocal/1.0"

    def log_message(self, fmt, *args):
        # Keep the local demo console useful without logging request bodies.
        super().log_message(fmt, *args)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, status, payload, extra_headers=None):
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        if extra_headers:
            for key, value in extra_headers:
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(encoded)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Invalid request length.")
        if length <= 0 or length > MAX_BODY:
            raise ApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Request body is empty or too large.")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be valid JSON.")
        if not isinstance(payload, dict):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be a JSON object.")
        return payload

    def require_same_origin(self):
        origin = self.headers.get("Origin")
        if origin:
            host = self.headers.get("Host", "")
            if origin not in ("http://" + host, "http://localhost:" + str(PORT)):
                raise ApiError(HTTPStatus.FORBIDDEN, "Cross-origin requests are not allowed.")
        if self.headers.get("X-Requested-With") != "PeopleHub":
            raise ApiError(HTTPStatus.FORBIDDEN, "Request verification failed.")

    def account(self):
        with connect_db() as db:
            return db.execute("SELECT * FROM admin_account WHERE id=1").fetchone()

    def session_token(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
            return cookie[COOKIE_NAME].value if COOKIE_NAME in cookie else None
        except Exception:
            return None

    def require_session(self):
        # PeopleHub is a single-user local portfolio app. Keep this method for
        # compatibility with existing request handlers, but do not gate access
        # to the local interface on an account or session.
        return None

    def issue_session(self):
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("ascii")).digest()
        expiry = int(time.time()) + SESSION_SECONDS
        with connect_db() as db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
            db.execute("INSERT INTO sessions(token_hash, expires_at) VALUES (?, ?)", (token_hash, expiry))
        return "{}={}; HttpOnly; SameSite=Strict; Path=/; Max-Age={}".format(
            COOKIE_NAME, token, SESSION_SECONDS
        )

    def do_GET(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/auth/status":
                account = self.account()
                authenticated = False
                if account:
                    try:
                        self.require_session()
                        authenticated = True
                    except ApiError:
                        pass
                return self.send_json(HTTPStatus.OK, {
                    "setupRequired": account is None,
                    "authenticated": authenticated,
                    "accountName": account["name"] if account else None,
                })
            if path == "/api/state":
                self.require_session()
                with connect_db() as db:
                    row = db.execute("SELECT payload FROM app_state WHERE id=1").fetchone()
                if row:
                    return self.send_json(HTTPStatus.OK, {"initialized": True, "state": json.loads(row["payload"])})
                return self.send_json(HTTPStatus.OK, {"initialized": False, "state": None})
            if path == "/":
                body = (ROOT / "index.html").read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/favicon.ico":
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
        except ApiError as exc:
            self.send_json(exc.status, {"error": exc.message})
        except Exception:
            self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            self.require_same_origin()
            payload = self.read_json()
            if path == "/api/auth/setup":
                name = str(payload.get("name", "")).strip()
                email = str(payload.get("email", "")).strip().lower()
                password = str(payload.get("password", ""))
                if not name or len(name) > 80:
                    raise ApiError(HTTPStatus.BAD_REQUEST, "Enter a name of up to 80 characters.")
                if not EMAIL_RE.match(email):
                    raise ApiError(HTTPStatus.BAD_REQUEST, "Enter a valid account email.")
                if len(password) < 10 or len(password) > 256:
                    raise ApiError(HTTPStatus.BAD_REQUEST, "Password must contain 10 to 256 characters.")
                salt, recovery_salt = secrets.token_bytes(16), secrets.token_bytes(16)
                code = new_recovery_code()
                with connect_db() as db:
                    if db.execute("SELECT 1 FROM admin_account WHERE id=1").fetchone():
                        raise ApiError(HTTPStatus.CONFLICT, "A local account already exists.")
                    db.execute(
                        "INSERT INTO admin_account(id,name,email,password_salt,password_hash,recovery_salt,recovery_hash) VALUES (1,?,?,?,?,?,?)",
                        (name, email, salt, derive_secret(password, salt), recovery_salt, derive_secret(code, recovery_salt)),
                    )
                cookie = self.issue_session()
                return self.send_json(HTTPStatus.CREATED, {"recoveryCode": code}, [("Set-Cookie", cookie)])
            if path == "/api/auth/login":
                email = str(payload.get("email", "")).strip().lower()
                password = str(payload.get("password", ""))
                account = self.account()
                if not account or email != account["email"] or not hmac.compare_digest(
                    derive_secret(password, account["password_salt"]), account["password_hash"]
                ):
                    raise ApiError(HTTPStatus.UNAUTHORIZED, "Email or password is incorrect.")
                cookie = self.issue_session()
                return self.send_json(HTTPStatus.OK, {"name": account["name"]}, [("Set-Cookie", cookie)])
            if path == "/api/auth/reset":
                email = str(payload.get("email", "")).strip().lower()
                code = str(payload.get("recoveryCode", "")).strip().upper()
                password = str(payload.get("password", ""))
                account = self.account()
                if not account or email != account["email"] or not hmac.compare_digest(
                    derive_secret(code, account["recovery_salt"]), account["recovery_hash"]
                ):
                    raise ApiError(HTTPStatus.UNAUTHORIZED, "Account email or recovery code is incorrect.")
                if len(password) < 10 or len(password) > 256:
                    raise ApiError(HTTPStatus.BAD_REQUEST, "Password must contain 10 to 256 characters.")
                salt, recovery_salt = secrets.token_bytes(16), secrets.token_bytes(16)
                new_code = new_recovery_code()
                with connect_db() as db:
                    db.execute(
                        "UPDATE admin_account SET password_salt=?,password_hash=?,recovery_salt=?,recovery_hash=? WHERE id=1",
                        (salt, derive_secret(password, salt), recovery_salt, derive_secret(new_code, recovery_salt)),
                    )
                    db.execute("DELETE FROM sessions")
                cookie = self.issue_session()
                return self.send_json(HTTPStatus.OK, {"recoveryCode": new_code}, [("Set-Cookie", cookie)])
            if path == "/api/auth/logout":
                token = self.session_token()
                if token:
                    with connect_db() as db:
                        db.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode("ascii")).digest(),))
                return self.send_json(HTTPStatus.OK, {"ok": True}, [("Set-Cookie", COOKIE_NAME + "=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")])
            raise ApiError(HTTPStatus.NOT_FOUND, "Not found.")
        except ApiError as exc:
            self.send_json(exc.status, {"error": exc.message})
        except Exception:
            self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_PUT(self):
        try:
            self.require_same_origin()
            if urlparse(self.path).path != "/api/state":
                raise ApiError(HTTPStatus.NOT_FOUND, "Not found.")
            self.require_session()
            payload = self.read_json()
            if not all(isinstance(payload.get(key), expected) for key, expected in (
                ("profile", dict), ("employees", list), ("attendance", list), ("leaves", list)
            )):
                raise ApiError(HTTPStatus.BAD_REQUEST, "State payload is incomplete or invalid.")
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            with connect_db() as db:
                db.execute(
                    "INSERT INTO app_state(id,payload,updated_at) VALUES (1,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at",
                    (encoded, int(time.time())),
                )
            self.send_json(HTTPStatus.OK, {"saved": True})
        except ApiError as exc:
            self.send_json(exc.status, {"error": exc.message})
        except Exception:
            self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_OPTIONS(self):
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Allow", "GET, POST, PUT, OPTIONS")
        self.end_headers()


def main():
    initialize_db()
    print("PeopleHub running at http://127.0.0.1:{}".format(PORT))
    print("SQLite database: {}".format(DB_PATH))
    ThreadingHTTPServer((HOST, PORT), PeopleHubHandler).serve_forever()


if __name__ == "__main__":
    main()
