"""Integration and migration tests for the local PeopleHub API."""

import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen


PROJECT = Path(__file__).resolve().parent
SERVER = PROJECT / "server.py"
ADMIN_EMAIL = "admin@example.test"
ADMIN_PASSWORD = "Admin-passphrase-2026!"
HR_PASSWORD = "Human-resources-2026!"
EMP_PASSWORD = "Employee-passphrase-2026!"


class ApiClient:
    def __init__(self, base_url, cookie=None):
        self.base_url = base_url
        self.cookie = cookie
        self.jar = CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.jar))

    def request(self, path, method="GET", payload=None, raw=None, content_type="application/json", cookie_override=None, extra_headers=None):
        if raw is not None:
            data = raw
        elif payload is None:
            data = None
        else:
            data = json.dumps(payload).encode("utf-8")
        headers = {}
        if content_type:
            headers["Content-Type"] = content_type
        if method in ("POST", "PUT", "DELETE"):
            headers["X-Requested-With"] = "PeopleHub"
        if extra_headers:
            headers.update(extra_headers)
        cookie = self.cookie if cookie_override is None else cookie_override
        if cookie:
            headers["Cookie"] = cookie
        request = Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            response = self.opener.open(request, timeout=8)
            status = response.status
            raw_response = response.read()
            cookie_header = response.headers.get("Set-Cookie")
        except HTTPError as exc:
            status = exc.code
            raw_response = exc.read()
            cookie_header = exc.headers.get("Set-Cookie")
        if cookie_override is None and cookie_header:
            if "Max-Age=0" in cookie_header:
                self.cookie = None
            else:
                self.cookie = cookie_header.split(";", 1)[0]
        try:
            body = json.loads(raw_response.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            body = raw_response.decode("utf-8", "replace")
        return status, body, cookie_header

    def json(self, path, method="GET", payload=None, **kwargs):
        status, body, _cookie = self.request(path, method, payload, **kwargs)
        return status, body


class PeopleHubSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix="peoplehub-security-test-")
        self.db_path = Path(self.temp_dir.name) / "peoplehub.sqlite3"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.client = ApiClient(self.base_url)
        self.start_server()

    def tearDown(self):
        self.stop_server()
        self.temp_dir.cleanup()

    def start_server(self, secure_cookie=False):
        env = os.environ.copy()
        env["PEOPLEHUB_DB_PATH"] = str(self.db_path)
        env["PEOPLEHUB_PORT"] = str(self.port)
        if secure_cookie:
            env["PEOPLEHUB_COOKIE_SECURE"] = "1"
        else:
            env.pop("PEOPLEHUB_COOKIE_SECURE", None)
        self.process = subprocess.Popen(
            [sys.executable, str(SERVER)], cwd=PROJECT, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("PeopleHub server stopped during startup")
            try:
                with urlopen(self.base_url + "/api/auth/status", timeout=0.25):
                    return
            except Exception:
                time.sleep(0.05)
        self.stop_server()
        raise RuntimeError("PeopleHub server did not become ready")

    def stop_server(self):
        process = getattr(self, "process", None)
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    def setup_admin(self):
        status, result, _cookie = self.client.request(
            "/api/auth/setup", "POST",
            {"name": "Samira Khan", "email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        self.assertEqual(status, 201, result)
        self.assertEqual(result["user"]["role"], "Admin")
        self.assertIn("HttpOnly", _cookie)
        self.assertIn("SameSite=Lax", _cookie)
        return result

    def seed_state(self):
        state = {
            "profile": {"name": "Samira Khan", "role": "HR Administrator", "email": ADMIN_EMAIL,
                        "department": "People Operations", "phone": "555-0102"},
            "employees": [
                {"id": 1, "name": "Nina Rao", "email": "nina@example.test", "title": "Designer",
                 "department": "Design", "type": "Full-time", "joined": "2024-02-12", "active": True},
                {"id": 2, "name": "Rohan Mehta", "email": "rohan@example.test", "title": "Engineer",
                 "department": "Engineering", "type": "Full-time", "joined": "2023-11-06", "active": True},
            ],
            "nextEmployeeId": 3,
            "attendance": [
                {"id": 1, "employee": 1, "date": "2026-12-10", "status": "Present", "checkIn": "09:00", "checkOut": "17:00"},
                {"id": 2, "employee": 2, "date": "2026-12-10", "status": "Remote", "checkIn": "09:15", "checkOut": "17:00"},
            ],
            "leaves": [
                {"id": 1, "employee": 1, "type": "Annual leave", "start": "2026-11-02", "end": "2026-11-02",
                 "days": 1, "reason": "Family event", "status": "Approved", "created": "2026-10-20",
                 "reviewer": "Samira Khan", "reviewedAt": "2026-10-21", "reviewNote": "Approved"},
                {"id": 2, "employee": 2, "type": "Sick leave", "start": "2026-11-03", "end": "2026-11-03",
                 "days": 1, "reason": "Appointment", "status": "Pending", "created": "2026-10-20",
                 "reviewer": None, "reviewedAt": None, "reviewNote": ""},
            ],
            "leaveHistory": [
                {"leaveId": 1, "action": "Approved", "reviewer": "Samira Khan", "date": "2026-10-21", "note": "Approved"},
            ],
            "activity": [], "allowances": {"Annual leave": 18, "Sick leave": 10, "Personal leave": 5},
            "notificationsEnabled": True, "weekStart": "Monday",
        }
        status, result = self.client.json("/api/state", "PUT", state)
        self.assertEqual(status, 200, result)
        return state

    def create_user(self, name, email, role, password, employee_id=None, client=None):
        client = client or self.client
        status, result = client.json("/api/users", "POST", {
            "name": name, "email": email, "role": role, "password": password,
            "employeeId": employee_id,
        })
        self.assertEqual(status, 201, result)
        return result["user"]

    def login(self, email, password):
        client = ApiClient(self.base_url)
        status, result, _cookie = client.request(
            "/api/auth/login", "POST", {"email": email, "password": password}
        )
        return status, result, client

    def test_authentication_is_required_and_initial_setup_is_one_time(self):
        status, result = self.client.json("/api/auth/status")
        self.assertEqual(status, 200)
        self.assertTrue(result["setupRequired"])
        self.assertEqual(self.client.json("/api/state")[0], 401)
        self.assertEqual(self.client.json("/api/state", "PUT", {})[0], 401)
        status, result, _cookie = self.client.request(
            "/api/auth/setup", "POST",
            {"name": "Samira Khan", "email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
            extra_headers={"Origin": "https://attacker.example"},
        )
        self.assertEqual(status, 403)
        self.setup_admin()
        status, result = self.client.json("/api/auth/setup", "POST", {
            "name": "Second Admin", "email": "second@example.test", "password": ADMIN_PASSWORD,
        })
        self.assertEqual(status, 409)
        self.assertEqual(result["error"], "An administrator account already exists.")
        status, result = self.client.json("/api/state")
        self.assertEqual(status, 200)
        self.assertFalse(result["initialized"])

    def test_login_generic_errors_rate_limit_session_rotation_expiry_and_logout(self):
        self.setup_admin()
        setup_cookie = self.client.cookie
        status, result, rotated_cookie = self.client.request(
            "/api/auth/login", "POST", {"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}
        )
        self.assertEqual(status, 200, result)
        self.assertNotEqual(setup_cookie, self.client.cookie)
        old_client = ApiClient(self.base_url, cookie=setup_cookie)
        self.assertEqual(old_client.json("/api/state")[0], 401)

        wrong_status, wrong, _client = self.login(ADMIN_EMAIL, "wrong-passphrase")
        unknown_status, unknown, _client = self.login("unknown@example.test", "wrong-passphrase")
        self.assertEqual(wrong_status, 401)
        self.assertEqual(unknown_status, 401)
        self.assertEqual(wrong["error"], unknown["error"])
        self.assertEqual(self.login("admin@example.test' OR 1=1--", ADMIN_PASSWORD)[0], 401)

        throttle_email = "rate-limit@example.test"
        for _ in range(5):
            self.assertEqual(self.login(throttle_email, "incorrect-password")[0], 401)
        self.assertEqual(self.login(throttle_email, "incorrect-password")[0], 429)

        with sqlite3.connect(self.db_path) as db:
            db.execute("UPDATE sessions SET expires_at=?", (int(time.time()) - 1,))
        self.assertEqual(self.client.json("/api/state")[0], 401)
        expired_status, expired_status_body, _ = self.client.request("/api/auth/status")
        self.assertEqual(expired_status, 200)
        self.assertFalse(expired_status_body["authenticated"])
        status, result, _cookie = self.client.request(
            "/api/auth/login", "POST", {"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}
        )
        self.assertEqual(status, 200, result)
        reusable = self.client.cookie
        self.assertEqual(self.client.json("/api/auth/logout", "POST", {})[0], 200)
        self.assertEqual(ApiClient(self.base_url, cookie=reusable).json("/api/state")[0], 401)

    def test_logout_invalidates_employee_hr_and_admin_sessions_and_allows_user_switch(self):
        self.setup_admin()
        self.seed_state()
        self.create_user("Harper Lee", "hr@example.test", "HR", HR_PASSWORD)
        self.create_user("Nina Rao", "nina@example.test", "Employee", EMP_PASSWORD, employee_id=1)
        for email, password, role in (
            (ADMIN_EMAIL, ADMIN_PASSWORD, "Admin"),
            ("hr@example.test", HR_PASSWORD, "HR"),
            ("nina@example.test", EMP_PASSWORD, "Employee"),
        ):
            status, result, client = self.login(email, password)
            self.assertEqual(status, 200, result)
            old_cookie = client.cookie
            self.assertEqual(client.json("/api/auth/status")[1]["user"]["role"], role)
            logout_status, logout_result, clear_cookie = client.request("/api/auth/logout", "POST", {})
            self.assertEqual(logout_status, 200, logout_result)
            self.assertTrue(logout_result["wasAuthenticated"])
            self.assertIn("Max-Age=0", clear_cookie)
            self.assertIsNone(client.cookie)
            old_session = ApiClient(self.base_url, cookie=old_cookie)
            self.assertEqual(old_session.json("/api/state")[0], 401)
            self.assertFalse(old_session.json("/api/auth/status")[1]["authenticated"])

        # Reuse this browser jar for another account after logout; old account state is not returned.
        status, _, browser = self.login(ADMIN_EMAIL, ADMIN_PASSWORD)
        self.assertEqual(status, 200)
        self.assertEqual(browser.json("/api/auth/logout", "POST", {})[0], 200)
        status, _, _ = browser.request("/api/auth/login", "POST", {"email": "nina@example.test", "password": EMP_PASSWORD})
        self.assertEqual(status, 200)
        status, data = browser.json("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual([row["id"] for row in data["state"]["employees"]], [1])

    def test_password_change_rotates_current_session_and_revokes_other_sessions(self):
        self.setup_admin()
        status, _result, other = self.login(ADMIN_EMAIL, ADMIN_PASSWORD)
        self.assertEqual(status, 200)
        old_current = self.client.cookie
        status, result, _cookie = self.client.request("/api/auth/password", "POST", {
            "currentPassword": ADMIN_PASSWORD, "newPassword": "Changed-admin-passphrase-2027!",
        })
        self.assertEqual(status, 200, result)
        self.assertEqual(self.client.json("/api/state")[0], 200)
        self.assertEqual(other.json("/api/state")[0], 401)
        self.assertEqual(ApiClient(self.base_url, cookie=old_current).json("/api/state")[0], 401)
        self.assertEqual(self.login(ADMIN_EMAIL, ADMIN_PASSWORD)[0], 401)
        self.assertEqual(self.login(ADMIN_EMAIL, "Changed-admin-passphrase-2027!")[0], 200)

    def test_session_renewal_cache_headers_and_frontend_account_exit_controls(self):
        self.setup_admin()
        status, result = self.client.json("/api/auth/status")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(result["idleTimeoutSeconds"], 60)
        before = int(time.time()) + 6
        self.assertEqual(self.client.json("/api/state")[0], 200)
        with sqlite3.connect(self.db_path) as db:
            expires = db.execute("SELECT expires_at FROM sessions").fetchone()[0]
        self.assertGreater(expires, before)
        request = Request(self.base_url + "/api/auth/status", headers={"Cookie": self.client.cookie})
        response = urlopen(request)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        response = urlopen(self.base_url + "/")
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        html = response.read().decode("utf-8")
        self.assertIn('data-action="signout"', html)
        self.assertIn('data-icon="log-out"', html)
        self.assertIn('data-action="change-password"', html)
        self.assertIn("window.addEventListener('pageshow'", html)
        self.assertIn("account-menu-trigger.top-profile{display:flex}", html)

    def test_admin_hr_and_employee_permissions_and_private_record_scoping(self):
        self.setup_admin()
        state = self.seed_state()
        self.create_user("Harper Lee", "hr@example.test", "HR", HR_PASSWORD)
        nina_account = self.create_user("Nina Rao", "nina@example.test", "Employee", EMP_PASSWORD, employee_id=1)
        self.create_user("Rohan Mehta", "rohan@example.test", "Employee", "Rohan-employee-2026!", employee_id=2)

        hr_status, _hr, hr = self.login("hr@example.test", HR_PASSWORD)
        self.assertEqual(hr_status, 200)
        self.assertEqual(hr.json("/api/users")[0], 403)
        self.assertEqual(hr.json("/api/state")[0], 200)
        altered = json.loads(json.dumps(state))
        altered["profile"]["name"] = "HR attempted profile change"
        self.assertEqual(hr.json("/api/state", "PUT", altered)[0], 403)
        changed = json.loads(json.dumps(state))
        changed["employees"][0]["title"] = "Senior Designer"
        self.assertEqual(hr.json("/api/state", "PUT", changed)[0], 200)

        emp_status, _emp, employee = self.login("nina@example.test", EMP_PASSWORD)
        self.assertEqual(emp_status, 200)
        status, own_state = employee.json("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual([row["id"] for row in own_state["state"]["employees"]], [1])
        self.assertEqual([row["employee"] for row in own_state["state"]["attendance"]], [1])
        self.assertEqual([row["employee"] for row in own_state["state"]["leaves"]], [1])
        self.assertNotIn("Rohan Mehta", json.dumps(own_state))
        self.assertEqual(employee.json("/api/users")[0], 403)
        self.assertEqual(employee.json("/api/state", "PUT", own_state["state"])[0], 403)

        next_monday = date.today() + timedelta(days=(7 - date.today().weekday()) or 7)
        end = next_monday + timedelta(days=1)
        status, created = employee.json("/api/leave-requests", "POST", {
            "employeeId": 2, "type": "Annual leave", "start": next_monday.isoformat(),
            "end": end.isoformat(), "reason": "Personal leave request",
        })
        self.assertEqual(status, 201, created)
        self.assertEqual(created["leave"]["employee"], 1)
        _status, loaded = employee.json("/api/state")
        self.assertTrue(all(row["employee"] == 1 for row in loaded["state"]["leaves"]))
        too_long = employee.json("/api/leave-requests", "POST", {
            "type": "Annual leave", "start": next_monday.isoformat(),
            "end": (next_monday + timedelta(days=366)).isoformat(), "reason": "Long request",
        })
        self.assertEqual(too_long[0], 400)
        inactive = json.loads(json.dumps(changed))
        inactive["employees"][0]["active"] = False
        self.assertEqual(hr.json("/api/state", "PUT", inactive)[0], 200)
        self.assertEqual(employee.json("/api/state")[0], 401)
        disabled_account = {
            "name": nina_account["name"], "email": nina_account["email"], "role": "Employee",
            "employeeId": 1, "active": False,
        }
        self.assertEqual(self.client.json("/api/users/" + str(nina_account["id"]), "PUT", disabled_account)[0], 200)
        reactivated = json.loads(json.dumps(inactive))
        reactivated["employees"][0]["active"] = True
        self.assertEqual(hr.json("/api/state", "PUT", reactivated)[0], 200)
        disabled_account["active"] = True
        self.assertEqual(self.client.json("/api/users/" + str(nina_account["id"]), "PUT", disabled_account)[0], 200)
        nina_status, _nina, nina_client = self.login("nina@example.test", EMP_PASSWORD)
        self.assertEqual(nina_status, 200)
        disabled_account["active"] = False
        self.assertEqual(self.client.json("/api/users/" + str(nina_account["id"]), "PUT", disabled_account)[0], 200)
        self.assertEqual(nina_client.json("/api/state")[0], 401)
        disabled_account["active"] = True
        self.assertEqual(self.client.json("/api/users/" + str(nina_account["id"]), "PUT", disabled_account)[0], 200)
        self.assertEqual(self.login("nina@example.test", EMP_PASSWORD)[0], 200)

    def test_input_validation_and_failed_state_write_preserves_data(self):
        self.setup_admin()
        original = self.seed_state()
        status, _response = self.client.json("/api/users", "POST", {
            "name": "N" * 81, "email": "long-name@example.test", "role": "HR",
            "password": HR_PASSWORD, "employeeId": None,
        })
        self.assertEqual(status, 400)
        invalid_state = json.loads(json.dumps(original))
        invalid_state["allowances"]["Annual leave"] = "<img src=x onerror=alert(1)>"
        status, _result = self.client.json("/api/state", "PUT", invalid_state)
        self.assertEqual(status, 400)
        invalid_date_state = json.loads(json.dumps(original))
        invalid_date_state["attendance"][0]["date"] = "2026-99-99"
        self.assertEqual(self.client.json("/api/state", "PUT", invalid_date_state)[0], 400)
        self.assertEqual(self.client.json("/api/state")[1]["state"], original)

        status, malformed, _cookie = self.client.request(
            "/api/state", "PUT", raw=b'{"profile":{},"profile":{}}'
        )
        self.assertEqual(status, 400)
        self.assertEqual(malformed["error"], "Request body must be valid JSON.")
        self.assertEqual(self.client.request("/api/state", "PUT", raw=b"{}", content_type="text/plain")[0], 415)
        self.assertEqual(self.client.request("/api/state", "PUT", raw=b"{}", content_type="application/json")[0], 400)
        self.assertEqual(self.client.request("/api/state", "PUT", raw=b"", content_type="application/json")[0], 400)
        self.assertEqual(self.client.request("/api/state", "PUT", raw=b"{}", extra_headers={"Content-Length": str(9 * 1024 * 1024)})[0], 413)

        method_status, error_body, _cookie = self.client.request("/api/state", "PATCH")
        self.assertEqual(method_status, 405)
        self.assertEqual(error_body["error"], "Method not allowed.")
        self.assertNotIn("Python/", json.dumps(error_body))

        with sqlite3.connect(self.db_path) as db:
            db.execute("PRAGMA foreign_keys=ON")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "INSERT INTO sessions(token_hash,user_id,expires_at,created_at) VALUES (?,?,?,?)",
                    (b"invalid-user-test", 99999, int(time.time()) + 60, int(time.time())),
                )

    def test_admin_user_management_duplicate_and_last_admin_protection(self):
        self.setup_admin()
        self.seed_state()
        hr = self.create_user("Harper Lee", "hr@example.test", "HR", HR_PASSWORD)
        status, duplicate = self.client.json("/api/users", "POST", {
            "name": "Duplicate", "email": "HR@example.test", "role": "HR",
            "password": HR_PASSWORD, "employeeId": None,
        })
        self.assertEqual(status, 409)
        self.assertIn("already exists", duplicate["error"])
        status, users = self.client.json("/api/users")
        self.assertEqual(status, 200)
        self.assertEqual({u["role"] for u in users["users"]}, {"Admin", "HR"})
        status, response = self.client.json("/api/users/1", "PUT", {
            "name": "Samira Khan", "email": ADMIN_EMAIL, "role": "HR",
            "employeeId": None, "active": True,
        })
        self.assertEqual(status, 409)
        self.assertIn("last active administrator", response["error"])
        status, response = self.client.json("/api/users/" + str(hr["id"]), "DELETE")
        self.assertEqual(status, 200)
        self.assertEqual(self.client.json("/api/users/" + str(hr["id"]))[0], 404)

    def test_password_recovery_rotates_code_and_secure_cookie_can_be_enabled(self):
        created = self.setup_admin()
        initial_code = created["recoveryCode"]
        status, _other, other_session = self.login(ADMIN_EMAIL, ADMIN_PASSWORD)
        self.assertEqual(status, 200)
        status, reset, _cookie = self.client.request("/api/auth/reset", "POST", {
            "email": ADMIN_EMAIL, "recoveryCode": initial_code,
            "password": "New-admin-passphrase-2027!",
        })
        self.assertEqual(status, 200, reset)
        self.assertNotEqual(reset["recoveryCode"], initial_code)
        self.assertEqual(other_session.json("/api/state")[0], 401)
        self.assertEqual(self.login(ADMIN_EMAIL, ADMIN_PASSWORD)[0], 401)
        self.assertEqual(self.login(ADMIN_EMAIL, "New-admin-passphrase-2027!")[0], 200)

        self.stop_server()
        self.db_path = Path(self.temp_dir.name) / "secure-cookie.sqlite3"
        self.client = ApiClient(self.base_url)
        self.start_server(secure_cookie=True)
        secure_client = ApiClient(self.base_url)
        status, result, cookie = secure_client.request("/api/auth/setup", "POST", {
            "name": "Secure Cookie Admin", "email": "secure@example.test", "password": ADMIN_PASSWORD,
        })
        self.assertEqual(status, 201, result)
        self.assertIn("; Secure", cookie)


class LegacyMigrationTests(unittest.TestCase):
    def test_existing_account_session_and_app_state_are_migrated_without_reset(self):
        with tempfile.TemporaryDirectory(prefix="peoplehub-legacy-test-") as folder:
            db_path = Path(folder) / "legacy.sqlite3"
            port = self._free_port()
            password = "Existing-admin-passphrase!"
            recovery = "A1B2C3D4E5F6A7B8C9D0"
            salt = b"legacy-password-salt"
            recovery_salt = b"legacy-recovery-salt"
            password_hash = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000, dklen=32)
            recovery_hash = hashlib.pbkdf2_hmac("sha256", recovery.encode(), recovery_salt, 310_000, dklen=32)
            raw_session = "previous-server-session-token"
            token_hash = hashlib.sha256(raw_session.encode("ascii")).digest()
            old_state = {"profile": {"name": "Existing profile", "role": "HR Admin", "email": "old@example.test"},
                         "employees": [], "attendance": [], "leaves": [], "allowances": {}}
            db = sqlite3.connect(db_path)
            try:
                db.executescript("""
                    CREATE TABLE admin_account (
                        id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
                        password_salt BLOB NOT NULL, password_hash BLOB NOT NULL,
                        recovery_salt BLOB NOT NULL, recovery_hash BLOB NOT NULL
                    );
                    CREATE TABLE sessions(token_hash BLOB PRIMARY KEY, expires_at INTEGER NOT NULL);
                    CREATE TABLE app_state(id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL, updated_at INTEGER NOT NULL);
                """)
                db.execute("INSERT INTO admin_account VALUES (1,?,?,?,?,?,?)", (
                    "Legacy Admin", "legacy@example.test", salt, password_hash, recovery_salt, recovery_hash,
                ))
                db.execute("INSERT INTO sessions VALUES (?,?)", (token_hash, int(time.time()) + 3600))
                db.execute("INSERT INTO app_state VALUES (1,?,?)", (json.dumps(old_state), int(time.time())))
                db.commit()
            finally:
                db.close()
            process = self._start_server(db_path, port)
            try:
                base_url = f"http://127.0.0.1:{port}"
                session_client = ApiClient(base_url, cookie="peoplehub_session=" + raw_session)
                auth_status, auth_state = session_client.json("/api/auth/status")
                self.assertTrue(auth_state.get("authenticated"), auth_state)
                status, state = session_client.json("/api/state")
                self.assertEqual(status, 200, state)
                self.assertEqual(state["state"], old_state)
                login = ApiClient(base_url)
                status, result, _cookie = login.request(
                    "/api/auth/login", "POST",
                    {"email": "legacy@example.test", "password": password},
                )
                self.assertEqual(status, 200, result)
                self.assertEqual(result["user"]["role"], "Admin")
                db = sqlite3.connect(db_path)
                try:
                    account = db.execute(
                        "SELECT name,password_hash,password_iterations,role FROM users WHERE id=1"
                    ).fetchone()
                    legacy_hash = db.execute("SELECT password_hash FROM admin_account WHERE id=1").fetchone()[0]
                    saved_state = db.execute("SELECT payload FROM app_state WHERE id=1").fetchone()[0]
                    check = db.execute("PRAGMA foreign_key_check").fetchall()
                finally:
                    db.close()
                self.assertEqual(account[0], "Legacy Admin")
                self.assertNotEqual(account[1], password_hash)
                self.assertEqual(account[2], 600_000)
                self.assertEqual(account[3], "Admin")
                self.assertEqual(legacy_hash, password_hash)
                self.assertEqual(json.loads(saved_state), old_state)
                self.assertEqual(check, [])
            finally:
                process.terminate()
                process.wait(timeout=5)

    @staticmethod
    def _free_port():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    @staticmethod
    def _start_server(db_path, port):
        env = os.environ.copy()
        env["PEOPLEHUB_DB_PATH"] = str(db_path)
        env["PEOPLEHUB_PORT"] = str(port)
        process = subprocess.Popen(
            [sys.executable, str(SERVER)], cwd=PROJECT, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("PeopleHub migration server stopped during startup")
            try:
                with urlopen(f"http://127.0.0.1:{port}/api/auth/status", timeout=0.25):
                    return process
            except Exception:
                time.sleep(0.05)
        process.terminate()
        raise RuntimeError("PeopleHub migration server did not become ready")


if __name__ == "__main__":
    unittest.main()
