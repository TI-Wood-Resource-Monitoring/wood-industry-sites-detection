# Unit tests for src/woodsites/acquisition/coordinator.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# The coordinator only knows the agreements (protocols). So it is tested with
# stand-ins: a polygon source, an image source and an image store invented
# here, a few lines each, without any file or server. The log is checked with
# pytest's caplog.

import logging
from pathlib import Path

import numpy as np
import pytest
from osgeo import ogr

from woodsites.acquisition import coordinator, grid, polygon_file
from woodsites.acquisition.coordinator import ImageAcquisitionCoordinator
from woodsites.acquisition.shared_types import (ImageSourceError, ImageStoreError, Polygon,
                                          PolygonSourceError, RawImage, StateMismatch)
from woodsites.acquisition.settings import WmsService
from woodsites.acquisition.wms_client import ImageSourcePicker, WmsClient


# --- stand-ins ---------------------------------------------------------------------

class StandInPolygons:
    """An invented polygon source: no file, the polygons are handed in by the test."""

    def __init__(self, invented_polygons, error=None):
        self.invented_polygons = invented_polygons
        self.error = error
        self.calls = 0

    def read_polygons(self):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.invented_polygons


class StandInImages:
    """An invented image source: a small grey picture per tile; the tiles in
    `failing` raise an ImageSourceError."""

    def __init__(self, failing=()):
        self.failing = set(failing)
        self.asked = []

    def fetch(self, tile):
        self.asked.append(tile.tile_id)
        if tile.tile_id in self.failing:
            raise ImageSourceError(f"{tile.land}, {tile.tile_id}: server said no")
        return RawImage(tile=tile, rgb=np.full((3, 4, 4), 120, dtype=np.uint8), source_kind="WMS",
                        address="https://wms.example.org/a", layer="a_rgb", version="1.3.0",
                        image_format="image/jpeg", requests=1,
                        fetched_utc="2026-11-30T10:15:00Z", seconds=1.5)


class StandInStore:
    """An invented image store: the stored tiles are handed in by the test; saving
    records the tile, or raises an ImageStoreError from the n-th save on."""

    def __init__(self, stored, broken_from=None, error=None):
        self.stored = stored
        self.saved = []
        self.broken_from = broken_from
        self.error = error

    def stored_tiles(self):
        if self.error is not None:
            raise self.error
        return dict(self.stored)

    def save(self, geotiff):
        if self.broken_from is not None and len(self.saved) + 1 >= self.broken_from:
            raise ImageStoreError("archive folder not found")
        self.saved.append(geotiff.raw.tile.tile_id)
        return Path(f"{geotiff.raw.tile.tile_id}.tif")


class NotASource:
    """Something that offers none of the listed methods."""


def square(minx, miny, size=100):
    """An invented polygon shape: a square with this lower-left corner."""
    return ogr.CreateGeometryFromWkt(
        f"POLYGON(({minx} {miny},{minx + size} {miny},{minx + size} {miny + size},"
        f"{minx} {miny + size},{minx} {miny}))")


# Two invented polygons of one site, each inside one chip only: chip (10, 20)
# covers 6144.0-6963.2 m east, 12288.0-13107.2 m north, and only this chip covers
# 6400-6500 / 12600-12700 m. Its tiles: columns 15-17, rows 30-32.
POLYGONS = [
    Polygon(new_id="S9001_L01", site_id="S9001", land="Hessen", shape=square(6400, 12600)),
    Polygon(new_id="S9001_L02", site_id="S9001", land="Hessen", shape=square(6420, 12620, 10)),
]
PLANNED = [grid.tile_id(a, b) for a in (15, 16, 17) for b in (30, 31, 32)]   # 9 tiles
# The same place shifted 125 chips east and planned for Bayern: 9 more tiles. 125 chips
# = 76 800 m = exactly 192 tiles, so chips and tiles line up there as at chip column 10.
POLYGONS_TWO_STATES = POLYGONS + [
    Polygon(new_id="S9002_L01", site_id="S9002", land="Bayern", shape=square(6400 + 76800, 12600)),
]


def make(polygons=POLYGONS, stored=None, images=None, store=None, max_failed=3):
    """A coordinator with stand-ins; give back (coordinator, images, store)."""
    images = images or StandInImages()
    store = store or StandInStore(stored or {})
    return ImageAcquisitionCoordinator(StandInPolygons(polygons), images, store,
                                       max_failed_in_a_row=max_failed), images, store


# --- the agreements --------------------------------------------------------------

def test_polygon_file_fits_polygon_source():
    """The class for the hand-drawn polygons offers what PolygonSource lists."""
    assert isinstance(polygon_file.PolygonFile(Path("any_file.gpkg")), coordinator.PolygonSource)


def test_wms_client_fits_image_source():
    """The map-server client and the picker offer what ImageSource lists (nothing is sent)."""
    service = WmsService(land="Hessen", url="https://wms.example.org/a", layer="a_rgb",
                         wms_version="1.3.0", info_layer="")
    client = WmsClient(service, "Example project", timeout_s=10, retries=0)
    assert isinstance(client, coordinator.ImageSource)
    assert isinstance(ImageSourcePicker({"Hessen": client}), coordinator.ImageSource)


