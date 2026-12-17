# PeopleHub HRMS - Local Backend

## Start PeopleHub

1. Open PowerShell in this folder.
2. Run `python server.py`.
3. Open `http://127.0.0.1:8765` in your browser. Keep the terminal open while using PeopleHub.
4. On first start, create the administrator account. Use a password with at least 12 characters and save the one-time recovery code somewhere private. Later visits require your account email and password.
5. Press Ctrl+C in the terminal to stop the server.

The backend uses only Python's standard library. The SQLite database file `peoplehub.sqlite3` is created next to `server.py` on first start. Existing databases are upgraded without replacing the saved application state. The existing administrator is migrated to the Admin role; the password hash is rehashed after the first successful login.

## Roles and API

- Admin can read and update HRMS data and create, update, disable, and delete accounts from the User access screen and authenticated `/api/users` API.
- HR can manage employee, attendance, and leave data, but cannot manage accounts or administrator settings.
- Employee accounts are linked by an administrator to one active employee record. They can view only their own profile, attendance, and leave history, and submit their own leave requests.

Backend role checks protect API routes even if the frontend is modified. The `/api/auth/status` route reports only setup and current-session status. Protected data routes require a valid server-side session.

The account menu on every protected screen includes My Profile, Change Password, role-permitted Account Settings, and Logout. Logout confirms, invalidates the server session, clears the cookie and in-memory user data, and returns to sign-in. Sessions expire after inactivity; the default idle timeout is 12 hours. Set `PEOPLEHUB_SESSION_IDLE_SECONDS` to a value of at least 60 to configure it. Password changes and recovery reset other active sessions. Disabling an account removes its active sessions. An explicit logout ends the current browser session; other browsers remain signed in unless the password changes or the account is disabled.

## Verify

Run `python -m unittest -v test_peoplehub` to exercise authentication, authorization, input validation, session behavior, leave-request scoping, and migration of an existing account and data.

## What is stored

Passwords and recovery codes are stored as salted PBKDF2 hashes, never as plaintext. Session identifiers are generated randomly; only their hashes are stored in SQLite. The database also stores account roles, profile data, employee records, attendance, leave requests, settings, and activity. A migrated legacy account remains in its original table as an untouched migration backup.

## Vercel portfolio demo

Vercel serves the frontend as a public sample demo. It uses sample data and browser local storage; it does not use this Python API or SQLite file. Visitors do not share data, and changes do not sync across devices. Do not enter real employee information in the hosted demo.

## Scope and limitations

This is a single-computer local backend bound to `127.0.0.1`. It is not production hardened and has no automated backups, monitoring, or multi-user remote deployment. Set `PEOPLEHUB_COOKIE_SECURE=1` when placing the server behind an HTTPS proxy that forwards secure requests. A hosted HRMS needs a persistent database and a reviewed deployment architecture. Do not store real employee personal data. Biometric or punch-machine integration is not configured.
