"""Entry point of Module 1 (acquisition): fetch the image tiles for the polygons.

Start from the repository folder (OSGeo4W Shell):

    python -m woodsites.acquisition --dry-run          plan, compare with the scratch archive
    python -m woodsites.acquisition --dry-run --real   plan, compare with the real archive
    python -m woodsites.acquisition                    fetch what is missing into the scratch archive
    python -m woodsites.acquisition --real             fetch what is missing into the REAL archive
        --only Hessen      only the tiles of one state
        --limit 10         at most 10 tiles in this run
                           (with --dry-run: how many tiles these options would fetch)

Without --real nothing is ever written into the real archive. A run can be
stopped and started again at any time: stored tiles are not fetched again.

The order of one run: read the settings, set up the log, let the factory build
the parts, run the coordinator. main does nothing else.

Exit codes: 0 done (nothing failed); 1 tiles failed, or the run stopped or
crashed (see the log); 2 wrong options or settings (see the console).
"""

import argparse
import logging
import sys

from woodsites.acquisition.factory import chosen_archive, create_coordinator
from woodsites.acquisition.keep_awake import keep_awake
from woodsites.acquisition.logging_setup import configure_logging
from woodsites.acquisition.settings import SettingsError, read_settings
from woodsites.acquisition.states import STATES

logger = logging.getLogger(__name__)


def positive_whole_number(text: str) -> int:
    """Read the value of --limit: a whole number of 1 or more."""
    try:
        number = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a whole number") from None
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    """Read the options of the command line.

    Input:  argv - the options as a list of texts; None means those the
            program was started with.
    Output: an object with the fields dry_run, real, only, limit.

    A wrong option ends the program with argparse's own message (code 2).
    """
    parser = argparse.ArgumentParser(
        prog="python -m woodsites.acquisition",
        description="Plan the image tiles for the polygons, compare them with the archive "
                    "and fetch the missing ones.")
    parser.add_argument("--dry-run", action="store_true",
                        help="plan and compare only; fetch and write nothing")
    parser.add_argument("--real", action="store_true",
                        help="use the real archive instead of the scratch archive")
    parser.add_argument("--only", choices=sorted(STATES), metavar="STATE",
                        help="fetch only the tiles of this state, e.g. Hessen")
    parser.add_argument("--limit", type=positive_whole_number, metavar="N",
                        help="fetch at most N tiles in this run")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run Module 1 once.

    Input:  argv - as for parse_arguments.
    Output: the exit code (0, 1 or 2, see the top of this file).
    """
    args = parse_arguments(argv)
    try:
        settings = read_settings()
    except SettingsError as error:
        # The log file is named in the settings, so there is no log yet:
        # this is the one message that goes to the console only.
        print(error, file=sys.stderr)
        return 2
    configure_logging(settings.log_file, settings.log_overwrite)

    mode = "dry run" if args.dry_run else "fetch"
    logger.info("start: %s on the %s archive", mode, "REAL" if args.real else "scratch")
    logger.info("polygon file: %s", settings.polygons_gpkg)
    logger.info("archive:      %s", chosen_archive(settings, args.real))
    logger.info("map servers:  %d in the server table", len(settings.services))

    try:
        coordinator = create_coordinator(settings, real=args.real)
        if args.dry_run:
            report = coordinator.run(dry_run=True, limit=args.limit, only=args.only)
        else:
            # Standby would drop the VPN and the archive drive halfway through.
            keep_awake(True)
            try:
                report = coordinator.run(dry_run=False, limit=args.limit, only=args.only)
            finally:
                keep_awake(False)
    except Exception:
        # Expected errors are handled by the coordinator; this is the safety net
        # for all others. logger.exception also writes the traceback, so the
        # reason is in the log file even if the console is closed.
        logger.exception("run stopped by an unexpected error")
        return 1
    if report.stopped or report.failed:
        return 1
    logger.info("done")
    return 0
