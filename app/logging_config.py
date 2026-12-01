import hashlib
import logging
import sys
import traceback

import structlog


class SafeBoundLogger(structlog.stdlib.BoundLogger):
	def exception(self, event, *args, **kwargs):
		kwargs.setdefault("exc_info", True)
		return self.error(event, *args, **kwargs)


def sanitize_exception_info(_, __, event_dict):
	exc_info = event_dict.pop("exc_info", None)
	if exc_info:
		trace = exc_info[2] if isinstance(exc_info, tuple) else sys.exc_info()[2]
		event_dict["stack_trace"] = [
			{"file": frame.filename, "line": frame.lineno, "function": frame.name}
			for frame in traceback.extract_tb(trace)
		]
	return event_dict


def redact_sensitive_fields(_, __, event_dict):
	sensitive_fields = {"password", "token", "api_key", "authorization", "secret"}
	for key in event_dict:
		if isinstance(key, str) and key.lower() in sensitive_fields:
			event_dict[key] = "***"
	return event_dict


def configure_logging() -> None:
	logger = logging.getLogger("app")
	logger.setLevel(logging.INFO)
	logger.propagate = False
	if not logger.handlers:
		handler = logging.StreamHandler()
		handler.setFormatter(logging.Formatter("%(message)s"))
		logger.addHandler(handler)
	structlog.configure(
		processors=[
			structlog.contextvars.merge_contextvars,
			structlog.stdlib.add_log_level,
			structlog.processors.TimeStamper(fmt="iso", utc=True),
			sanitize_exception_info,
			redact_sensitive_fields,
			structlog.processors.JSONRenderer(),
		],
		logger_factory=structlog.stdlib.LoggerFactory(),
		wrapper_class=SafeBoundLogger,
		cache_logger_on_first_use=False,
	)


def safe_device_id(device_id: str) -> str:
	return hashlib.sha256(device_id.encode("utf-8", errors="surrogatepass")).hexdigest()[:16]