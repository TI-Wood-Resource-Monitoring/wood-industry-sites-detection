"""The image archive on disk: GeoTIFF tiles in state folders, and manifest.csv.

The archive is a folder with one subfolder per state (e.g. NI/) holding the
tiles as GeoTIFF files, and one table manifest.csv with a row per stored tile:
where it came from, when, its checksum, its flight date. The manifest is the
archive's memory: a tile counts as stored when it has a row there.

A tile is never overwritten. A new flight means a new archive version.

Saving is safe against a crash at any moment: the file is written under a
temporary name (<id>.tif.part), renamed when complete, and only then gets its
manifest row. A crash leaves at most a .part file, never a half tile and never
a row without a file.

This file is the first version of the agreement ImageStore in
acquisition/coordinator.py. A later version could keep the same facts in a
database instead of manifest.csv; the coordinator would not notice.

The archive usually lies on a network drive, which can drop out (VPN, standby).
While saving, the store waits for it to come back instead of failing at once;
the time is a setting ([archive] wait_for_drive_min).

Roles (docs/oop-roles.md): FileImageStore is the repository; manifest_row is
the mapper from the program's GeoTIFF to the manifest's columns.
"""

import csv
import hashlib
import io
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path

from osgeo import gdal, osr

from woodsites.acquisition import grid
from woodsites.acquisition.shared_types import GeoTIFF, ImageStoreError, Tile
from woodsites.acquisition.states import STATES, state_code

gdal.UseExceptions()

logger = logging.getLogger(__name__)

# Name of the table inside the archive folder.
MANIFEST_NAME = "manifest.csv"

# The columns of manifest.csv, in this order. They are those of the existing
# archive of 630 tiles; a manifest with other columns must not be appended to,
# because the rows would no longer fit the header. Meaning of each column:
# docs/contracts/manifest.md.
MANIFEST_COLUMNS = (
    "tile_id", "land", "site_ids", "minx", "miny", "maxx", "maxy", "epsg",
    "native_epsg", "px", "gsd_m", "wms_url", "layer", "wms_version", "format",
    "n_requests", "fetched_utc", "seconds", "file", "bytes", "sha256",
    "leer_anteil", "info_layer", "bildflug", "bildflug_feld", "bildflug_raw", "note",
)

# How a tile name looks (see grid.tile_id): f01_E<7 digits>_N<7 digits>.
TILE_ID_PATTERN = re.compile(r"f01_E\d{7}_N\d{7}")

# How the GeoTIFF files are written: exactly as the 630 tiles of the archive,
# so that every tile can be read the same way. Tiled in blocks of 512 pixels,
# compressed without loss (DEFLATE with PREDICTOR=2 suits photos).
TIFF_OPTIONS = ["TILED=YES", "BLOCKXSIZE=512", "BLOCKYSIZE=512", "COMPRESS=DEFLATE",
                "PREDICTOR=2", "PHOTOMETRIC=RGB", "INTERLEAVE=PIXEL"]
# Smaller copies inside the file (1/2, 1/4, 1/8), so QGIS can draw it quickly.
OVERVIEW_LEVELS = [2, 4, 8]

# A tile with more empty pixels than this gets a note in the manifest.
MOSTLY_EMPTY = 0.5
MOSTLY_EMPTY_NOTE = "mostly empty - check"

# While waiting for a dropped network drive, look again this often (seconds).
CHECK_EVERY_S = 30

# After a failed try to save a tile, wait this long before the second one (seconds).
SECOND_TRY_AFTER_S = 10


class ArchiveError(ImageStoreError):
    """The archive or its manifest cannot be used. The message says what to do."""


