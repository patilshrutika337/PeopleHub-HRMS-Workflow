# PeopleHub HRMS — Local Backend

## Start PeopleHub

1. Open a terminal in this folder.
2. Run `python3 server.py`.
3. Open `http://127.0.0.1:8765` in your browser. Keep the terminal open while using PeopleHub.
4. PeopleHub opens directly without sign-in. Press Ctrl+C in the terminal to stop the server.

The backend uses only Python's standard library. No build step, package install, or external service is required. The SQLite database file `peoplehub.sqlite3` is created next to `server.py` on first start.

## Verify local persistence

Run `python -m unittest -v test_peoplehub` to exercise the local API, profile and employee state updates, invalid-save handling, and persistence across a server restart using a temporary test database.

## What is stored

PeopleHub serves the existing `index.html` and uses a same-origin JSON API. Profile data, employee records, attendance, leave requests, settings, and activity are stored in SQLite on this computer. The app can migrate existing `peoplehub-hrms-demo-v2` browser data if that storage belongs to this same `http://127.0.0.1:8765` origin. Data saved by an earlier `file://` launch is isolated by the browser and is not automatically visible to the server; it remains in that browser storage. Employee CRUD and profile changes are saved to the server.

This local portfolio version does not require an account or sign-in. The server binds to `127.0.0.1` and accepts local app requests without a session.

## Deploying the portfolio demo

On hosted static deployments such as Vercel, the frontend automatically uses browser local storage instead of the local Python server. Changes stay in that visitor's browser and do not sync across people or devices. This mode is for demonstration only; do not enter real employee information. The local SQLite backend is not deployed by this mode.

## Scope and limitations

This is a single-computer local backend bound to `127.0.0.1`. It is not accessible to other computers, does not provide cloud backups, and is not production hardened. Do not store real employee personal data. A biometric or punch machine is not connected; device integration needs the selected machine's model and vendor API or SDK. A hosted server and stronger operational security are required for multi-user, remote, or production use.
