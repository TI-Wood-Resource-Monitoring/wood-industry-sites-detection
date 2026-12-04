# Unit tests for src/woodsites/acquisition/main.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# main only puts the parts in order. These tests replace the settings reader,
# the log setup, the factory and keep_awake by stand-ins (pytest's monkeypatch),
# so no settings file, polygon file, archive or server is needed.

import logging
from pathlib import Path

import pytest

from woodsites.acquisition import main as main_module
from woodsites.acquisition.shared_types import RunReport, TileFailure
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
    wms_pause_s=0.3,
    wms_max_failed_in_a_row=3,
    archive_wait_for_drive_min=30.0,
)

GOOD = RunReport(polygons=1, sites=1, planned=1, planned_per_state={"Hessen": 1}, stored_total=0,
                 already_stored=0, to_fetch=("f01_E0000000_N0000000",),
                 to_fetch_per_state={"Hessen": 1}, state_mismatches=(), stored_not_planned=())


class StandInCoordinator:
    """Records how it was run; gives back the report it was given."""

    def __init__(self, report=GOOD, error=None):
        self.report = report
        self.error = error
        self.runs = []

    def run(self, dry_run, limit=None, only=None):
        self.runs.append({"dry_run": dry_run, "limit": limit, "only": only})
        if self.error is not None:
            raise self.error
        return self.report


@pytest.fixture
def stand_ins(monkeypatch):
    """Replace settings, log setup, factory and keep_awake; give back what was asked."""
    asked = {"coordinator": StandInCoordinator(), "awake": []}

    def fake_factory(settings, real):
        asked["settings"], asked["real"] = settings, real
        return asked["coordinator"]

    monkeypatch.setattr(main_module, "read_settings", lambda: SETTINGS)
    monkeypatch.setattr(main_module, "configure_logging", lambda log_file, overwrite: None)
    monkeypatch.setattr(main_module, "create_coordinator", fake_factory)
    monkeypatch.setattr(main_module, "keep_awake", lambda on: asked["awake"].append(on))
    return asked


def test_dry_run_on_the_scratch_archive(stand_ins, caplog):
    caplog.set_level(logging.INFO)
    assert main_module.main(["--dry-run"]) == 0
    assert stand_ins["real"] is False
    assert stand_ins["settings"] is SETTINGS
    assert stand_ins["coordinator"].runs == [{"dry_run": True, "limit": None, "only": None}]
    assert stand_ins["awake"] == []                       # a dry run does not keep Windows awake
    assert "start: dry run on the scratch archive" in caplog.text
    assert "scratch_archive" in caplog.text


def test_real_reaches_the_factory(stand_ins, caplog):
    caplog.set_level(logging.INFO)
    assert main_module.main(["--dry-run", "--real"]) == 0
    assert stand_ins["real"] is True
    assert "REAL archive" in caplog.text


def test_fetch_with_only_and_limit(stand_ins, caplog):
    caplog.set_level(logging.INFO)
    assert main_module.main(["--only", "Hessen", "--limit", "2"]) == 0
    assert stand_ins["coordinator"].runs == [{"dry_run": False, "limit": 2, "only": "Hessen"}]
    assert stand_ins["awake"] == [True, False]
    assert "start: fetch on the scratch archive" in caplog.text


def test_dry_run_passes_on_only_and_limit(stand_ins):
    assert main_module.main(["--dry-run", "--only", "Hessen", "--limit", "2"]) == 0
    assert stand_ins["coordinator"].runs == [{"dry_run": True, "limit": 2, "only": "Hessen"}]


@pytest.mark.parametrize("options", [[], ["--dry-run"]])
def test_an_unexpected_crash_is_logged_and_gives_code_1(stand_ins, caplog, options):
    stand_ins["coordinator"] = StandInCoordinator(error=TypeError("a bug"))
    assert main_module.main(options) == 1
    assert "unexpected error" in caplog.text
    assert "TypeError: a bug" in caplog.text               # the traceback is in the log


def test_windows_may_sleep_again_after_an_error(stand_ins):
    stand_ins["coordinator"] = StandInCoordinator(error=TypeError("a bug"))
    main_module.main([])
    assert stand_ins["awake"] == [True, False]


@pytest.mark.parametrize("options", [["--only", "Hesse"], ["--limit", "0"], ["--limit", "two"],
                                     ["--fetch-everything"]])
def test_wrong_options_stop(stand_ins, options):
    with pytest.raises(SystemExit) as caught:
        main_module.main(options)
    assert caught.value.code == 2
    assert "real" not in stand_ins                         # the factory was not asked


def test_wrong_settings_go_to_the_console(monkeypatch, capsys):
    def broken_settings():
        raise SettingsError("config.toml: section [logging] is missing")
    monkeypatch.setattr(main_module, "read_settings", broken_settings)
    assert main_module.main(["--dry-run"]) == 2
    assert "section [logging] is missing" in capsys.readouterr().err


def test_a_stopped_run_gives_code_1(stand_ins):
    stand_ins["coordinator"] = StandInCoordinator(RunReport.stopped_early("archive folder not found"))
    assert main_module.main(["--dry-run"]) == 1


def test_failed_tiles_give_code_1(stand_ins):
    failure = TileFailure(tile_id="f01_E0000000_N0000000", land="Hessen", reason="server said no")
    report = RunReport(**{**GOOD.__dict__, "failed": (failure,)})
    stand_ins["coordinator"] = StandInCoordinator(report)
    assert main_module.main([]) == 1