def read_manifest(path: Path) -> list[dict[str, str]]:
    """Read manifest.csv.

    Input:  path - the file manifest.csv.
    Output: one dictionary per row, column name -> value as text.

    Raises ArchiveError if the header is not exactly MANIFEST_COLUMNS, if a row
    is not complete (an interrupted write leaves half a row), or if the file is
    not saved as UTF-8.
    """
    # Read the whole file at once, so that all checks look at the same content.
    # utf-8-sig also accepts the invisible mark Excel puts at the start of a file.
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ArchiveError(f"{path} is not saved as UTF-8. Was it saved in another program? "
                           f"Restore it from the backup.") from None
    # newline="" is what the csv module asks for: it handles line ends itself.
    with io.StringIO(text, newline="") as file:
        reader = csv.DictReader(file)
        header = tuple(reader.fieldnames or ())
        if header != MANIFEST_COLUMNS:
            raise ArchiveError(
                f"{path}: the columns are not those of the archive.\n"
                f"  expected: {', '.join(MANIFEST_COLUMNS)}\n"
                f"  found:    {', '.join(header)}")
        rows = list(reader)
    # Row 1 of the file is the header, so the first data row is row 2.
    for row_number, row in enumerate(rows, start=2):
        # DictReader fills missing values with None. The last row must also have
        # its line end; otherwise the next row would be glued onto it.
        cut_off = row_number == len(rows) + 1 and not text.endswith("\n")
        if None in row.values() or cut_off:
            raise ArchiveError(
                f"{path}: row {row_number} ({row['tile_id']}) is not complete; a write was "
                f"probably interrupted.\nMake a copy of the file, delete this row in a text "
                f"editor (not Excel) and start again: the tile is then fetched again.")
    return rows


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


def tile_file(tile: Tile) -> str:
    """Where a tile lives inside the archive, as written in the column `file`.

    Output: e.g. "HE/f01_E0520000_N5600000.tif" (state folder, forward slash,
            as in the existing manifest).
    """
    return f"{state_code(tile.land)}/{tile.tile_id}.tif"


def write_tiff(path: Path, geotiff: GeoTIFF) -> None:
    """Write a GeoTIFF file, exactly as the tiles of the archive are written.

    Input:  path    - the file to write (the .part name).
            geotiff - pixels, georeference and where the picture came from.
    Output: nothing.
    """
    raw = geotiff.raw
    bands, height, width = raw.rgb.shape
    dataset = gdal.GetDriverByName("GTiff").Create(str(path), width, height, bands,
                                                   gdal.GDT_Byte, options=TIFF_OPTIONS)
    dataset.SetGeoTransform(geotiff.geotransform)
    system = osr.SpatialReference()
    system.ImportFromEPSG(geotiff.epsg)
    dataset.SetProjection(system.ExportToWkt())
    for band in range(bands):
        dataset.GetRasterBand(band + 1).WriteArray(raw.rgb[band])
    # The same text tags as the archive's tiles (without the flight date).
    dataset.SetMetadata({
        "SOURCE": f"{raw.address} layer={raw.layer}",
        "FETCHED_UTC": raw.fetched_utc,
        "FORMAT": raw.image_format,
        "TILE_ID": raw.tile.tile_id,
        "LICENCE_NOTE": f"DOP20 {raw.tile.land}, see state open-data terms; attribution required",
    })
    dataset.BuildOverviews("AVERAGE", OVERVIEW_LEVELS)
    dataset.FlushCache()
    # Letting go of the dataset closes the file; only then is it complete.
    dataset = None


