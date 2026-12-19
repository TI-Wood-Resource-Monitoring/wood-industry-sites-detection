"""Setting up the log, once per run.

Logging is cross-cutting: every program file that has something to report
writes `logger = logging.getLogger(__name__)` and uses it. Only the entry point
(main) decides where the messages go, by calling configure_logging() once.

The file is called logging_setup.py, not logging.py: a file named logging.py
would hide Python's own logging module.
"""

import logging
from pathlib import Path

# time, level, module the message comes from, message
LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def configure_logging(log_file: Path, overwrite: bool = False) -> None:
    """Send log messages to the console and to a file.

    Input:  log_file  - the log file (from Settings.log_file).
            overwrite - True starts an empty file; False appends, so that the
                        log of a crashed run survives the restart.
    Output: nothing.

    The console shows INFO and above (what a person follows during a run);
    the file also keeps DEBUG (every request, for finding a fault later).
    """
    # The folder (logs/) is git-ignored and may not exist on a fresh clone.
    log_file.parent.mkdir(parents=True, exist_ok=True)
    to_file = logging.FileHandler(log_file, mode="w" if overwrite else "a", encoding="utf-8")
    to_file.setLevel(logging.DEBUG)
    to_console = logging.StreamHandler()
    to_console.setLevel(logging.INFO)
    # force=True removes handlers set up before, so calling this twice does
    # not write every message twice.
    logging.basicConfig(level=logging.DEBUG, handlers=[to_console, to_file],
                        format=LOG_FORMAT, force=True)
