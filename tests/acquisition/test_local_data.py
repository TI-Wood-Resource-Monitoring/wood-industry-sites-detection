# Tests that need the project's own data on this computer.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# Unlike the other test files, this one reads real files: the settings file,
# the server table next to it and the polygon file. All are private and not
# part of the repository. On a computer without them every test here is
# SKIPPED (shown as "skipped" in the output), so the one command above works
# everywhere.
#
# Everything is opened read-only. This file contains no path and no data: the
# paths come from the settings file.

import pytest

from woodsites.acquisition import polygon_file
from woodsites.acquisition import states
from woodsites.acquisition.settings import Settings, SettingsError, read_settings, settings_file_path


@pytest.fixture
def real_settings() -> Settings:
    """The settings of this computer; skip if there are none, fail with the message if wrong."""
    if not settings_file_path().is_file():
        pytest.skip("no settings file on this computer")
    try:
        return read_settings()
    except SettingsError as error:
        # The message lists every problem, so it says what to correct.
        pytest.fail(str(error))


def test_settings_files_are_usable(real_settings):
    """Both files pass every check, and the server table has an entry for every state."""
    assert sorted(real_settings.services) == sorted(states.STATES)


def test_polygon_file_is_read_without_stopping(real_settings):
    """Every wanted polygon in the real file has an ID, a site, a known state and a shape."""
    if not real_settings.polygons_gpkg.is_file():
        pytest.skip("the polygon file is not on this computer")
    try:
        wanted = polygon_file.read_polygons(real_settings.polygons_gpkg)
    except polygon_file.PolygonFileError as error:
        # The message lists every faulty polygon, so it says what to correct in QGIS.
        pytest.fail(str(error))
    assert len(wanted) > 0, "the polygon file has no wanted polygon"
    for polygon in wanted:
        assert polygon.land in states.STATES