def file_sha256(path: Path) -> str:
    """Checksum of a file: with it, a copy can later be proven identical."""
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while True:
            block = file.read(1024 * 1024)        # 1 MB at a time
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def manifest_row(geotiff: GeoTIFF, file: str, size: int, sha256: str) -> dict[str, str]:
    """The manifest row of a stored tile (the mapper: program data -> columns).

    Input:  geotiff - the stored picture.
            file    - its place in the archive (tile_file).
            size    - file size in bytes.
            sha256  - checksum of the file.
    Output: column -> value as text, for all 27 columns, in the formats of the
            existing rows (bounds in whole metres, seconds with one decimal,
            empty share with up to four).

    The program's neutral words become the manifest's WMS words here:
    address -> wms_url, version -> wms_version, image_format -> format,
    requests -> n_requests. The flight-date columns stay empty (not used).
    """
    raw = geotiff.raw
    tile = raw.tile
    minx, miny, maxx, maxy = tile.bounds
    values = {
        "tile_id": tile.tile_id,
        "land": tile.land,
        "site_ids": ";".join(tile.site_ids),
        "minx": str(minx), "miny": str(miny), "maxx": str(maxx), "maxy": str(maxy),
        "epsg": str(geotiff.epsg),
        "native_epsg": str(STATES[tile.land]["native_epsg"]),
        "px": str(raw.rgb.shape[2]),
        "gsd_m": str(grid.PIXEL_SIZE_M),
        "wms_url": raw.address,
        "layer": raw.layer,
        "wms_version": raw.version,
        "format": raw.image_format,
        "n_requests": str(raw.requests),
        "fetched_utc": raw.fetched_utc,
        "seconds": f"{raw.seconds:.1f}",
        "file": file,
        "bytes": str(size),
        "sha256": sha256,
        "leer_anteil": str(round(geotiff.empty_share, 4)),
        "note": MOSTLY_EMPTY_NOTE if geotiff.empty_share > MOSTLY_EMPTY else "",
    }
    # Every column, in the manifest's order; the ones not filled above are empty.
    return {column: values.get(column, "") for column in MANIFEST_COLUMNS}


