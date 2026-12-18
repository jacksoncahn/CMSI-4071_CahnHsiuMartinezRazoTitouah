"""One JSON object per log record, with explicit event fields."""

import json
import logging
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname, "event": record.getMessage(),
        }
        for key in ("simulation_id", "execution_id", "simulation_name", "priority", "previous_status",
                    "status", "error", "counts", "output_directory", "executed_this_run"):
            if hasattr(record, key):
                message[key] = getattr(record, key)
        return json.dumps(message, ensure_ascii=True, allow_nan=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("src")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
