# Unit tests for src/woodsites/acquisition/factory.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# The settings are invented and their paths do not exist: building the parts
# must open nothing.

from pathlib import Path

from woodsites.acquisition.coordinator import ImageAcquisitionCoordinator
from woodsites.acquisition.factory import chosen_archive, create_coordinator
from woodsites.acquisition.file_image_store import FileImageStore
from woodsites.acquisition.polygon_file import PolygonFile
from woodsites.acquisition.settings import Settings

SETTINGS = Settings(
    polygons_gpkg=Path("not_there/polygons.gpkg"),
    archive=Path("not_there/real_archive"),
    archive_scratch=Path("not_there/scratch_archive"),
    services={},
    user_agent="Example project",
    log_file=Path("not_there/acquisition.log"),
    log_overwrite=False,
    wms_timeout_s=120.0,
    wms_retries=4,
)


def test_parts_are_built_from_the_settings():
    coordinator = create_coordinator(SETTINGS, real=False)
    assert isinstance(coordinator, ImageAcquisitionCoordinator)
    assert isinstance(coordinator.polygon_source, PolygonFile)
    assert coordinator.polygon_source.gpkg_path == Path("not_there/polygons.gpkg")
    assert isinstance(coordinator.image_store, FileImageStore)


def test_scratch_archive_is_the_default():
    store = create_coordinator(SETTINGS, real=False).image_store
    assert isinstance(store, FileImageStore)
    assert store.archive == Path("not_there/scratch_archive")


def test_real_archive_only_when_asked():
    store = create_coordinator(SETTINGS, real=True).image_store
    assert isinstance(store, FileImageStore)
    assert store.archive == Path("not_there/real_archive")


def test_chosen_archive():
    """The one place that decides which archive a run works with."""
    assert chosen_archive(SETTINGS, real=False) == Path("not_there/scratch_archive")
    assert chosen_archive(SETTINGS, real=True) == Path("not_there/real_archive")
