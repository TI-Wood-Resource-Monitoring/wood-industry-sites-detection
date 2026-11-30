"""The image archive on disk: GeoTIFF tiles in state folders, and manifest.csv.

The archive is a folder with one subfolder per state (e.g. NI/) holding the
tiles as GeoTIFF files, and one table manifest.csv with a row per stored tile:
where it came from, when, its checksum, its flight date. The manifest is the
archive's memory: a tile counts as stored when it has a row there.

A tile is never overwritten. A new flight means a new archive version.

This file is the first version of the agreement ImageStore in
acquisition/coordinator.py. A later version could keep the same facts in a
database instead of manifest.csv; the coordinator would not notice.

State of the build (R4): only reading. Saving a tile (save) follows in R7.
"""

import csv
import re
from pathlib import Path

from woodsites.acquisition.states import STATES

# Name of the table inside the archive folder.
MANIFEST_NAME = "manifest.csv"

# The columns of manifest.csv, in this order. They are those of the existing
# archive of 630 tiles; a manifest with other columns must not be appended to,
# because the rows would no longer fit the header. Meaning of each column:
# planning/reference/manifest.md (docs/contracts/ later).
MANIFEST_COLUMNS = (
    "tile_id", "land", "site_ids", "minx", "miny", "maxx", "maxy", "epsg",
    "native_epsg", "px", "gsd_m", "wms_url", "layer", "wms_version", "format",
    "n_requests", "fetched_utc", "seconds", "file", "bytes", "sha256",
    "leer_anteil", "info_layer", "bildflug", "bildflug_feld", "bildflug_raw", "note",
)

# How a tile name looks (see grid.tile_id): f01_E<7 digits>_N<7 digits>.
TILE_ID_PATTERN = re.compile(r"f01_E\d{7}_N\d{7}")


class ArchiveError(Exception):
    """The archive or its manifest cannot be used. The message says what to do."""


def read_manifest(path: Path) -> list[dict[str, str]]:
    """Read manifest.csv.

    Input:  path - the file manifest.csv.
    Output: one dictionary per row, column name -> value as text.

    Raises ArchiveError if the header is not exactly MANIFEST_COLUMNS.
    """
    # newline="" is what the csv module asks for: it handles line ends itself.
    # utf-8-sig also accepts the invisible mark Excel puts at the start of a file.
    with open(path, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        header = tuple(reader.fieldnames or ())
        if header != MANIFEST_COLUMNS:
            raise ArchiveError(
                f"{path}: the columns are not those of the archive.\n"
                f"  expected: {', '.join(MANIFEST_COLUMNS)}\n"
                f"  found:    {', '.join(header)}")
        return list(reader)


def stored_from_rows(rows: list[dict[str, str]], source: str = MANIFEST_NAME) -> dict[str, str]:
    """Turn manifest rows into the list of stored tiles.

    Input:  rows   - the rows from read_manifest.
            source - name of the file, used in messages.
    Output: dictionary tile id -> state, one entry per row.

    Raises ArchiveError with ONE message listing every faulty row: a malformed
    tile id, an unknown state, a tile id that occurs twice.
    """
    stored: dict[str, str] = {}
    problems = []
    # Row 1 of the file is the header, so the first data row is row 2.
    for row_number, row in enumerate(rows, start=2):
        tile_id = row["tile_id"]
        land = row["land"]
        if not TILE_ID_PATTERN.fullmatch(tile_id):
            problems.append(f"  row {row_number}: tile_id '{tile_id}' is not a tile name")
        elif land not in STATES:
            problems.append(f"  row {row_number}: {tile_id}: unknown state '{land}'")
        elif tile_id in stored:
            # Two rows for one tile would mean it was fetched twice; which row
            # is right cannot be decided here.
            problems.append(f"  row {row_number}: {tile_id} occurs a second time")
        else:
            stored[tile_id] = land
    if problems:
        raise ArchiveError(f"{source}: these rows cannot be used:\n" + "\n".join(problems))
    return stored


class FileImageStore:
    """The archive folder with its manifest.csv, as an image store.

    Use:  store = FileImageStore(Path("path/to/archive"))
          stored = store.stored_tiles()
    """

    def __init__(self, archive: Path) -> None:
        """Remember the archive folder. Nothing is opened yet."""
        self.archive = archive

    def stored_tiles(self) -> dict[str, str]:
        """All tiles in the archive (see ImageStore for the output).

        Raises ArchiveError if the archive folder cannot be found. That is
        never taken as "nothing stored": a network drive that has dropped out
        would otherwise make every tile look missing, and they would all be
        fetched again.
        """
        if not self.archive.is_dir():
            raise ArchiveError(
                f"archive folder not found: {self.archive}\n"
                f"Is the network drive connected (VPN)? Otherwise check archive / "
                f"archive_scratch in the section [paths] of the settings file.")
        manifest = self.archive / MANIFEST_NAME
        # A folder without a manifest is a new, empty archive.
        if not manifest.is_file():
            return {}
        return stored_from_rows(read_manifest(manifest), str(manifest))
