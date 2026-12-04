# Unit tests for src/woodsites/acquisition/logging_setup.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# The log file is written into a temporary folder (pytest's tmp_path). What
# reaches the console is caught with pytest's capsys.

import logging

import pytest

from woodsites.acquisition.logging_setup import configure_logging

# Every test writes through this logger, as a program file would.
logger = logging.getLogger("woodsites.example")


@pytest.fixture(autouse=True)
def restore_root_logger():
    """Put the root logger back as it was after every test.

    configure_logging replaces the root logger's handlers (force=True). Without
    this, pytest's own log handlers would be gone for all later tests, and the
    log file would stay open (Windows cannot remove an open file).
    """
    root = logging.getLogger()
    handlers_before, level_before = root.handlers[:], root.level
    yield
    for handler in root.handlers:
        if handler not in handlers_before:
            handler.close()
    root.handlers[:] = handlers_before
    root.setLevel(level_before)


def test_folder_and_file_are_created(tmp_path):
    """The folder of the log file does not need to exist."""
    log_file = tmp_path / "logs" / "acquisition.log"
    configure_logging(log_file)
    logger.info("start")
    assert log_file.is_file()


def test_debug_only_in_the_file_info_in_both(tmp_path, capsys):
    """The console shows INFO and above; the file also keeps DEBUG."""
    log_file = tmp_path / "acquisition.log"
    configure_logging(log_file)
    logger.debug("request details")
    logger.info("tile fetched")
    console = capsys.readouterr().err
    in_file = log_file.read_text(encoding="utf-8")
    assert "tile fetched" in console
    assert "request details" not in console
    assert "tile fetched" in in_file
    assert "request details" in in_file


def test_line_names_level_and_module(tmp_path):
    """Each line says how serious it is and which module wrote it."""
    log_file = tmp_path / "acquisition.log"
    configure_logging(log_file)
    logger.warning("server slow")
    assert "WARNING  woodsites.example: server slow" in log_file.read_text(encoding="utf-8")


def test_append_keeps_the_old_content(tmp_path):
    """overwrite=False (the default): the log of an earlier run survives."""
    log_file = tmp_path / "acquisition.log"
    log_file.write_text("line of an earlier run\n", encoding="utf-8")
    configure_logging(log_file)
    logger.info("new run")
    in_file = log_file.read_text(encoding="utf-8")
    assert "line of an earlier run" in in_file
    assert "new run" in in_file


def test_overwrite_starts_an_empty_file(tmp_path):
    log_file = tmp_path / "acquisition.log"
    log_file.write_text("line of an earlier run\n", encoding="utf-8")
    configure_logging(log_file, overwrite=True)
    logger.info("new run")
    in_file = log_file.read_text(encoding="utf-8")
    assert "line of an earlier run" not in in_file
    assert "new run" in in_file


def test_second_call_does_not_write_twice(tmp_path):
    """Setting up twice must not write every message twice."""
    log_file = tmp_path / "acquisition.log"
    configure_logging(log_file)
    configure_logging(log_file)
    logger.info("once")
    assert log_file.read_text(encoding="utf-8").count("once") == 1
