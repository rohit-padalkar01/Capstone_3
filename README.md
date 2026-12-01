# NetPulse Device API

A small modular FastAPI service for registering and managing network devices. Routes handle HTTP requests, the service layer applies device rules, and the SQLAlchemy repository stores devices and alerts in SQLite.

Device and alert data is stored in the local `netpulse.db` file. Restarting the server does not clear registered devices or alerts. The schema is created at application startup for this lab; no Alembic migrations are used.

## Setup

From the project root, create and activate a virtual environment, then install the dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run

Start the development server from the project root:

```bash
python -m uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) for the interactive Swagger UI. The generated OpenAPI document is at [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json).

## Logging

Application events are JSON objects written to the server's standard error. Each includes `event`, `level`, and an ISO 8601 UTC `timestamp`. Request events also include `request_id`; `request_completed` includes `method`, the route `path` template when available, `status_code`, and `duration_ms`. Device events include `device_id`, a truncated SHA-256 hash of the device ID, not its raw value.

For example, a status transition produces events like:

```json
{"event":"device_status_changed","level":"info","timestamp":"2026-12-01T06:55:56Z","request_id":"lab-trace-401","device_id":"aaa49995464baa0b"}
```

The `request_id` correlates events from one HTTP request. Clients can supply `X-Request-ID` using 1-64 ASCII letters, numbers, underscores, or hyphens; otherwise the server generates one and returns it in the response header. The hashed `device_id` identifies a device across requests; it is not the request ID. Hashes are deterministic and are not a guarantee of anonymity.

`INFO` records normal workflow and request completion, `WARNING` records handled device errors such as 404 and 409, and `ERROR` records unexpected failures with sanitized stack frame locations. Unexpected exceptions are re-raised; the ASGI server may separately log an unsanitized traceback, so avoid putting secrets in exception messages as well.

Do not log request bodies, passwords, tokens, credentials, connection URLs, or personal data. Avoid sensitive data in URLs and client-supplied request IDs as well. Application request events omit query strings and use route templates where available, but an unmatched path can appear in logs and server access logs are separate.

Application logs redact top-level fields named `password`, `token`, `api_key`, `authorization`, and `secret` (case-insensitive). Redaction is a last-resort safety net, not permission to log whole request bodies, personal data, or nested sensitive structures; nested values and differently named fields are not redacted.

## ASGI and WSGI

Uvicorn is the ASGI server, and FastAPI is the ASGI application. ASGI supports asynchronous endpoints such as the simulated probe, unlike the older synchronous WSGI interface. The probe endpoint currently performs its SQLAlchemy lookup through a synchronous repository inside an async route, briefly blocking the event loop; this is a small-lab trade-off. For production database work, prefer a synchronous `def` route (which FastAPI runs in a thread pool) or an async SQLAlchemy session.

Run the standalone asynchronous probe timing demo from the project root (no database or API server required):

```bash
python -m examples.async_probe_demo
```

## Endpoints

- `POST /devices` registers a device and returns `201`.
- `GET /devices` lists registered devices.
- `GET /devices/summary` returns device totals, status counts, and sorted unique device types.
- `GET /devices/{device_id}` retrieves a device.
- `PATCH /devices/{device_id}/status` updates a device to `online` or `offline`.
- `GET /alerts` lists offline alerts. An alert is created when an existing device changes from `online` to `offline`.
- `GET /health` returns `{"status":"ok"}`.

Device types are `router`, `switch`, or `server`; IP addresses must be IPv4. Status defaults to `online` when omitted during registration.

## Tests

Run the service tests from the project root:

```bash
python -m pytest -q
```
