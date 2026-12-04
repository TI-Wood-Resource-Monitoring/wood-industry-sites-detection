"""Reading the settings of the image fetch.

Two private files hold everything that differs from computer to computer.
Neither is part of the repository; the templates are the *.example.toml files.

- configs/config.toml: the paths (polygon file, archive, scratch archive),
  the log file, how patiently map servers are asked ([wms]) and how long to
  wait for a dropped archive drive ([archive]). On another computer the
  variable WOODSITES_CONFIG can name a different file.
- wms_services.toml, in the same folder as config.toml: one entry per map
  server (WMS) and the name the program gives itself towards the servers.

read_settings() reads both files, checks them and returns one Settings object.
That is the only call the program makes; no other code reads these files.

Everything is checked here, at the door: a wrong entry stops the run before
anything is fetched or written, with one message that lists every problem.
Whether the files and folders named in the paths exist is NOT checked here;
the part that opens them does that, so that a trial run does not need the
real archive on the network drive.
"""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeGuard

from woodsites.acquisition.states import STATES

# Name of the variable that can point to another settings file.
CONFIG_VARIABLE = "WOODSITES_CONFIG"

# Where the settings file is expected otherwise. The path has no drive letter,
# so it is looked for in the folder the program is started from. That is why
# every program is started from the repository folder.
DEFAULT_CONFIG_FILE = Path("configs") / "config.toml"

# The server table is always next to the settings file, so the two files are
# kept together when WOODSITES_CONFIG points elsewhere.
SERVER_TABLE_NAME = "wms_services.toml"

# The paths of the section [paths] that the image fetch cannot work without.
FETCH_PATHS = ("polygons_gpkg", "archive", "archive_scratch")

# Exactly these keys make one server entry. A misspelt key is an error: if it
# were ignored, a value the person meant to set would silently be missing.
SERVICE_KEYS = ("url", "layer", "wms_version", "info_layer")

# The two WMS versions the servers are addressed with. They name some request
# parameters differently, so the program must know which one applies.
WMS_VERSIONS = ("1.3.0", "1.1.1")


class SettingsError(Exception):
    """A settings file is missing or wrong. The message says what to correct."""


@dataclass(frozen=True)
class WmsService:
    """One map server, as written in the server table."""

    land: str          # state name, spelled as in states.STATES
    url: str           # GetMap address without "?..." (manifest column wms_url)
    layer: str         # image layer (manifest column layer)
    wms_version: str   # "1.3.0" or "1.1.1" (manifest column wms_version)
    info_layer: str    # flight-date layer; "" if the server has none


@dataclass(frozen=True)
class Settings:
    """Everything the image fetch needs from the two settings files.

    frozen=True: a field cannot be changed after reading. Nobody changes the
    dictionary `services` either; it is filled once by read_settings().
    """

    polygons_gpkg: Path
    archive: Path
    archive_scratch: Path
    services: dict[str, WmsService]   # key: state name
    user_agent: str
    log_file: Path
    log_overwrite: bool
    wms_timeout_s: float   # seconds to wait for one answer of a map server
    wms_retries: int       # further tries after a failed one
    wms_pause_s: float     # seconds to wait after every answer (politeness)
    wms_max_failed_in_a_row: int   # then a state is given up for the run
    archive_wait_for_drive_min: float   # minutes to wait for a dropped archive drive


def settings_file_path() -> Path:
    """Say which settings file is to be used.

    Input:  nothing.
    Output: the file named in the variable WOODSITES_CONFIG if that variable
            is set, otherwise configs/config.toml.

    Only names the file; read_toml opens it.
    """
    from_variable = os.environ.get(CONFIG_VARIABLE, "")
    # A variable that is set but empty counts as not set.
    if from_variable != "":
        return Path(from_variable)
    return DEFAULT_CONFIG_FILE


def read_toml(path: Path, hint: str) -> dict[str, Any]:
    """Read one TOML file into a dictionary.

    Input:  path - the file.
            hint - one sentence that says what to do if the file is missing.
    Output: the content, section by section.

    Raises SettingsError if the file does not exist, is not valid TOML or is
    not saved as UTF-8.
    """
    if not path.is_file():
        raise SettingsError(f"settings file not found: {path}\n{hint}")
    # "rb" opens the file as raw bytes; the TOML reader wants it that way.
    with open(path, "rb") as file:
        try:
            return tomllib.load(file)
        except tomllib.TOMLDecodeError as error:
            raise SettingsError(f"{path} is not valid TOML: {error}") from error
        except UnicodeDecodeError as error:
            # Happens with umlauts (Thüringen) if an editor used the old Windows encoding.
            raise SettingsError(f"{path} is not saved as UTF-8. Open it in the editor and save "
                                f"it again with the encoding UTF-8.") from error


