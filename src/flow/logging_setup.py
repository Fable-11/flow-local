"""Rotating file log plus crash hooks, so problems can be diagnosed after the fact."""

from __future__ import annotations

import faulthandler
import logging
import logging.handlers
import os
import sys
import threading
import time
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_configured = False
_fault_file = None


def log_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "FlowLocal" / "logs"
    base.mkdir(parents=True, exist_ok=True)
    return base


def log_path() -> Path:
    return log_dir() / "flow.log"


TEXT_FREE_MARK = "no-dictation-text"  # logs written before 0.9.2 held what was said


def forget_old_logs(folder: Path | None = None) -> int:
    """Delete log files from versions that wrote dictated text into them. Runs once per computer.

    Returns how many files were removed. From this version on, the log holds sizes and timings only.
    """
    folder = folder or log_dir()
    mark = folder / TEXT_FREE_MARK
    if mark.exists():
        return 0
    removed = 0
    for old in folder.glob("flow.log*"):
        try:
            old.unlink()
            removed += 1
        except OSError:  # in use by another copy of the app: it is cleared on the next start
            return removed
    mark.write_text("Logs in this folder hold no dictated text.", encoding="utf-8")
    return removed


def setup_logging(level: int = logging.INFO, to_console: bool = True) -> Path:
    """Configure logging once. Safe to call repeatedly. Returns the log file path."""
    global _configured, _fault_file
    path = log_path()
    if _configured:
        return path
    _configured = True
    forget_old_logs(path.parent)
    root = logging.getLogger()
    root.setLevel(level)
    handlers: list[logging.Handler] = [
        logging.handlers.RotatingFileHandler(
            path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
    ]
    if to_console and sys.stderr is not None:  # pythonw has no console
        handlers.append(logging.StreamHandler(sys.stderr))
    for h in handlers:
        h.setFormatter(logging.Formatter(LOG_FORMAT))
        root.addHandler(h)
    for noisy in ("httpx", "httpcore", "huggingface_hub", "urllib3", "filelock"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    def excepthook(exc_type, exc, tb):  # noqa: ANN001
        logging.getLogger("flow").critical("uncaught exception", exc_info=(exc_type, exc, tb))

    def thread_hook(args):  # noqa: ANN001
        logging.getLogger("flow").critical(
            "uncaught exception in thread %s", args.thread.name if args.thread else "?",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )  # fmt: skip

    sys.excepthook = excepthook
    threading.excepthook = thread_hook
    try:  # native crashes (e.g. in a driver) leave a traceback behind
        _fault_file = open(log_dir() / "crash.log", "a", encoding="utf-8")  # noqa: SIM115
        faulthandler.enable(_fault_file)
    except OSError:
        pass
    return path


def log_health(path: Path | None = None) -> str:
    """One line for `doctor`: is the log being written, and does it hold problems?

    Counts only; no line of the log is quoted.
    """
    path = path or log_path()
    if not path.exists() or path.stat().st_size == 0:
        return "nothing written yet (start the app once)"
    age_s = max(0.0, time.time() - path.stat().st_mtime)
    if age_s < 3600:
        when = f"{int(age_s // 60)} min ago"
    elif age_s < 172_800:
        when = f"{int(age_s // 3600)} h ago"
    else:
        when = f"{int(age_s // 86_400)} days ago"
    problems = 0
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if " ERROR " in line or " CRITICAL " in line:
                problems += 1
    note = "no errors in it" if not problems else f"{problems} error line(s) in it"
    return f"last written {when}, {note}"