def test_stand_ins_fit_the_agreements():
    assert isinstance(StandInPolygons([]), coordinator.PolygonSource)
    assert isinstance(StandInImages(), coordinator.ImageSource)
    assert isinstance(StandInStore({}), coordinator.ImageStore)


def test_something_else_does_not_fit():
    assert not isinstance(NotASource(), coordinator.PolygonSource)
    assert not isinstance(NotASource(), coordinator.ImageStore)
    assert not isinstance(NotASource(), coordinator.ImageSource)


# --- the dry run -----------------------------------------------------------------

def test_empty_store_everything_to_fetch():
    report = make(stored={})[0].run(dry_run=True)
    assert report.polygons == 2
    assert report.sites == 1
    assert report.planned == 9
    assert report.planned_per_state == {"Hessen": 9}
    assert report.already_stored == 0
    assert sorted(report.to_fetch) == sorted(PLANNED)


def test_full_store_nothing_to_fetch():
    """The expected result of check B: everything planned is stored."""
    report = make(stored={tile_id: "Hessen" for tile_id in PLANNED})[0].run(dry_run=True)
    assert report.already_stored == 9
    assert report.to_fetch == ()
    assert report.state_mismatches == ()
    assert report.stored_not_planned == ()


def test_mismatch_and_not_planned_are_reported():
    stored = {tile_id: "Hessen" for tile_id in PLANNED}
    stored[PLANNED[0]] = "Bayern"
    stored[grid.tile_id(99, 99)] = "Hessen"
    report = make(stored=stored)[0].run(dry_run=True)
    assert report.to_fetch == ()
    assert report.state_mismatches == (StateMismatch(PLANNED[0], planned="Hessen", stored="Bayern"),)
    assert report.stored_not_planned == (grid.tile_id(99, 99),)


@pytest.mark.parametrize("options, expected", [
    ({}, "would fetch 18 tiles"),
    ({"only": "Hessen"}, "would fetch 9 tiles of Hessen"),
    ({"limit": 2}, "would fetch 2 tiles"),
    ({"only": "Hessen", "limit": 100}, "would fetch 9 tiles of Hessen"),
])
def test_dry_run_says_what_the_same_command_would_fetch(caplog, options, expected):
    caplog.set_level(logging.INFO)
    coordinator_, images, store = make(polygons=POLYGONS_TWO_STATES)
    report = coordinator_.run(dry_run=True, **options)
    assert caplog.messages[-1].endswith(expected)
    assert len(report.to_fetch) == 18                      # the report always covers all states
    assert images.asked == [] and store.saved == []


def test_dry_run_fetches_and_saves_nothing():
    coordinator_, images, store = make(stored={})
    report = coordinator_.run(dry_run=True)
    assert images.asked == []
    assert store.saved == []
    assert (report.fetched, report.failed, report.skipped, report.stopped) == ((), (), (), "")


def test_polygons_are_read_once():
    source = StandInPolygons(POLYGONS)
    ImageAcquisitionCoordinator(source, StandInImages(), StandInStore({}), 3).run(dry_run=True)
    assert source.calls == 1


# --- the fetch -------------------------------------------------------------------

def test_every_missing_tile_is_fetched_and_saved_in_order():
    stored = {PLANNED[0]: "Hessen"}
    coordinator_, images, store = make(stored=stored)
    report = coordinator_.run(dry_run=False)
    assert images.asked == sorted(PLANNED[1:])
    assert store.saved == sorted(PLANNED[1:])
    assert report.fetched == tuple(sorted(PLANNED[1:]))
    assert (report.failed, report.skipped, report.stopped) == ((), (), "")


def test_a_failed_tile_is_counted_and_the_next_one_fetched(caplog):
    failing = sorted(PLANNED)[2]
    coordinator_, images, store = make(images=StandInImages(failing=[failing]))
    report = coordinator_.run(dry_run=False)
    assert len(report.fetched) == 8
    assert [f.tile_id for f in report.failed] == [failing]
    assert report.failed[0].reason == f"Hessen, {failing}: server said no"
    assert failing not in store.saved
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert errors == [f"[3/9] {failing} failed: Hessen, {failing}: server said no"]


def test_a_state_is_given_up_after_failures_in_a_row():
    """3 failures in a row: the rest of the state is skipped; the other state goes on."""
    plan_hessen = sorted(PLANNED)
    images = StandInImages(failing=plan_hessen[:3])
    coordinator_, images, store = make(polygons=POLYGONS_TWO_STATES, images=images)
    report = coordinator_.run(dry_run=False)
    assert [f.tile_id for f in report.failed] == plan_hessen[:3]
    assert report.skipped == tuple(plan_hessen[3:])
    assert len(report.fetched) == 9                      # all of Bayern
    assert not any(tile_id in images.asked for tile_id in plan_hessen[3:])