def append_row(manifest: Path, row: dict[str, str]) -> None:
    """Add one row at the end of manifest.csv; write the header first if the file is new."""
    new = not manifest.is_file()
    with open(manifest, "a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=MANIFEST_COLUMNS)
        if new:
            writer.writeheader()
        writer.writerow(row)


class FileImageStore:
    """The archive folder with its manifest.csv, as an image store.

    Use:  store = FileImageStore(Path("path/to/archive"), wait_for_drive_s=1800)
          stored = store.stored_tiles()
          path = store.save(geotiff)

    wait_for_drive_s: how long save waits for a dropped archive folder (0: not
    at all). wait is the waiting itself (time.sleep; a stand-in in tests).
    """

    def __init__(self, archive: Path, wait_for_drive_s: float = 0.0,
                 wait: Callable[[float], None] = time.sleep) -> None:
        """Remember the archive folder and how long to wait for it. Nothing is opened yet."""
        self.archive = archive
        self.wait_for_drive_s = wait_for_drive_s
        self.wait = wait

    def wait_for_archive(self) -> None:
        """Return when the archive folder is there; wait for it if it has dropped out.

        Raises ArchiveError if it is not back within wait_for_drive_s.
        """
        if self.archive.is_dir():
            return
        logger.warning("archive folder %s not reachable; waiting up to %.0f min",
                       self.archive, self.wait_for_drive_s / 60)
        waited = 0.0
        while waited < self.wait_for_drive_s:
            self.wait(CHECK_EVERY_S)
            waited += CHECK_EVERY_S
            if self.archive.is_dir():
                logger.warning("archive folder back after %.1f min, going on", waited / 60)
                return
        raise ArchiveError(
            f"archive folder not found: {self.archive} (waited {waited / 60:.0f} min)\n"
            f"Is the network drive connected (VPN)? Finished tiles are kept: start the "
            f"same command again later.")

    def set_aside(self, orphan: Path) -> None:
        """Rename a tile file without a manifest row to <name>.orphan, for a person to check.

        Such a file is complete (a .tif only appears after it was written whole),
        but by the manifest's rule it is not stored. It is kept, not overwritten.
        """
        target = orphan.with_name(orphan.name + ".orphan")
        if target.exists():
            # Never overwrite a file that nobody has looked at yet.
            raise ArchiveError(f"{orphan} has no manifest row and {target.name} exists "
                               f"already: check both files by hand.")
        orphan.rename(target)
        logger.warning("%s had no manifest row (a run stopped halfway); kept as %s, "
                       "the tile is fetched again", orphan, target.name)

    def write_tile(self, geotiff: GeoTIFF, file: str) -> dict[str, str]:
        """Write the file under its .part name and rename it when it is complete.

        Output: the manifest row of the tile (not added to the manifest yet).
        """
        final = self.archive / file
        final.parent.mkdir(exist_ok=True)
        part = final.with_name(final.name + ".part")
        # A .part file is what a crashed run leaves behind; it is never a usable tile.
        part.unlink(missing_ok=True)
        write_tiff(part, geotiff)
        row = manifest_row(geotiff, file, part.stat().st_size, file_sha256(part))
        part.rename(final)
        logger.debug("written %s", final)
        return row

    def read_stored(self) -> dict[str, str]:
        """The tiles that have a row in the manifest: tile id -> state."""
        manifest = self.archive / MANIFEST_NAME
        # A folder without a manifest is a new, empty archive.
        if not manifest.is_file():
            return {}
        return stored_from_rows(read_manifest(manifest), str(manifest))

    def stored_tiles(self) -> dict[str, str]:
        """All tiles in the archive (see ImageStore for the output).

        Raises ArchiveError if the manifest cannot be read or the archive folder
        cannot be found. The latter is never taken as "nothing stored": a network drive that has dropped out
        would otherwise make every tile look missing, and they would all be
        fetched again.
        """
        if not self.archive.is_dir():
            raise ArchiveError(
                f"archive folder not found: {self.archive}\n"
                f"Is the network drive connected (VPN)? Otherwise check archive / "
                f"archive_scratch in the section [paths] of the settings file.")
        try:
            return self.read_stored()
        except OSError as error:
            raise ArchiveError(self.trouble_message("the manifest cannot be read", error)) from error

    def trouble_message(self, what: str, error: Exception) -> str:
        """A message for a person: what failed, why, and what to look at."""
        message = f"{what}: {error}"
        # Windows refuses access to a file that another program holds open.
        if isinstance(error, PermissionError):
            message += (f"\nIs {self.archive / MANIFEST_NAME} open in another program (Excel)? "
                        f"Close it and start the same command again.")
        return message

    def save(self, geotiff: GeoTIFF) -> Path:
        """Store one tile: file and manifest row (see ImageStore).

        Output: the path of the stored file.

        Raises ArchiveError if the tile is stored already (a tile is never
        overwritten), if the archive folder is gone and does not come back
        within wait_for_drive_s, or if saving fails twice. A file without a
        manifest row is set aside as .orphan and the tile is written anew.
        """
        tile_id = geotiff.raw.tile.tile_id
        file = tile_file(geotiff.raw.tile)
        final = self.archive / file
        row: dict[str, str] | None = None          # filled as soon as the file is written
        # Two tries: the network drive may drop out at any moment, also for a second only.
        for attempt in (1, 2):
            self.wait_for_archive()
            try:
                if tile_id in self.read_stored():
                    if row is not None:
                        return final               # the row of the first try did arrive
                    raise ArchiveError(f"{tile_id} is stored already; a tile is never overwritten")
                if row is None:
                    if final.exists():
                        self.set_aside(final)
                    row = self.write_tile(geotiff, file)
                append_row(self.archive / MANIFEST_NAME, row)
                logger.debug("manifest row added for %s", tile_id)
                return final
            except (OSError, RuntimeError) as error:      # GDAL reports write errors as RuntimeError
                if attempt == 2:
                    raise ArchiveError(self.trouble_message(f"{tile_id}: saving failed twice",
                                                            error)) from error
                logger.warning("%s: saving failed (%s); trying once more", tile_id, error)
                self.wait(SECOND_TRY_AFTER_S)
        raise AssertionError("not reached")
