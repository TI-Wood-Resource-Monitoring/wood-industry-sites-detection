# Unit tests for src/woodsites/acquisition/settings.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# These tests never read a real settings file. Most give invented dictionaries
# to settings_from_tables; the few that need files write small invented ones
# into a temporary folder (pytest's tmp_path), which pytest removes again.

from pathlib import Path

import pytest

from woodsites.acquisition import settings
from woodsites.acquisition.settings import SettingsError, WmsService


# --- invented content of the two files ------------------------------------------

def good_config() -> dict:
    """Content of a correct settings file (a new copy for every test)."""
    return {
        "paths": {"polygons_gpkg": "some\\folder\\polygons.gpkg",
                  "archive": "some\\folder\\archive",
                  "archive_scratch": "some\\folder\\scratch"},
        "logging": {"log_file": "logs\\acquisition.log", "log_overwrite": False},
        "wms": {"timeout_s": 120, "retries": 4, "pause_s": 0.3, "max_failed_in_a_row": 3},
        "archive": {"wait_for_drive_min": 30},
        "tile_and_chip": {"seed": 3},       # read by another module, ignored here
    }


def good_servers() -> dict:
    """Content of a correct server table with two states (a new copy for every test)."""
    return {
        "user_agent": "Example project",
        "services": {
            "Niedersachsen": {"url": "https://wms.example.org/a", "layer": "a_rgb",
                              "wms_version": "1.3.0", "info_layer": "a_info"},
            "Saarland": {"url": "https://wms.example.org/b", "layer": "b_rgb",
                         "wms_version": "1.1.1", "info_layer": ""},
        },
    }


def problem_message(config: dict, servers: dict) -> str:
    """Call settings_from_tables, expect it to stop, and give back its message."""
    with pytest.raises(SettingsError) as caught:
        settings.settings_from_tables(config, servers)
    return str(caught.value)


# --- settings_file_path: which settings file is used ------------------------------

def test_default_file(monkeypatch):
    """Without the variable it is configs/config.toml."""
    monkeypatch.delenv("WOODSITES_CONFIG", raising=False)
    assert settings.settings_file_path() == Path("configs") / "config.toml"


def test_file_from_variable(monkeypatch):
    """With the variable WOODSITES_CONFIG it is the file named there."""
    monkeypatch.setenv("WOODSITES_CONFIG", "elsewhere.toml")
    assert settings.settings_file_path() == Path("elsewhere.toml")


def test_empty_variable_counts_as_not_set(monkeypatch):
    """A variable that is set but empty does not count."""
    monkeypatch.setenv("WOODSITES_CONFIG", "")
    assert settings.settings_file_path() == Path("configs") / "config.toml"


# --- settings_from_tables: correct content --------------------------------------

def test_correct_tables_give_the_settings():
    """Every value arrives in its field; paths become Path objects, written as in the file."""
    result = settings.settings_from_tables(good_config(), good_servers())
    assert result.polygons_gpkg == Path("some\\folder\\polygons.gpkg")
    assert result.archive == Path("some\\folder\\archive")
    assert result.archive_scratch == Path("some\\folder\\scratch")
    assert result.log_file == Path("logs\\acquisition.log")
    assert result.log_overwrite is False
    assert result.wms_timeout_s == 120.0
    assert result.wms_retries == 4
    assert result.wms_pause_s == 0.3
    assert result.wms_max_failed_in_a_row == 3
    assert result.archive_wait_for_drive_min == 30.0
    assert result.user_agent == "Example project"
    assert result.services["Saarland"] == WmsService(
        land="Saarland", url="https://wms.example.org/b", layer="b_rgb",
        wms_version="1.1.1", info_layer="")
    assert sorted(result.services) == ["Niedersachsen", "Saarland"]


def test_settings_cannot_be_changed():
    """Settings are frozen: a field cannot be overwritten after reading."""
    result = settings.settings_from_tables(good_config(), good_servers())
    with pytest.raises(AttributeError):
        result.archive = Path("elsewhere")   # type: ignore[misc]


def test_empty_info_layer_is_allowed():
    """A server without a flight-date layer has info_layer = ""."""
    result = settings.settings_from_tables(good_config(), good_servers())
    assert result.services["Saarland"].info_layer == ""


# --- settings_from_tables: wrong content in the settings file --------------------

def test_missing_paths_are_all_named():
    """Two missing paths are named in one message, with the name of the file."""
    config = good_config()
    del config["paths"]["archive"]
    del config["paths"]["archive_scratch"]
    message = problem_message(config, good_servers())
    assert "config.toml: missing or empty in the section [paths]: archive, archive_scratch" in message


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_path_counts_as_missing(value):
    """A path that is in the file but empty (or only spaces) counts as missing."""
    config = good_config()
    config["paths"]["polygons_gpkg"] = value
    assert "polygons_gpkg" in problem_message(config, good_servers())


