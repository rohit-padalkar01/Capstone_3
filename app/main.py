import re
import time
import uuid
from contextlib import asynccontextmanager
from typing import AsyncIterator

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.db.database import engine
from app.db.models import Base as ModelsBase
from app.logging_config import configure_logging, safe_device_id
from app.routes.alerts import router as alerts_router
from app.routes.analytics import router as analytics_router
from app.routes.devices import router as devices_router
from app.routes.health import router as health_router
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError


logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
	configure_logging()
	ModelsBase.metadata.create_all(bind=engine)
	# create_all skips existing tables, so add new indexes to existing databases too.
	for table in ModelsBase.metadata.tables.values():
		for index in table.indexes:
			index.create(bind=engine, checkfirst=True)
	yield


app = FastAPI(
	title="Device API",
	lifespan=lifespan,
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
	structlog.contextvars.clear_contextvars()
	started_at = time.perf_counter()
	try:
		client_request_id = request.headers.get("X-Request-ID", "")
		request_id = (
			client_request_id
			if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", client_request_id)
			else uuid.uuid4().hex
		)
		structlog.contextvars.bind_contextvars(request_id=request_id)
		status_code = 500
		try:
			response = await call_next(request)
			status_code = response.status_code
			response.headers["X-Request-ID"] = request_id
			return response
		except Exception as error:
			logger.exception("request_failed", error_type=type(error).__name__)
			raise
		finally:
			route = request.scope.get("route")
			logger.info(
				"request_completed",
				method=request.method,
				path=getattr(route, "path", request.url.path),
				status_code=status_code,
				duration_ms=(time.perf_counter() - started_at) * 1000,
			)
	finally:
		structlog.contextvars.clear_contextvars()


@app.exception_handler(DeviceAlreadyExistsError)
async def device_already_exists_handler(
	request: Request, error: DeviceAlreadyExistsError
) -> JSONResponse:
	logger.warning(
		"device_request_failed",
		error_type=type(error).__name__,
		device_id=safe_device_id(error.device_id),
	)
	return JSONResponse(status_code=409, content={"detail": str(error)})


@app.exception_handler(DeviceNotFoundError)
async def device_not_found_handler(
	request: Request, error: DeviceNotFoundError
) -> JSONResponse:
	logger.warning(
		"device_request_failed",
		error_type=type(error).__name__,
		device_id=safe_device_id(error.device_id),
	)
	return JSONResponse(status_code=404, content={"detail": str(error)})


app.include_router(devices_router)
app.include_router(alerts_router)
app.include_router(analytics_router)
app.include_router(health_router)