def test_a_success_resets_the_count():
    plan_hessen = sorted(PLANNED)
    failing = [plan_hessen[0], plan_hessen[1], plan_hessen[3], plan_hessen[4]]
    report = make(images=StandInImages(failing=failing))[0].run(dry_run=False)
    assert len(report.failed) == 4
    assert report.skipped == ()


def test_limit():
    coordinator_, images, store = make()
    report = coordinator_.run(dry_run=False, limit=2)
    assert store.saved == sorted(PLANNED)[:2]
    assert len(images.asked) == 2
    assert report.fetched == tuple(sorted(PLANNED)[:2])


def test_limit_counts_fetched_tiles_not_failed_ones():
    failing = sorted(PLANNED)[0]
    report = make(images=StandInImages(failing=[failing]))[0].run(dry_run=False, limit=2)
    assert len(report.fetched) == 2
    assert len(report.failed) == 1


def test_only_one_state():
    coordinator_, images, store = make(polygons=POLYGONS_TWO_STATES)
    report = coordinator_.run(dry_run=False, only="Hessen")
    assert store.saved == sorted(PLANNED)
    assert report.fetched == tuple(sorted(PLANNED))


def test_store_error_stops_the_run_and_keeps_what_was_saved(caplog):
    store = StandInStore({}, broken_from=4)
    coordinator_, images, store = make(store=store)
    report = coordinator_.run(dry_run=False)
    assert store.saved == sorted(PLANNED)[:3]
    assert report.fetched == tuple(sorted(PLANNED)[:3])
    assert report.stopped == "archive folder not found"
    assert len(images.asked) == 4                         # the 4th was fetched, not saved
    assert "run stopped: archive folder not found" in caplog.text


def test_polygon_error_stops_before_anything_is_fetched(caplog):
    source = StandInPolygons(POLYGONS, error=PolygonSourceError("polygon file not found: x.gpkg"))
    images = StandInImages()
    report = ImageAcquisitionCoordinator(source, images, StandInStore({}), 3).run(dry_run=False)
    assert report.stopped == "polygon file not found: x.gpkg"
    assert images.asked == []
    assert "run stopped: polygon file not found" in caplog.text


def test_store_unreachable_at_the_start_stops_the_dry_run_too():
    store = StandInStore({}, error=ImageStoreError("archive folder not found: y"))
    report = make(store=store)[0].run(dry_run=True)
    assert report.stopped == "archive folder not found: y"
    assert report.planned == 0


def test_a_bug_is_not_counted_as_a_failed_tile():
    """Only the agreed error families are handled; anything else stops with Python's report."""
    class BuggySource:
        def fetch(self, tile):
            raise TypeError("a bug")
    coordinator_ = ImageAcquisitionCoordinator(StandInPolygons(POLYGONS), BuggySource(),
                                               StandInStore({}), 3)
    with pytest.raises(TypeError):
        coordinator_.run(dry_run=False)


# --- the log ---------------------------------------------------------------------

def test_summary_in_the_log(caplog):
    caplog.set_level(logging.DEBUG)
    make(stored={tile_id: "Hessen" for tile_id in PLANNED[:4]})[0].run(dry_run=True)
    text = caplog.text
    assert "2 polygons at 1 sites -> 9 tiles planned" in text
    assert "Hessen                       9 planned     4 stored     5 to fetch" in text
    assert "store: 4 tiles, 4 of them planned; 5 to fetch" in text
    assert "dry run: nothing fetched" in text


def test_one_warning_per_mismatch(caplog):
    stored = {tile_id: "Hessen" for tile_id in PLANNED}
    stored[PLANNED[0]] = "Bayern"
    stored[PLANNED[1]] = "Bayern"
    make(stored=stored)[0].run(dry_run=True)
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert f"{PLANNED[0]}: planned for Hessen, stored as Bayern" in warnings[0].getMessage()


def test_tiles_no_longer_planned_count_at_info_ids_at_debug(caplog):
    caplog.set_level(logging.DEBUG)
    stored = {tile_id: "Hessen" for tile_id in PLANNED}
    stored[grid.tile_id(99, 99)] = "Hessen"
    make(stored=stored)[0].run(dry_run=True)
    info = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    debug = [r.getMessage() for r in caplog.records if r.levelno == logging.DEBUG]
    assert any("1 stored tiles are no longer planned" in m for m in info)
    assert any(grid.tile_id(99, 99) in m for m in debug)
    assert not any(grid.tile_id(99, 99) in m for m in info)


def test_fetch_log_lines(caplog):
    caplog.set_level(logging.INFO)
    make()[0].run(dry_run=False, limit=1)
    text = caplog.text
    assert "fetching 9 tiles, at most 1" in text
    assert f"[1/9] {sorted(PLANNED)[0]} Hessen fetched (1.5 s)" in text
    assert "result: 1 fetched, 0 failed, 0 skipped (state given up), 8 not tried" in text
