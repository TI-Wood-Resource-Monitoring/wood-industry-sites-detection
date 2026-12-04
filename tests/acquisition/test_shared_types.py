# Unit tests for src/woodsites/acquisition/shared_types.py.
#
# Run all unit tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".

import dataclasses

import numpy as np
import pytest
from osgeo import ogr

from woodsites.acquisition.shared_types import (ImageSourceError, ImageStoreError, Polygon,
                                          PolygonSourceError, RawImage, RunReport,
                                          StateMismatch, Tile, TileFailure)
from woodsites.acquisition.file_image_store import ArchiveError
from woodsites.acquisition.polygon_file import PolygonFileError
from woodsites.acquisition.wms_client import WmsError


def test_tile_id_comes_from_the_grid():
    """A tile's id is worked out from its column and row (lower-left corner in metres)."""
    tile = Tile(a=1000, b=14000, land="Hessen", site_ids=("S9001",))
    assert tile.tile_id == "f01_E0400000_N5600000"


def test_tile_bounds_are_400_m():
    """A tile covers 400 m x 400 m from its lower-left corner."""
    tile = Tile(a=1000, b=14000, land="Hessen", site_ids=())
    assert tile.bounds == (400000, 5600000, 400400, 5600400)


def test_tile_cannot_be_changed():
    """A planned tile is frozen: changing a field stops with an error."""
    tile = Tile(a=1, b=2, land="Hessen", site_ids=())
    with pytest.raises(dataclasses.FrozenInstanceError):
        tile.land = "Bayern"  # type: ignore[misc]


def test_tiles_with_the_same_values_are_equal():
    """Two tiles with the same values count as the same tile (used in the tests of the plan)."""
    assert Tile(a=1, b=2, land="Hessen", site_ids=("S1",)) == Tile(a=1, b=2, land="Hessen", site_ids=("S1",))
    assert Tile(a=1, b=2, land="Hessen", site_ids=()) != Tile(a=1, b=2, land="Bayern", site_ids=())


def test_report_and_mismatch_cannot_be_changed():
    """The result of a run is frozen as well."""
    mismatch = StateMismatch(tile_id="f01_E0000400_N0000800", planned="Hessen", stored="Bayern")
    report = RunReport(polygons=1, sites=1, planned=1, planned_per_state={"Hessen": 1},
                       stored_total=1, already_stored=1, to_fetch=(),
                       to_fetch_per_state={"Hessen": 0}, state_mismatches=(mismatch,),
                       stored_not_planned=())
    with pytest.raises(dataclasses.FrozenInstanceError):
        mismatch.stored = "Hessen"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        report.planned = 2  # type: ignore[misc]


def test_raw_image_cannot_be_changed():
    """A fetched picture is frozen too; its pixels are made read-only by the source."""
    picture = RawImage(tile=Tile(a=1, b=2, land="Hessen", site_ids=()),
                       rgb=np.zeros((3, 4, 4), dtype=np.uint8), source_kind="WMS",
                       address="https://wms.example.org/a", layer="a_rgb", version="1.3.0",
                       image_format="image/jpeg", requests=1,
                       fetched_utc="2026-11-30T10:15:00Z", seconds=1.5)
    with pytest.raises(dataclasses.FrozenInstanceError):
        picture.layer = "other"  # type: ignore[misc]


def test_polygon_site_is_optional():
    """A polygon without a site gets the empty text as its site."""
    shape = ogr.CreateGeometryFromWkt("POLYGON((0 0,1 0,1 1,0 0))")
    polygon = Polygon(new_id="X1", land="Hessen", shape=shape)
    assert polygon.site_id == ""


def test_fetch_results_are_empty_until_a_fetch():
    """A report made by the planning alone has no fetched, failed or skipped tiles."""
    report = RunReport(polygons=1, sites=1, planned=1, planned_per_state={"Hessen": 1},
                       stored_total=0, already_stored=0, to_fetch=("f01_E0000000_N0000000",),
                       to_fetch_per_state={"Hessen": 1}, state_mismatches=(),
                       stored_not_planned=())
    assert (report.fetched, report.failed, report.skipped, report.stopped) == ((), (), (), "")


def test_report_of_a_run_that_stopped_early():
    report = RunReport.stopped_early("archive folder not found")
    assert report.stopped == "archive folder not found"
    assert (report.planned, report.to_fetch, report.fetched) == (0, (), ())


def test_tile_failure_cannot_be_changed():
    failure = TileFailure(tile_id="f01_E0000000_N0000000", land="Hessen", reason="timeout")
    with pytest.raises(dataclasses.FrozenInstanceError):
        failure.reason = "other"  # type: ignore[misc]


def test_each_concrete_error_belongs_to_the_family_of_its_agreement():
    """The coordinator handles the families; the concrete classes only add their name."""
    assert issubclass(PolygonFileError, PolygonSourceError)
    assert issubclass(WmsError, ImageSourceError)
    assert issubclass(ArchiveError, ImageStoreError)