def is_number(value: Any) -> TypeGuard[int | float]:
    """True for a whole or decimal number. In Python true and false are also
    numbers (1 and 0); they do not count here.

    TypeGuard tells the type checker that after a True answer the value is a
    number, so a comparison like value > 0 is allowed."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_whole_number(value: Any) -> TypeGuard[int]:
    """True for a whole number (not true or false)."""
    return isinstance(value, int) and not isinstance(value, bool)


def is_text(value: Any) -> bool:
    """True if the value is text that is not empty (spaces alone count as empty)."""
    return isinstance(value, str) and value.strip() != ""


def path_problems(paths: Any) -> list[str]:
    """Problems of the section [paths]: every path of the fetch must be filled in.

    Input:  the section [paths] as read from the file (may be missing: None).
    Output: one line per problem; empty list if all is well.
    """
    if not isinstance(paths, dict):
        return ["section [paths] is missing"]
    # Collect all names first, so that one run shows all of them.
    missing = [name for name in FETCH_PATHS if not is_text(paths.get(name))]
    if missing:
        return ["missing or empty in the section [paths]: " + ", ".join(missing)]
    return []


def logging_problems(section: Any) -> list[str]:
    """Problems of the section [logging].

    Input:  the section [logging] as read from the file (may be missing: None).
    Output: one line per problem; empty list if all is well.
    """
    if not isinstance(section, dict):
        return ["section [logging] is missing (log_file, log_overwrite)"]
    problems = []
    if not is_text(section.get("log_file")):
        problems.append("[logging] log_file is missing or empty")
    # TOML knows true and false; text like "no" must not count as false.
    if not isinstance(section.get("log_overwrite"), bool):
        problems.append("[logging] log_overwrite must be true or false")
    return problems


def wms_problems(section: Any) -> list[str]:
    """Problems of the section [wms].

    Input:  the section [wms] as read from the file (may be missing: None).
    Output: one line per problem; empty list if all is well.
    """
    if not isinstance(section, dict):
        return ["section [wms] is missing (timeout_s, retries, pause_s, max_failed_in_a_row)"]
    problems = []
    timeout = section.get("timeout_s")
    if not is_number(timeout) or timeout <= 0:
        problems.append("[wms] timeout_s must be a number of seconds greater than 0")
    retries = section.get("retries")
    if not is_whole_number(retries) or retries < 0:
        problems.append("[wms] retries must be a whole number, 0 or more")
    pause = section.get("pause_s")
    if not is_number(pause) or pause < 0:
        problems.append("[wms] pause_s must be a number of seconds, 0 or more")
    failed = section.get("max_failed_in_a_row")
    if not is_whole_number(failed) or failed < 1:
        problems.append("[wms] max_failed_in_a_row must be a whole number, 1 or more")
    return problems


def archive_problems(section: Any) -> list[str]:
    """Problems of the section [archive].

    Input:  the section [archive] as read from the file (may be missing: None).
    Output: one line per problem; empty list if all is well.
    """
    if not isinstance(section, dict):
        return ["section [archive] is missing (wait_for_drive_min)"]
    minutes = section.get("wait_for_drive_min")
    if not is_number(minutes) or minutes < 0:
        return ["[archive] wait_for_drive_min must be a number of minutes, 0 or more"]
    return []


def service_problems(land: str, entry: Any) -> list[str]:
    """Problems of one server entry [services."<land>"].

    Input:  land  - the state name as written in the table.
            entry - the entry as read from the file.
    Output: one line per problem; empty list if all is well.
    """
    where = f'[services."{land}"]'
    # A misspelt state (an umlaut, a missing hyphen) would otherwise only show
    # up at fetch time, as "no server for this tile".
    if land not in STATES:
        known = ", ".join(sorted(STATES))
        return [f"{where}: unknown state. Known states: {known}"]
    if not isinstance(entry, dict):
        return [f"{where}: must be a table of keys"]
    problems = []
    missing = [key for key in SERVICE_KEYS if key not in entry]
    unknown = sorted(key for key in entry if key not in SERVICE_KEYS)
    if missing:
        problems.append(f"{where}: missing keys: " + ", ".join(missing))
    if unknown:
        problems.append(f"{where}: unknown keys (misspelt?): " + ", ".join(unknown))
    for key in ("url", "layer", "wms_version"):
        if key in entry and not is_text(entry[key]):
            problems.append(f"{where}: {key} is empty")
    # info_layer may be empty (no flight-date layer), but must be text.
    if "info_layer" in entry and not isinstance(entry["info_layer"], str):
        problems.append(f"{where}: info_layer must be text (\"\" if there is none)")
    url = entry.get("url")
    # isinstance in addition to is_text: it tells the type checker that url is text here.
    if isinstance(url, str) and is_text(url):
        if not url.startswith(("http://", "https://")):
            problems.append(f"{where}: url must start with http:// or https://")
        if "?" in url:
            problems.append(f"{where}: url must not contain a request part ('?...')")
    version = entry.get("wms_version")
    if is_text(version) and version not in WMS_VERSIONS:
        problems.append(f"{where}: wms_version must be one of " + ", ".join(WMS_VERSIONS))
    return problems


def server_table_problems(servers: dict[str, Any]) -> list[str]:
    """Problems of the whole server table.

    Input:  the server table as read from the file.
    Output: one line per problem; empty list if all is well.
    """
    problems = []
    if not is_text(servers.get("user_agent")):
        problems.append("user_agent is missing or empty")
    services = servers.get("services")
    if not isinstance(services, dict) or not services:
        problems.append('no server entry: add one [services."<state>"] per state')
        return problems
    for land, entry in services.items():
        problems.extend(service_problems(land, entry))
    return problems


def settings_from_tables(config: dict[str, Any], servers: dict[str, Any],
                         config_name: str = "config.toml",
                         servers_name: str = SERVER_TABLE_NAME) -> Settings:
    """Check the content of the two files and turn it into one Settings object.

    Input:  config       - content of the settings file (from read_toml).
            servers      - content of the server table (from read_toml).
            config_name  - name of the settings file, used in messages.
            servers_name - name of the server table, used in messages.
    Output: the Settings.

    Raises SettingsError with every problem of both files in one message.
    Reads no file itself, so it can be tested with invented dictionaries.
    """
    problems = [f"{config_name}: {line}" for line in
                path_problems(config.get("paths")) + logging_problems(config.get("logging"))
                + wms_problems(config.get("wms")) + archive_problems(config.get("archive"))]
    problems += [f"{servers_name}: {line}" for line in server_table_problems(servers)]
    if problems:
        raise SettingsError("the settings are not usable:\n- " + "\n- ".join(problems))

    # From here on every value has been checked.
    paths = config["paths"]
    # One WmsService per server entry: state name -> service.
    services: dict[str, WmsService] = {}
    for land, entry in servers["services"].items():
        services[land] = WmsService(land=land, url=entry["url"], layer=entry["layer"],
                                    wms_version=entry["wms_version"],
                                    info_layer=entry["info_layer"])
    return Settings(
        polygons_gpkg=Path(paths["polygons_gpkg"]),
        archive=Path(paths["archive"]),
        archive_scratch=Path(paths["archive_scratch"]),
        services=services,
        user_agent=servers["user_agent"],
        log_file=Path(config["logging"]["log_file"]),
        log_overwrite=config["logging"]["log_overwrite"],
        wms_timeout_s=float(config["wms"]["timeout_s"]),
        wms_retries=config["wms"]["retries"],
        wms_pause_s=float(config["wms"]["pause_s"]),
        wms_max_failed_in_a_row=config["wms"]["max_failed_in_a_row"],
        archive_wait_for_drive_min=float(config["archive"]["wait_for_drive_min"]),
    )


def read_settings(path: Path | None = None) -> Settings:
    """Read and check the settings file and the server table next to it.

    Input:  path - the settings file; None means settings_file_path().
    Output: the Settings.

    Raises SettingsError if a file is missing, not valid TOML, or has a wrong
    entry. The program's entry point turns that into a plain message.
    """
    config_path = settings_file_path() if path is None else path
    config = read_toml(config_path,
                       f"Start the program from the repository folder, or set the variable "
                       f"{CONFIG_VARIABLE} to the path of your settings file.")
    servers_path = config_path.parent / SERVER_TABLE_NAME
    servers = read_toml(servers_path,
                        f"Copy {SERVER_TABLE_NAME.replace('.toml', '.example.toml')} "
                        f"to {servers_path} and fill in one entry per state.")
    return settings_from_tables(config, servers, str(config_path), str(servers_path))
