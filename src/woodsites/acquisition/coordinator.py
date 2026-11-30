"""Coordinator of Module 1 (acquisition) and the protocols it uses.

The coordinator controls the order of the steps: read polygons, plan tiles,
fetch, georeference, save. It only knows the protocols below, never the
concrete classes behind them (those are chosen by the factory).

A protocol is a written agreement. It lists what a part must offer: methods
with their inputs and outputs, and nothing else. The coordinator uses only the
agreement and does not know which version of the part it works with. A new
version is written next to the old one; the coordinator stays untouched.

When the program runs, a protocol does nothing. It is a description that
readers, tests and the type checker (mypy) can rely on.

The protocols live here, at the consumer, because only the coordinator uses
them (see docs/oop-roles.md, section 2). A part that exists only once (the
grid, the table of states) has no protocol.

How a class fits a protocol: it has the listed methods with the listed inputs
and outputs. It does not have to mention the protocol.

State of the build (R7): PolygonSource, ImageSource, ImageStore and the
coordinator with the trial run (dry run). The coordinator uses the image
source and ImageStore.save from R9 on, with the fetch loop.
"""

import logging
from typing import Protocol, runtime_checkable

from pathlib import Path

from woodsites.acquisition.domain import GeoTIFF, Polygon, RawImage, RunReport, Tile
from woodsites.acquisition.tile_plan import plan_tiles, summarise_plan

logger = logging.getLogger(__name__)


# "runtime_checkable" allows the question  isinstance(thing, PolygonSource)
# while the program runs. It only looks whether the listed functions are
# there, not whether they do the right thing.
@runtime_checkable
class PolygonSource(Protocol):
    """Anything that delivers the polygons that count.

    First version: PolygonFile in acquisition/polygon_file.py (the hand-drawn polygons).
    Possible other versions: official land-use layers, other polygon data.
    """

    def read_polygons(self) -> list[Polygon]:
        """Deliver all polygons that count.

        Input:  nothing. A source knows by itself where its polygons are.
        Output: list of Polygon (see domain.py: new_id, land, shape, and
                site_id where the source has one).

        A source checks its own data. What it hands over can be used without
        further checks; if it cannot deliver that, it stops with a message.
        """
        # The three dots are the whole body: an agreement only describes.
        ...


@runtime_checkable
class ImageSource(Protocol):
    """Anything that delivers the picture for a tile.

    First version: WmsClient in acquisition/wms_client.py (one per map server),
    behind ImageSourcePicker, which picks the server of the tile's state.
    Possible other versions: the COG files of Lower Saxony, another map service.
    """

    def fetch(self, tile: Tile) -> RawImage:
        """Deliver the picture of one tile.

        Input:  tile - a planned tile.
        Output: the RawImage: decoded, of the right size, with where it came from.

        A source checks the answer itself. If it cannot deliver a usable
        picture, it raises an error; it never hands over a half picture.
        """
        ...


@runtime_checkable
class ImageStore(Protocol):
    """Anything that keeps the fetched tiles and knows which ones it has.

    First version: FileImageStore in acquisition/file_image_store.py (GeoTIFF
    files and manifest.csv). Possible other version: a database.
    """

    def stored_tiles(self) -> dict[str, str]:
        """Say which tiles are stored.

        Input:  nothing. A store knows by itself where its tiles are.
        Output: dictionary tile id -> state, for every stored tile.

        If the store cannot be reached, it raises an error. It never answers
        "nothing stored" in that case: every tile would then be fetched again.
        """
        ...

    def save(self, geotiff: GeoTIFF) -> Path:
        """Store one tile.

        Input:  geotiff - the picture with its georeference (from to_geotiff).
        Output: where it was stored.

        A store never overwrites a tile it has, and never keeps half a tile:
        if saving fails, the tile counts as not stored.
        """
        ...


class ImageAcquisitionCoordinator:
    """Controls the order of the steps of one run of Module 1.

    It knows only the agreements above, never the classes behind them: the
    factory (acquisition/factory.py) chooses those and hands them in.

    Use:  coordinator = ImageAcquisitionCoordinator(polygon_source, image_store)
          report = coordinator.run(dry_run=True)
    """

    def __init__(self, polygon_source: PolygonSource, image_store: ImageStore) -> None:
        """Remember the parts. Nothing is read yet."""
        self.polygon_source = polygon_source
        self.image_store = image_store

    def run(self, dry_run: bool) -> RunReport:
        """One run: plan the tiles and compare them with the store.

        Input:  dry_run - True: plan and compare only, fetch nothing.
        Output: the RunReport. The same numbers are written to the log.

        Errors of the parts (polygon file, archive) are not caught here: they
        stop the run before anything is written, and the entry point reports them.
        """
        if not dry_run:
            raise NotImplementedError("fetching is built in step R9; use the dry run")
        polygons = self.polygon_source.read_polygons()
        plan = plan_tiles(polygons)
        stored = self.image_store.stored_tiles()

        report = summarise_plan(polygons, plan, stored)
        log_summary(report)
        logger.info("dry run: nothing fetched")
        return report


def log_summary(report: RunReport) -> None:
    """Write the result of the planning into the log, for people.

    Input:  report - the RunReport of the run.
    Output: nothing.

    Logging the run summary is the coordinator's job (docs/oop-roles.md §3),
    so this stays in the coordinator's file; the counting is done by
    summarise_plan in tile_plan.py.
    """
    logger.info("%d polygons at %d sites -> %d tiles planned",
                report.polygons, report.sites, report.planned)
    for land, planned in report.planned_per_state.items():
        missing = report.to_fetch_per_state[land]
        logger.info("  %-24s %5d planned %5d stored %5d to fetch",
                    land, planned, planned - missing, missing)
    logger.info("store: %d tiles, %d of them planned; %d to fetch",
                report.stored_total, report.already_stored, len(report.to_fetch))
    # One line per mismatch: each one needs a person to look at it.
    for mismatch in report.state_mismatches:
        logger.warning("%s: planned for %s, stored as %s (kept, not fetched again)",
                       mismatch.tile_id, mismatch.planned, mismatch.stored)
    if report.stored_not_planned:
        logger.info("%d stored tiles are no longer planned (kept; ids in the log file)",
                    len(report.stored_not_planned))
        logger.debug("no longer planned: %s", ", ".join(report.stored_not_planned))