def test_section_paths_missing():
    config = good_config()
    del config["paths"]
    assert "section [paths] is missing" in problem_message(config, good_servers())


def test_section_logging_missing():
    config = good_config()
    del config["logging"]
    assert "section [logging] is missing" in problem_message(config, good_servers())


def test_empty_log_file():
    config = good_config()
    config["logging"]["log_file"] = ""
    assert "log_file is missing or empty" in problem_message(config, good_servers())


@pytest.mark.parametrize("value", ["false", "no", 0])
def test_log_overwrite_must_be_true_or_false(value):
    """Only TOML's true and false count; the text "false" or the number 0 do not."""
    config = good_config()
    config["logging"]["log_overwrite"] = value
    assert "log_overwrite must be true or false" in problem_message(config, good_servers())


def test_section_wms_missing():
    config = good_config()
    del config["wms"]
    assert "section [wms] is missing" in problem_message(config, good_servers())


@pytest.mark.parametrize("value", [0, -5, "120", True])
def test_timeout_must_be_a_positive_number(value):
    config = good_config()
    config["wms"]["timeout_s"] = value
    assert "timeout_s must be a number of seconds greater than 0" in problem_message(config, good_servers())


def test_timeout_may_have_decimals():
    config = good_config()
    config["wms"]["timeout_s"] = 30.5
    assert settings.settings_from_tables(config, good_servers()).wms_timeout_s == 30.5


@pytest.mark.parametrize("value", [-1, 2.5, "4", False])
def test_retries_must_be_a_whole_number(value):
    config = good_config()
    config["wms"]["retries"] = value
    assert "retries must be a whole number, 0 or more" in problem_message(config, good_servers())


def test_no_retries_is_allowed():
    config = good_config()
    config["wms"]["retries"] = 0
    assert settings.settings_from_tables(config, good_servers()).wms_retries == 0


@pytest.mark.parametrize("value", [-0.1, "0.3", True])
def test_pause_must_be_a_number_0_or_more(value):
    config = good_config()
    config["wms"]["pause_s"] = value
    assert "pause_s must be a number of seconds, 0 or more" in problem_message(config, good_servers())


@pytest.mark.parametrize("value", [0, 1.5, "3", False])
def test_max_failed_must_be_a_whole_number_1_or_more(value):
    config = good_config()
    config["wms"]["max_failed_in_a_row"] = value
    assert "max_failed_in_a_row must be a whole number, 1 or more" in \
        problem_message(config, good_servers())


def test_section_archive_missing():
    config = good_config()
    del config["archive"]
    assert "section [archive] is missing" in problem_message(config, good_servers())


@pytest.mark.parametrize("value", [-1, "30", None])
def test_wait_for_drive_must_be_minutes_0_or_more(value):
    config = good_config()
    config["archive"]["wait_for_drive_min"] = value
    assert "wait_for_drive_min must be a number of minutes, 0 or more" in \
        problem_message(config, good_servers())


def test_no_waiting_for_the_drive_is_allowed():
    config = good_config()
    config["archive"]["wait_for_drive_min"] = 0
    assert settings.settings_from_tables(config, good_servers()).archive_wait_for_drive_min == 0.0


# --- settings_from_tables: wrong content in the server table ---------------------

def test_unknown_state():
    """A misspelt state name stops the run and lists the known names."""
    servers = good_servers()
    servers["services"]["Thueringen"] = servers["services"].pop("Saarland")
    message = problem_message(good_config(), servers)
    assert '[services."Thueringen"]: unknown state' in message
    assert "Thüringen" in message


def test_misspelt_key():
    """A misspelt key is named as unknown, and the key it should have been as missing."""
    servers = good_servers()
    servers["services"]["Saarland"]["layers"] = servers["services"]["Saarland"].pop("layer")
    message = problem_message(good_config(), servers)
    assert "missing keys: layer" in message
    assert "unknown keys (misspelt?): layers" in message


def test_empty_layer():
    servers = good_servers()
    servers["services"]["Saarland"]["layer"] = ""
    assert '[services."Saarland"]: layer is empty' in problem_message(good_config(), servers)


def test_wrong_wms_version():
    servers = good_servers()
    servers["services"]["Saarland"]["wms_version"] = "1.3"
    assert "wms_version must be one of 1.3.0, 1.1.1" in problem_message(good_config(), servers)


@pytest.mark.parametrize("url, expected", [
    ("wms.example.org/b", "url must start with http:// or https://"),
    ("https://wms.example.org/b?SERVICE=WMS", "url must not contain a request part"),
])
def test_wrong_url(url, expected):
    servers = good_servers()
    servers["services"]["Saarland"]["url"] = url
    assert expected in problem_message(good_config(), servers)


def test_info_layer_must_be_text():
    servers = good_servers()
    servers["services"]["Saarland"]["info_layer"] = 0
    assert "info_layer must be text" in problem_message(good_config(), servers)


