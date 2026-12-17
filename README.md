# PeopleHub HRMS

A Python and SQLite HR management app with server-side sessions and Admin, HR, and Employee roles.

## Run locally

```powershell
python server.py
```

Open <http://127.0.0.1:8765>. On a fresh database, create the first Admin account. Passwords must be at least 12 characters. Save the one-time recovery code somewhere private. Later visits require that account's email and password.

To run the automated API and migration tests:

```powershell
python -m unittest -v test_peoplehub
```

## Roles

- **Admin** can read and manage HRMS state and create, update, disable, and delete accounts from the User access screen (backed by the authenticated `/api/users` API).
- **HR** can manage employee, attendance, and leave state. HR cannot manage accounts or change administrator settings.
- **Employee** can read only their linked employee record, attendance, and leave history, and can submit their own leave requests.

The existing single administrator is migrated to the Admin role on startup. The old password hash and application data are preserved; a successful login upgrades the hash to the current PBKDF2 work factor.

## Vercel demo

Vercel serves `index.html` as a public portfolio demo. It uses sample data and the current browser's local storage; it has no shared Python API or SQLite database. Do not enter real employee information there. The Python backend is intended to run locally. A hosted HRMS needs a persistent database and a production deployment design.

## Current limits

This is a local portfolio project, not a production HR platform. It binds to `127.0.0.1`, has no automated backup/restore or monitoring, and does not connect to biometric devices. Do not store real employee personal data. Review [README.txt](README.txt) for details.
