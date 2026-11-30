# Unit tests for src/woodsites/acquisition/main.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# main only puts the parts in order. These tests replace the settings reader,
# the log setup and the factory by stand-ins (pytest's monkeypatch), so no
# settings file, polygon file or archive is needed, and nothing is written.

import logging
from pathlib import Path

import pytest

from woodsites.acquisition import main as main_module
from woodsites.acquisition.file_image_store import ArchiveError
from woodsites.acquisition.polygon_file import PolygonFileError
from woodsites.acquisition.settings import Settings, SettingsError

SETTINGS = Settings(
    polygons_gpkg=Path("invented/polygons.gpkg"),
    archive=Path("invented/real_archive"),
    archive_scratch=Path("invented/scratch_archive"),
    services={},
    user_agent="Example project",
    log_file=Path("invented/acquisition.log"),
    log_overwrite=False,
    wms_timeout_s=120.0,
    wms_retries=4,
)


class StandInCoordinator:
    """Records how it was run; raises the error it was given, if any."""

    def __init__(self, error=None):
        self.error = error
        self.runs = []

    def run(self, dry_run):
        self.runs.append(dry_run)
        if self.error is not None:
            raise self.error


@pytest.fixture
def stand_ins(monkeypatch):
    """Replace settings, log setup and factory; give back what the factory was asked."""
    asked = {"coordinator": StandInCoordinator()}

    def fake_factory(settings, real):
        asked["settings"], asked["real"] = settings, real
        return asked["coordinator"]

    monkeypatch.setattr(main_module, "read_settings", lambda: SETTINGS)
    monkeypatch.setattr(main_module, "configure_logging", lambda log_file, overwrite: None)
    monkeypatch.setattr(main_module, "create_coordinator", fake_factory)
    return asked


def test_dry_run_on_the_scratch_archive(stand_ins, caplog):
    caplog.set_level(logging.INFO)
    assert main_module.main(["--dry-run"]) == 0
    assert stand_ins["real"] is False
    assert stand_ins["settings"] is SETTINGS
    assert stand_ins["coordinator"].runs == [True]
    assert "start: dry run on the scratch archive" in caplog.text
    assert "scratch_archive" in caplog.text


def test_real_reaches_the_factory(stand_ins, caplog):
    caplog.set_level(logging.INFO)
    assert main_module.main(["--dry-run", "--real"]) == 0
    assert stand_ins["real"] is True
    assert "REAL archive" in caplog.text


def test_without_dry_run_nothing_happens(stand_ins, capsys):
    assert main_module.main([]) == 2
    assert "--dry-run" in capsys.readouterr().err
    assert "real" not in stand_ins             # the factory was not asked


def test_unknown_option_stops(stand_ins):
    with pytest.raises(SystemExit) as caught:
        main_module.main(["--dry-run", "--fetch-everything"])
    assert caught.value.code == 2


def test_wrong_settings_go_to_the_console(monkeypatch, capsys):
    def broken_settings():
        raise SettingsError("config.toml: section [logging] is missing")
    monkeypatch.setattr(main_module, "read_settings", broken_settings)
    assert main_module.main(["--dry-run"]) == 2
    assert "section [logging] is missing" in capsys.readouterr().err


@pytest.mark.parametrize("error", [PolygonFileError("polygon file not found: x.gpkg"),
                                   ArchiveError("archive folder not found: y")])
def test_a_stopped_run_is_logged(stand_ins, caplog, error):
    stand_ins["coordinator"] = StandInCoordinator(error)
    assert main_module.main(["--dry-run"]) == 1
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert errors == [f"run stopped: {error}"]
