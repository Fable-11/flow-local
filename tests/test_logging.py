import faulthandler
import logging
import sys
import threading

import pytest

from flow import logging_setup


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = logging.getLogger()
    saved = (list(root.handlers), root.level, sys.excepthook, threading.excepthook)
    monkeypatch.setattr(logging_setup, "_configured", False)
    yield tmp_path
    for h in list(root.handlers):
        if h not in saved[0]:
            h.close()
            root.removeHandler(h)
    root.setLevel(saved[1])
    sys.excepthook, threading.excepthook = saved[2], saved[3]
    faulthandler.disable()


def test_log_file_written_and_rotating(isolated):
    path = logging_setup.setup_logging(to_console=False)
    assert path == isolated / "FlowLocal" / "logs" / "flow.log"
    logging.getLogger("flow.test").warning("hello log %s", "ünï")
    for h in logging.getLogger().handlers:
        h.flush()
    text = path.read_text("utf-8")
    assert "hello log ünï" in text and "WARNING" in text
    assert any(
        isinstance(h, logging.handlers.RotatingFileHandler) for h in logging.getLogger().handlers
    )


def test_setup_is_idempotent(isolated):
    logging_setup.setup_logging(to_console=False)
    n = len(logging.getLogger().handlers)
    logging_setup.setup_logging(to_console=False)
    assert len(logging.getLogger().handlers) == n


def test_uncaught_exceptions_are_logged(isolated):
    path = logging_setup.setup_logging(to_console=False)

    def boom():
        raise ValueError("thread exploded")

    t = threading.Thread(target=boom, name="boom-thread")
    t.start()
    t.join()
    for h in logging.getLogger().handlers:
        h.flush()
    text = path.read_text("utf-8")
    assert "uncaught exception in thread boom-thread" in text and "thread exploded" in text


def test_logs_from_older_versions_are_deleted_once(tmp_path):
    from flow.logging_setup import TEXT_FREE_MARK, forget_old_logs

    (tmp_path / "flow.log").write_text("raw='something that was said'", encoding="utf-8")
    (tmp_path / "flow.log.1").write_text("older", encoding="utf-8")
    (tmp_path / "crash.log").write_text("kept", encoding="utf-8")
    assert forget_old_logs(tmp_path) == 2
    assert not (tmp_path / "flow.log").exists() and (tmp_path / "crash.log").exists()
    assert (tmp_path / TEXT_FREE_MARK).exists()
    (tmp_path / "flow.log").write_text("5 words -> 5 words", encoding="utf-8")
    assert forget_old_logs(tmp_path) == 0  # only the first time
    assert (tmp_path / "flow.log").exists()


def test_log_health_counts_problems_without_quoting_the_log(tmp_path):
    from flow.logging_setup import log_health

    path = tmp_path / "flow.log"
    assert "nothing written yet" in log_health(path)
    path.write_text(
        "2026-01-01 10:00:00,000 INFO flow.app: [en] 5 words -> 5 words\n"
        "2026-01-01 10:00:01,000 ERROR flow.app: handler failed\n",
        encoding="utf-8",
    )
    line = log_health(path)
    assert "0 min ago" in line and "1 error line(s)" in line and "handler failed" not in line
