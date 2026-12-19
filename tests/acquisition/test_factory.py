# Unit tests for src/woodsites/acquisition/factory.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# The settings are invented and their paths and addresses do not exist:
# building the parts must open nothing and send nothing.

import logging
from pathlib import Path

from woodsites.acquisition.coordinator import ImageAcquisitionCoordinator
from woodsites.acquisition.factory import create_coordinator
from woodsites.acquisition.file_image_store import FileImageStore
from woodsites.acquisition.polygon_file import PolygonFile
from woodsites.acquisition.settings import Settings, WmsService
from woodsites.acquisition.wms_client import ImageSourcePicker, WmsClient

SERVICES = {
    land: WmsService(land=land, url=f"https://wms.example.org/{code}", layer=f"{code}_rgb",
                     wms_version="1.3.0", info_layer="")
    for land, code in (("Hessen", "he"), ("Bayern", "by"))
}

SETTINGS = Settings(
    polygons_gpkg=Path("not_there/polygons.gpkg"),
    archive=Path("not_there/real_archive"),
    archive_scratch=Path("not_there/scratch_archive"),
    services=SERVICES,
    user_agent="Example project",
    log_file=Path("not_there/acquisition.log"),
    log_overwrite=False,
    wms_timeout_s=120.0,
    wms_retries=4,
    wms_pause_s=0.3,
    wms_max_failed_in_a_row=3,
    archive_wait_for_drive_min=30.0,
)


def test_parts_are_built_from_the_settings():
    coordinator = create_coordinator(SETTINGS, real=False)
    assert isinstance(coordinator, ImageAcquisitionCoordinator)
    assert isinstance(coordinator.polygon_source, PolygonFile)
    assert coordinator.polygon_source.gpkg_path == Path("not_there/polygons.gpkg")
    assert isinstance(coordinator.image_store, FileImageStore)
    assert coordinator.max_failed_in_a_row == 3


def test_one_client_per_server_behind_one_picker():
    picker = create_coordinator(SETTINGS, real=False).image_source
    assert isinstance(picker, ImageSourcePicker)
    assert sorted(picker.sources) == ["Bayern", "Hessen"]
    client = picker.sources["Hessen"]
    assert isinstance(client, WmsClient)
    assert client.service is SERVICES["Hessen"]
    assert (client.user_agent, client.timeout_s, client.retries, client.pause_s) == \
        ("Example project", 120.0, 4, 0.3)


def test_the_store_waits_as_set():
    store = create_coordinator(SETTINGS, real=False).image_store
    assert isinstance(store, FileImageStore)
    assert store.wait_for_drive_s == 1800.0


def test_scratch_archive_is_the_default():
    store = create_coordinator(SETTINGS, real=False).image_store
    assert isinstance(store, FileImageStore)
    assert store.archive == Path("not_there/scratch_archive")


def test_real_archive_only_when_asked():
    store = create_coordinator(SETTINGS, real=True).image_store
    assert isinstance(store, FileImageStore)
    assert store.archive == Path("not_there/real_archive")


def test_the_chosen_archive_is_logged(caplog):
    caplog.set_level(logging.INFO)
    create_coordinator(SETTINGS, real=False)
    assert "scratch_archive" in caplog.text
    assert "real_archive" not in caplog.text
    caplog.clear()
    create_coordinator(SETTINGS, real=True)
    assert "real_archive" in caplog.text
    assert "scratch_archive" not in caplog.text
