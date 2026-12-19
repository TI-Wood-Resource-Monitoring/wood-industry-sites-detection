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

Errors are part of the agreements too: each part raises an error of its own
family (PolygonSourceError, ImageSourceError, ImageStoreError in shared_types.py).
The coordinator handles and logs them; it never needs a concrete error class.
"""

import dataclasses
import logging
from pathlib import Path
from typing import Protocol, runtime_checkable

from woodsites.acquisition.shared_types import (GeoTIFF, ImageSourceError, ImageStoreError, Polygon,
                                          PolygonSourceError, RawImage, RunReport, TileFailure,
                                          Tile)
from woodsites.acquisition.georeference import to_geotiff
from woodsites.acquisition.tile_plan import plan_tiles, summarise_plan, tiles_for_this_run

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
        Output: list of Polygon (see shared_types.py: new_id, land, shape, and
                site_id where the source has one).

        A source checks its own data. What it hands over can be used without
        further checks; if it cannot deliver that, it raises a PolygonSourceError.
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
        picture, it raises an ImageSourceError; it never hands over a half picture.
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

        If the store cannot be reached, it raises an ImageStoreError. It never
        answers "nothing stored" in that case: every tile would then be fetched again.
        """
        ...

    def save(self, geotiff: GeoTIFF) -> Path:
        """Store one tile.

        Input:  geotiff - the picture with its georeference (from to_geotiff).
        Output: where it was stored.

        A store never overwrites a tile it has, and never keeps half a tile:
        if saving fails, it raises an ImageStoreError and the tile counts as
        not stored.
        """
        ...


class ImageAcquisitionCoordinator:
    """Controls the order of the steps of one run of Module 1.

    It knows only the agreements above, never the classes behind them: the
    factory (acquisition/factory.py) chooses those and hands them in.

    Use:  coordinator = ImageAcquisitionCoordinator(polygon_source, image_source,
                                                    image_store, max_failed_in_a_row=3)
          report = coordinator.run(dry_run=False, limit=10, only="Hessen")
    """

    def __init__(self, polygon_source: PolygonSource, image_source: ImageSource,
                 image_store: ImageStore, max_failed_in_a_row: int) -> None:
        """Remember the parts and when to give up a state. Nothing is read yet."""
        self.polygon_source = polygon_source
        self.image_source = image_source
        self.image_store = image_store
        self.max_failed_in_a_row = max_failed_in_a_row

    def run(self, dry_run: bool, limit: int | None = None, only: str | None = None) -> RunReport:
        """One run: plan, compare with the store and, unless dry_run, fetch what is missing.

        Input:  dry_run - True: plan and compare only, fetch nothing. The log says
                          how many tiles the same run would fetch.
                limit   - at most this many tiles are fetched; None: no limit.
                only    - fetch only the tiles of this state; None: all states.
        Output: the RunReport. The same facts are written to the log.

        A tile that cannot be fetched is logged and counted, and the run goes on.
        If the polygons cannot be read or the store cannot be used, the run
        stops; the report says why (RunReport.stopped). Tiles saved until then
        are kept.
        """
        # ⓪ plan once, and compare with what is stored
        try:
            polygons = self.polygon_source.read_polygons()
            plan = plan_tiles(polygons)
            stored = self.image_store.stored_tiles() #tiles which are already stored
        except (PolygonSourceError, ImageStoreError) as error:
            logger.error("run stopped: %s", error)
            return RunReport.stopped_early(str(error))
        report = summarise_plan(polygons, plan, stored)
        log_summary(report)
        tiles = tiles_for_this_run(plan, report.to_fetch, only)
        if dry_run:
            logger.info("dry run: nothing fetched; without --dry-run this command would fetch "
                        "%d tiles%s", len(tiles) if limit is None else min(len(tiles), limit),
                        f" of {only}" if only else "")
            return report

        logger.info("fetching %d tiles%s%s", len(tiles),
                    f" of {only}" if only else "", f", at most {limit}" if limit is not None else "")
        fetched: list[str] = []
        failed: list[TileFailure] = []
        skipped: list[str] = []
        stopped = ""
        failed_in_a_row: dict[str, int] = {}
        for number, tile in enumerate(tiles, start=1):
            if limit is not None and len(fetched) >= limit:
                break
            # A state that failed too often in a row is not asked again in this run.
            if failed_in_a_row.get(tile.land, 0) >= self.max_failed_in_a_row:
                skipped.append(tile.tile_id)
                continue
            # ① fetch
            try:
                raw = self.image_source.fetch(tile)
            except ImageSourceError as error:
                failed.append(TileFailure(tile_id=tile.tile_id, land=tile.land, reason=str(error)))
                logger.error("[%d/%d] %s failed: %s", number, len(tiles), tile.tile_id, error)
                failed_in_a_row[tile.land] = failed_in_a_row.get(tile.land, 0) + 1
                if failed_in_a_row[tile.land] == self.max_failed_in_a_row:
                    logger.warning("%s: %d tiles failed in a row; its other tiles are skipped "
                                   "in this run", tile.land, self.max_failed_in_a_row)
                continue
            # ② georeference, ③ save
            try:
                self.image_store.save(to_geotiff(raw))
            except ImageStoreError as error:
                stopped = str(error)
                logger.error("run stopped: %s", error)
                break
            failed_in_a_row[tile.land] = 0
            fetched.append(tile.tile_id)
            logger.info("[%d/%d] %s %s fetched (%.1f s)", number, len(tiles), tile.tile_id,
                        tile.land, raw.seconds)

        report = dataclasses.replace(report, fetched=tuple(fetched), failed=tuple(failed),
                                     skipped=tuple(skipped), stopped=stopped)
        log_result(report, not_tried=len(tiles) - len(fetched) - len(failed) - len(skipped))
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


def log_result(report: RunReport, not_tried: int) -> None:
    """Write the result of the fetch into the log, for people.

    Input:  report    - the RunReport after the fetch.
            not_tried - tiles of this run not asked for (limit reached or run stopped).
    """
    logger.info("result: %d fetched, %d failed, %d skipped (state given up), %d not tried",
                len(report.fetched), len(report.failed), len(report.skipped), not_tried)
    if report.failed:
        states = sorted({failure.land for failure in report.failed})
        logger.info("failed tiles in: %s (reasons above); start the same command again "
                    "later to fetch them", ", ".join(states))
