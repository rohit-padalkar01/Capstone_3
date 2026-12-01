# Device API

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
