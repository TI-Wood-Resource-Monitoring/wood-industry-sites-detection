# Unit tests for src/woodsites/acquisition/coordinator.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# The coordinator only knows the agreements (protocols). So it is tested with
# stand-ins: a polygon source and an image store invented here, a few lines
# each, without any file. The log is checked with pytest's caplog.

import logging
from pathlib import Path

import pytest
from osgeo import ogr

from woodsites.acquisition import coordinator, grid, polygon_file
from woodsites.acquisition.coordinator import ImageAcquisitionCoordinator
from woodsites.acquisition.domain import Polygon, StateMismatch
from woodsites.acquisition.settings import WmsService
from woodsites.acquisition.wms_client import ImageSourcePicker, WmsClient


# --- stand-ins ---------------------------------------------------------------------

class StandInPolygons:
    """An invented polygon source: no file, the polygons are handed in by the test."""

    def __init__(self, invented_polygons):
        self.invented_polygons = invented_polygons
        self.calls = 0

    def read_polygons(self):
        self.calls += 1
        return self.invented_polygons


class StandInStore:
    """An invented image store: the stored tiles are handed in by the test."""

    def __init__(self, stored):
        self.stored = stored
        self.saved = []

    def stored_tiles(self):
        return dict(self.stored)

    def save(self, geotiff):
        self.saved.append(geotiff)
        return f"saved {geotiff}"


class NotASource:
    """Something that offers neither read_polygons nor stored_tiles."""


def square(minx, miny, size=100):
    """An invented polygon shape: a square with this lower-left corner."""
    return ogr.CreateGeometryFromWkt(
        f"POLYGON(({minx} {miny},{minx + size} {miny},{minx + size} {miny + size},"
        f"{minx} {miny + size},{minx} {miny}))")


# Two invented polygons of two sites, far apart, each inside one chip only:
# chip (10, 20) covers 6144.0-6963.2 m east, 12288.0-13107.2 m north, and only
# this chip covers 6400-6500 / 12600-12700 m. Its tiles: columns 15-17, rows 30-32.
POLYGONS = [
    Polygon(new_id="S9001_L01", site_id="S9001", land="Hessen", shape=square(6400, 12600)),
    Polygon(new_id="S9001_L02", site_id="S9001", land="Hessen", shape=square(6420, 12620, 10)),
]
PLANNED = [grid.tile_id(a, b) for a in (15, 16, 17) for b in (30, 31, 32)]   # 9 tiles


def run(stored, polygons=POLYGONS):
    """Run the coordinator once with the stand-ins; give back the report."""
    return ImageAcquisitionCoordinator(StandInPolygons(polygons), StandInStore(stored)).run(dry_run=True)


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
    assert isinstance(StandInStore({}), coordinator.ImageStore)


def test_something_else_does_not_fit():
    assert not isinstance(NotASource(), coordinator.PolygonSource)
    assert not isinstance(NotASource(), coordinator.ImageStore)
    assert not isinstance(NotASource(), coordinator.ImageSource)


# --- the dry run -----------------------------------------------------------------

def test_empty_store_everything_to_fetch():
    report = run(stored={})
    assert report.polygons == 2
    assert report.sites == 1
    assert report.planned == 9
    assert report.planned_per_state == {"Hessen": 9}
    assert report.already_stored == 0
    assert sorted(report.to_fetch) == sorted(PLANNED)


def test_full_store_nothing_to_fetch():
    """The expected result of check B: everything planned is stored."""
    report = run(stored={tile_id: "Hessen" for tile_id in PLANNED})
    assert report.already_stored == 9
    assert report.to_fetch == ()
    assert report.state_mismatches == ()
    assert report.stored_not_planned == ()


def test_mismatch_and_not_planned_are_reported():
    stored = {tile_id: "Hessen" for tile_id in PLANNED}
    stored[PLANNED[0]] = "Bayern"
    stored[grid.tile_id(99, 99)] = "Hessen"
    report = run(stored)
    assert report.to_fetch == ()
    assert report.state_mismatches == (StateMismatch(PLANNED[0], planned="Hessen", stored="Bayern"),)
    assert report.stored_not_planned == (grid.tile_id(99, 99),)


def test_dry_run_saves_nothing():
    store = StandInStore({})
    ImageAcquisitionCoordinator(StandInPolygons(POLYGONS), store).run(dry_run=True)
    assert store.saved == []


def test_polygons_are_read_once():
    source = StandInPolygons(POLYGONS)
    ImageAcquisitionCoordinator(source, StandInStore({})).run(dry_run=True)
    assert source.calls == 1


def test_fetching_is_not_built_yet():
    with pytest.raises(NotImplementedError):
        ImageAcquisitionCoordinator(StandInPolygons(POLYGONS), StandInStore({})).run(dry_run=False)


def test_errors_of_the_parts_are_not_caught():
    """An unusable store stops the run; the entry point reports it (log or raise, not both)."""
    class BrokenStore:
        def stored_tiles(self):
            raise RuntimeError("archive gone")
    with pytest.raises(RuntimeError):
        ImageAcquisitionCoordinator(StandInPolygons(POLYGONS), BrokenStore()).run(dry_run=True)


# --- the log ---------------------------------------------------------------------

def test_summary_in_the_log(caplog):
    caplog.set_level(logging.DEBUG)
    stored = {tile_id: "Hessen" for tile_id in PLANNED[:4]}
    run(stored)
    text = caplog.text
    assert "2 polygons at 1 sites -> 9 tiles planned" in text
    assert "Hessen                       9 planned     4 stored     5 to fetch" in text
    assert "store: 4 tiles, 4 of them planned; 5 to fetch" in text
    assert "dry run: nothing fetched" in text


def test_one_warning_per_mismatch(caplog):
    stored = {tile_id: "Hessen" for tile_id in PLANNED}
    stored[PLANNED[0]] = "Bayern"
    stored[PLANNED[1]] = "Bayern"
    run(stored)
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert f"{PLANNED[0]}: planned for Hessen, stored as Bayern" in warnings[0].getMessage()


def test_tiles_no_longer_planned_count_at_info_ids_at_debug(caplog):
    caplog.set_level(logging.DEBUG)
    stored = {tile_id: "Hessen" for tile_id in PLANNED}
    stored[grid.tile_id(99, 99)] = "Hessen"
    run(stored)
    info = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    debug = [r.getMessage() for r in caplog.records if r.levelno == logging.DEBUG]
    assert any("1 stored tiles are no longer planned" in m for m in info)
    assert any(grid.tile_id(99, 99) in m for m in debug)
    assert not any(grid.tile_id(99, 99) in m for m in info)
