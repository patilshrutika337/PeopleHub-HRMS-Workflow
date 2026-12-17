"""Local API integration tests using a temporary SQLite database."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


PROJECT = Path(__file__).resolve().parent


class PeopleHubLocalPersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="peoplehub-test-")
        cls.db_path = Path(cls.temp_dir.name) / "peoplehub.sqlite3"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cls.port = sock.getsockname()[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.start_server()

    @classmethod
    def tearDownClass(cls):
        cls.stop_server()
        cls.temp_dir.cleanup()

    @classmethod
    def start_server(cls):
        env = os.environ.copy()
        env["PEOPLEHUB_DB_PATH"] = str(cls.db_path)
        env["PEOPLEHUB_PORT"] = str(cls.port)
        cls.process = subprocess.Popen(
            [sys.executable, "server.py"],
            cwd=PROJECT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if cls.process.poll() is not None:
                raise RuntimeError("PeopleHub server stopped during startup")
            try:
                with urlopen(cls.base_url + "/api/state", timeout=0.25):
                    return
            except Exception:
                time.sleep(0.05)
        cls.stop_server()
        raise RuntimeError("PeopleHub server did not become ready")

    @classmethod
    def stop_server(cls):
        process = getattr(cls, "process", None)
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    def request_json(self, path, method="GET", payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {}
        if data is not None:
            headers["Content-Type"] = "application/json"
            headers["X-Requested-With"] = "PeopleHub"
        request = Request(self.base_url + path, data=data, headers=headers, method=method)
        with urlopen(request, timeout=3) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_profile_and_employee_crud_persist_across_server_restart(self):
        with urlopen(self.base_url + "/", timeout=3) as response:
            page = response.read().decode("utf-8")
        self.assertEqual(response.status, 200)
        self.assertIn("Edit profile", page)
        self.assertIn("Add employee", page)

        status, initial = self.request_json("/api/state")
        self.assertEqual(status, 200)
        self.assertFalse(initial["initialized"])

        profile = {
            "name": "Samira Khan",
            "role": "People Manager",
            "email": "samira@example.test",
            "department": "People Operations",
            "phone": "555-0102",
        }
        employee = {
            "id": 1,
            "name": "Nina Rao",
            "email": "nina@example.test",
            "title": "Designer",
            "department": "Design",
            "type": "Full-time",
            "joined": "2024-02-12",
            "active": True,
        }
        state = {
            "profile": profile,
            "employees": [employee],
            "nextEmployeeId": 2,
            "attendance": [{"id": 1, "employee": 1, "date": "2026-11-10", "status": "Present"}],
            "leaves": [{"id": 1, "employee": 1, "status": "Pending"}],
            "leaveHistory": [{"leaveId": 1, "action": "Approved"}],
            "activity": [{"text": "Added Nina Rao", "employeeId": 1, "date": "2026-11-10"}],
        }

        status, result = self.request_json("/api/state", "PUT", state)
        self.assertEqual(status, 200)
        self.assertTrue(result["saved"])

        # Exercise edit, then delete cleanup as the browser app performs it.
        state["profile"]["phone"] = "555-0199"
        state["employees"][0]["title"] = "Senior Designer"
        self.request_json("/api/state", "PUT", state)
        state["employees"] = []
        state["attendance"] = []
        state["leaves"] = []
        state["leaveHistory"] = []
        state["activity"] = []
        self.request_json("/api/state", "PUT", state)

        self.stop_server()
        self.start_server()
        status, loaded = self.request_json("/api/state")
        self.assertEqual(status, 200)
        self.assertTrue(loaded["initialized"])
        self.assertEqual(loaded["state"]["profile"]["phone"], "555-0199")
        self.assertEqual(loaded["state"]["employees"], [])
        self.assertEqual(loaded["state"]["attendance"], [])
        self.assertEqual(loaded["state"]["leaves"], [])

    def test_rejects_incomplete_state_without_overwriting_saved_data(self):
        before = self.request_json("/api/state")[1]
        request = Request(
            self.base_url + "/api/state",
            data=json.dumps({"profile": {}, "employees": []}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Requested-With": "PeopleHub"},
            method="PUT",
        )
        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=3)
        self.assertEqual(raised.exception.code, 400)
        after = self.request_json("/api/state")[1]
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
