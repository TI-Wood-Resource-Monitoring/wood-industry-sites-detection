"""Entry point of Module 1 (acquisition): fetch the image tiles for the polygons.

Start from the repository folder (OSGeo4W Shell):

    python -m woodsites.acquisition --dry-run          compare the plan with the scratch archive
    python -m woodsites.acquisition --dry-run --real   compare the plan with the real archive

--dry-run plans the tiles and compares them with the archive; nothing is
fetched or written except the log. Until step R9 only the dry run exists.

The order of one run: read the settings, set up the log, let the factory build
the parts, run the coordinator. main does nothing else.

Exit codes: 0 done; 1 the run stopped (polygon file or archive unusable, see
the log); 2 wrong options or settings (see the console).
"""

import argparse
import logging
import sys

from woodsites.acquisition.factory import create_coordinator
from woodsites.acquisition.file_image_store import ArchiveError
from woodsites.acquisition.logging_setup import configure_logging
from woodsites.acquisition.polygon_file import PolygonFileError
from woodsites.acquisition.settings import SettingsError, read_settings

logger = logging.getLogger(__name__)


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    """Read the options of the command line.

    Input:  argv - the options as a list of texts; None means those the
            program was started with.
    Output: an object with the fields dry_run and real (True or False).

    A wrong option ends the program with argparse's own message (code 2).
    """
    parser = argparse.ArgumentParser(
        prog="python -m woodsites.acquisition",
        description="Plan the image tiles for the polygons and compare them with the archive.")
    parser.add_argument("--dry-run", action="store_true",
                        help="plan and compare only; fetch and write nothing")
    parser.add_argument("--real", action="store_true",
                        help="use the real archive instead of the scratch archive")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run Module 1 once.

    Input:  argv - as for parse_arguments.
    Output: the exit code (0, 1 or 2, see the top of this file).
    """
    args = parse_arguments(argv)
    if not args.dry_run:
        print("Only the dry run exists so far (fetching is built in step R9). "
              "Start again with --dry-run.", file=sys.stderr)
        return 2
    try:
        settings = read_settings()
    except SettingsError as error:
        # The log file is named in the settings, so there is no log yet:
        # this is the one message that goes to the console only.
        print(error, file=sys.stderr)
        return 2
    configure_logging(settings.log_file, settings.log_overwrite)

    archive = settings.archive if args.real else settings.archive_scratch
    logger.info("start: dry run on the %s archive", "REAL" if args.real else "scratch")
    logger.info("polygon file: %s", settings.polygons_gpkg)
    logger.info("archive:      %s", archive)
    logger.info("map servers:  %d in the server table", len(settings.services))

    coordinator = create_coordinator(settings, real=args.real)
    try:
        coordinator.run(dry_run=True)
    except (PolygonFileError, ArchiveError) as error:
        # Log or raise, not both: here the error is handled, so it is logged.
        logger.error("run stopped: %s", error)
        return 1
    logger.info("done")
    return 0