def test_empty_user_agent():
    servers = good_servers()
    servers["user_agent"] = ""
    assert "user_agent is missing or empty" in problem_message(good_config(), servers)


def test_no_server_entry():
    servers = good_servers()
    del servers["services"]
    assert "no server entry" in problem_message(good_config(), servers)


def test_problems_of_both_files_in_one_message():
    """One run shows every problem of both files, each with the name of its file."""
    config = good_config()
    del config["logging"]
    servers = good_servers()
    servers["user_agent"] = ""
    servers["services"]["Saarland"]["wms_version"] = "2.0"
    message = problem_message(config, servers)
    assert "config.toml: section [logging] is missing" in message
    assert "wms_services.toml: user_agent is missing or empty" in message
    assert 'wms_services.toml: [services."Saarland"]: wms_version' in message


# --- read_settings: reading the two files ---------------------------------------

GOOD_CONFIG_FILE = """
[paths]
polygons_gpkg   = 'some\\folder\\polygons.gpkg'
archive         = 'some\\folder\\archive'
archive_scratch = 'some\\folder\\scratch'

[logging]
log_file      = 'logs\\acquisition.log'
log_overwrite = true

[wms]
timeout_s = 60
retries   = 2
pause_s   = 0
max_failed_in_a_row = 5

[archive]
wait_for_drive_min = 0
"""

GOOD_SERVER_FILE = """
user_agent = "Example project"

[services."Niedersachsen"]
url         = "https://wms.example.org/a"
layer       = "a_rgb"
wms_version = "1.3.0"
info_layer  = "a_info"
"""


def write_files(folder: Path, config_text: str = GOOD_CONFIG_FILE,
                server_text: str | None = GOOD_SERVER_FILE) -> Path:
    """Write the two invented files into a folder; give back the settings file."""
    config_path = folder / "my_settings.toml"
    config_path.write_text(config_text, encoding="utf-8")
    if server_text is not None:
        (folder / "wms_services.toml").write_text(server_text, encoding="utf-8")
    return config_path


def test_read_settings_reads_both_files(tmp_path):
    """The server table is found next to the settings file, whatever that is called."""
    result = settings.read_settings(write_files(tmp_path))
    assert result.archive == Path("some\\folder\\archive")
    assert result.log_overwrite is True
    assert list(result.services) == ["Niedersachsen"]


def test_read_settings_uses_the_variable(tmp_path, monkeypatch):
    """Without a path, the file named in WOODSITES_CONFIG is read."""
    monkeypatch.setenv("WOODSITES_CONFIG", str(write_files(tmp_path)))
    assert settings.read_settings().user_agent == "Example project"


def test_missing_settings_file(tmp_path):
    """A missing settings file stops with a message that says what to do."""
    with pytest.raises(SettingsError) as caught:
        settings.read_settings(tmp_path / "does_not_exist.toml")
    assert "settings file not found" in str(caught.value)
    assert "WOODSITES_CONFIG" in str(caught.value)


def test_missing_server_table(tmp_path):
    """A missing server table names the example file to copy."""
    with pytest.raises(SettingsError) as caught:
        settings.read_settings(write_files(tmp_path, server_text=None))
    assert "wms_services.toml" in str(caught.value)
    assert "wms_services.example.toml" in str(caught.value)


def test_writing_mistake_stops(tmp_path):
    """A file that is not valid TOML stops with a clear message."""
    with pytest.raises(SettingsError) as caught:
        settings.read_settings(write_files(tmp_path, config_text="[paths]\narchive = \n"))
    assert "not valid TOML" in str(caught.value)


def test_file_not_saved_as_utf8_stops(tmp_path):
    """A file in the old Windows encoding (umlauts!) stops with a message that says what to do."""
    path = tmp_path / "wms_services.toml"
    path.write_bytes('[services."Thüringen"]'.encode("cp1252"))
    with pytest.raises(SettingsError) as caught:
        settings.read_toml(path, hint="")
    assert "wms_services.toml" in str(caught.value)
    assert "UTF-8" in str(caught.value)


def test_example_files_pass_the_checks():
    """The two templates in configs/ are correct, so a copy of them works at once.

    They are part of the repository and contain only invented values; this test
    keeps them in step with the checks above.
    """
    configs = Path(__file__).resolve().parents[2] / "configs"
    config = settings.read_toml(configs / "config.example.toml", "")
    servers = settings.read_toml(configs / "wms_services.example.toml", "")
    result = settings.settings_from_tables(config, servers)
    assert list(result.services) == ["Niedersachsen"]


def test_wrong_content_names_the_real_file(tmp_path):
    """Problems found in a file name that file, with its path."""
    config_path = write_files(tmp_path, config_text=GOOD_CONFIG_FILE.replace("[logging]", "[log]"))
    with pytest.raises(SettingsError) as caught:
        settings.read_settings(config_path)
    assert f"{config_path}: section [logging] is missing" in str(caught.value)
