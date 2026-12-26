"""Logging: always to the console, and optionally to one file per day.

Settings (in .env): LOG_ENABLED, LOG_DIR, LOG_LEVEL, LOG_KEEP_DAYS
"""
import logging
import os
import re
from datetime import date, timedelta
from pathlib import Path

logger = logging.getLogger("gatelet")
FORMAT = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")


class DailyFileHandler(logging.Handler):
    """Writes to <folder>/YYYY-MM-DD.log and starts a new file each day."""

    def __init__(self, folder, keep_days=0):
        super().__init__()
        self.folder, self.keep_days = Path(folder), keep_days
        self.day, self.stream = None, None

    def emit(self, record):
        try:
            day = date.fromtimestamp(record.created)
            if day != self.day:
                self.open_file(day)
            self.stream.write(self.format(record) + "\n")
            self.stream.flush()
        except Exception:
            self.handleError(record)  # a logging problem must not stop the app

    def open_file(self, day):
        if self.stream:
            self.stream.close()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.stream = open(self.folder / f"{day}.log", "a", encoding="utf-8")
        self.day = day
        if self.keep_days > 0:
            self.delete_old(day - timedelta(days=self.keep_days))

    def delete_old(self, oldest):
        for file in self.folder.glob("*.log"):
            # only touch files that this handler names
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", file.stem) and file.stem < str(oldest):
                file.unlink(missing_ok=True)

    def close(self):
        if self.stream:
            self.stream.close()
            self.stream, self.day = None, None
        super().close()


def setup_logging():
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    handlers = [logging.StreamHandler()]
    if os.getenv("LOG_ENABLED", "false").strip().lower() in ("true", "1", "yes", "on"):
        handlers.append(DailyFileHandler(
            os.getenv("LOG_DIR", "logs"), int(os.getenv("LOG_KEEP_DAYS", 0))
        ))

    for handler in handlers:
        handler.setFormatter(FORMAT)
        logger.addHandler(handler)
    logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
    logger.propagate = False  # don't print everything twice
