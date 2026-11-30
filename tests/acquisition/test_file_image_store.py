# Unit tests for src/woodsites/acquisition/file_image_store.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# The archives here are invented: a temporary folder (pytest's tmp_path) with a
# small manifest.csv. For saving, small invented pictures (16 x 16 pixels) are
# written there; the real tiles have 2000 x 2000.

import csv
from pathlib import Path

import numpy as np
import pytest
from osgeo import gdal

from woodsites.acquisition import file_image_store
from woodsites.acquisition.coordinator import ImageStore
from woodsites.acquisition.domain import RawImage, Tile
from woodsites.acquisition.georeference import to_geotiff
from woodsites.acquisition.file_image_store import (MANIFEST_COLUMNS, ArchiveError,
                                                    FileImageStore)

gdal.UseExceptions()


def write_manifest(archive: Path, rows: list[dict[str, str]],
                   columns: tuple[str, ...] = MANIFEST_COLUMNS) -> None:
    """Write an invented manifest.csv; columns not given in a row stay empty."""
    archive.mkdir(parents=True, exist_ok=True)
    with open(archive / "manifest.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns, restval="")
        writer.writeheader()
        writer.writerows(rows)


ROWS = [
    {"tile_id": "f01_E0006000_N0012000", "land": "Hessen", "site_ids": "S9001"},
    {"tile_id": "f01_E0006400_N0012000", "land": "Thüringen", "site_ids": "S9001;S9002"},
]


def stop_message(archive: Path) -> str:
    """Ask the store, expect it to stop, and give back its message."""
    with pytest.raises(ArchiveError) as caught:
        FileImageStore(archive).stored_tiles()
    return str(caught.value)


def test_stored_tiles_from_the_manifest(tmp_path):
    write_manifest(tmp_path, ROWS)
    assert FileImageStore(tmp_path).stored_tiles() == {
        "f01_E0006000_N0012000": "Hessen",
        "f01_E0006400_N0012000": "Thüringen",
    }


def test_store_fits_the_agreement():
    """FileImageStore offers what ImageStore lists (nothing is opened here)."""
    assert isinstance(FileImageStore(Path("any_folder")), ImageStore)


def test_missing_archive_folder_is_an_error_not_an_empty_archive(tmp_path):
    """A dropped network drive must never look like "nothing stored"."""
    message = stop_message(tmp_path / "not_there")
    assert "archive folder not found" in message
    assert "VPN" in message


def test_folder_without_manifest_is_an_empty_archive(tmp_path):
    assert FileImageStore(tmp_path).stored_tiles() == {}


def test_manifest_with_header_only_is_an_empty_archive(tmp_path):
    write_manifest(tmp_path, [])
    assert FileImageStore(tmp_path).stored_tiles() == {}


def test_wrong_columns(tmp_path):
    write_manifest(tmp_path, [], columns=MANIFEST_COLUMNS[:-1])
    assert "the columns are not those of the archive" in stop_message(tmp_path)


def test_columns_in_another_order(tmp_path):
    columns = (MANIFEST_COLUMNS[1], MANIFEST_COLUMNS[0]) + MANIFEST_COLUMNS[2:]
    write_manifest(tmp_path, [], columns=columns)
    assert "the columns are not those of the archive" in stop_message(tmp_path)


def test_all_faulty_rows_in_one_message(tmp_path):
    """A malformed id, an unknown state and a second row for one tile: all three named."""
    write_manifest(tmp_path, ROWS + [
        {"tile_id": "f01_E6000_N12000", "land": "Hessen"},
        {"tile_id": "f01_E0006800_N0012000", "land": "Musterland"},
        {"tile_id": "f01_E0006000_N0012000", "land": "Hessen"},
    ])
    message = stop_message(tmp_path)
    assert "row 4: tile_id 'f01_E6000_N12000' is not a tile name" in message
    assert "row 5: f01_E0006800_N0012000: unknown state 'Musterland'" in message
    assert "row 6: f01_E0006000_N0012000 occurs a second time" in message


def test_rows_are_read_as_text(tmp_path):
    """read_manifest gives every value as text, as written."""
    write_manifest(tmp_path, ROWS)
    rows = file_image_store.read_manifest(tmp_path / "manifest.csv")
    assert rows[1]["site_ids"] == "S9001;S9002"
    assert rows[0]["sha256"] == ""


# --- saving a tile (small invented pictures, written into tmp_path) ------------------

TILE = Tile(a=1312, b=14031, land="Hessen", site_ids=("S9001", "S9002"))   # 524800/5612400 m


def geotiff_of(rgb, tile=TILE):
    """An invented fetched picture, georeferenced."""
    raw = RawImage(tile=tile, rgb=rgb, source_kind="WMS", address="https://wms.example.org/he",
                   layer="he_rgb", version="1.3.0", image_format="image/jpeg", requests=1,
                   fetched_utc="2026-11-30T10:15:00Z", seconds=12.46)
    return to_geotiff(raw)


def pattern(size=16):
    """A small picture whose pixels all differ, so a shift or a flip would show."""
    values = np.arange(3 * size * size, dtype=np.uint32) % 251 + 1     # never 0 or 255
    return values.reshape(3, size, size).astype(np.uint8)


def test_saved_file_reads_back_as_written(tmp_path):
    rgb = pattern()
    path = FileImageStore(tmp_path).save(geotiff_of(rgb))
    assert path == tmp_path / "HE" / "f01_E0524800_N5612400.tif"
    dataset = gdal.Open(str(path))
    assert (dataset.ReadAsArray() == rgb).all()
    assert dataset.GetGeoTransform() == (524800.0, 0.2, 0.0, 5612800.0, 0.0, -0.2)
    assert dataset.GetSpatialRef().GetAuthorityCode(None) == "25832"
    assert dataset.GetMetadataItem("COMPRESSION", "IMAGE_STRUCTURE") == "DEFLATE"
    assert dataset.GetRasterBand(1).GetOverviewCount() == 3
    assert dataset.GetMetadataItem("TILE_ID") == "f01_E0524800_N5612400"
    assert dataset.GetMetadataItem("SOURCE") == "https://wms.example.org/he layer=he_rgb"
    assert dataset.GetMetadataItem("BILDFLUG") is None
    dataset = None
    assert list((tmp_path / "HE").glob("*.part")) == []


def test_manifest_row_in_every_column(tmp_path):
    path = FileImageStore(tmp_path).save(geotiff_of(pattern()))
    rows = file_image_store.read_manifest(tmp_path / "manifest.csv")
    assert len(rows) == 1
    row = rows[0]
    assert row == {
        "tile_id": "f01_E0524800_N5612400", "land": "Hessen", "site_ids": "S9001;S9002",
        "minx": "524800", "miny": "5612400", "maxx": "525200", "maxy": "5612800",
        "epsg": "25832", "native_epsg": "25832", "px": "16", "gsd_m": "0.2",
        "wms_url": "https://wms.example.org/he", "layer": "he_rgb", "wms_version": "1.3.0",
        "format": "image/jpeg", "n_requests": "1", "fetched_utc": "2026-11-30T10:15:00Z",
        "seconds": "12.5", "file": "HE/f01_E0524800_N5612400.tif",
        "bytes": str(path.stat().st_size), "sha256": file_image_store.file_sha256(path),
        "leer_anteil": "0.0", "info_layer": "", "bildflug": "", "bildflug_feld": "",
        "bildflug_raw": "", "note": "",
    }


def test_saved_tile_counts_as_stored(tmp_path):
    store = FileImageStore(tmp_path)
    store.save(geotiff_of(pattern()))
    assert store.stored_tiles() == {"f01_E0524800_N5612400": "Hessen"}


def test_second_tile_is_appended_below_the_first(tmp_path):
    store = FileImageStore(tmp_path)
    store.save(geotiff_of(pattern()))
    store.save(geotiff_of(pattern(), Tile(a=1313, b=14031, land="Hessen", site_ids=("S9001",))))
    rows = file_image_store.read_manifest(tmp_path / "manifest.csv")
    assert [row["tile_id"] for row in rows] == ["f01_E0524800_N5612400", "f01_E0525200_N5612400"]


def test_existing_manifest_is_appended_to(tmp_path):
    write_manifest(tmp_path, ROWS)
    FileImageStore(tmp_path).save(geotiff_of(pattern()))
    assert len(FileImageStore(tmp_path).stored_tiles()) == 3


def test_a_stored_tile_is_never_overwritten(tmp_path):
    store = FileImageStore(tmp_path)
    path = store.save(geotiff_of(pattern()))
    before = path.read_bytes()
    with pytest.raises(ArchiveError, match="is stored already; a tile is never overwritten"):
        store.save(geotiff_of(np.zeros((3, 16, 16), dtype=np.uint8)))
    assert path.read_bytes() == before
    assert len(file_image_store.read_manifest(tmp_path / "manifest.csv")) == 1


def test_file_without_row_is_reported_not_overwritten(tmp_path):
    """A crash between rename and manifest row leaves a file without a row."""
    (tmp_path / "HE").mkdir()
    orphan = tmp_path / "HE" / "f01_E0524800_N5612400.tif"
    orphan.write_bytes(b"left by a crashed run")
    with pytest.raises(ArchiveError, match="exists but has no row"):
        FileImageStore(tmp_path).save(geotiff_of(pattern()))
    assert orphan.read_bytes() == b"left by a crashed run"
    assert not (tmp_path / "manifest.csv").exists()


def test_leftover_part_file_is_replaced(tmp_path):
    (tmp_path / "HE").mkdir()
    (tmp_path / "HE" / "f01_E0524800_N5612400.tif.part").write_bytes(b"half a tile")
    path = FileImageStore(tmp_path).save(geotiff_of(pattern()))
    assert gdal.Open(str(path)) is not None
    assert list((tmp_path / "HE").glob("*.part")) == []


def test_save_into_a_missing_archive_folder(tmp_path):
    with pytest.raises(ArchiveError, match="archive folder not found"):
        FileImageStore(tmp_path / "not_there").save(geotiff_of(pattern()))


def test_mostly_empty_tile_gets_a_note(tmp_path):
    rgb = pattern()
    rgb[:, :12, :] = 255                         # 12 of 16 rows white: 75 % empty
    FileImageStore(tmp_path).save(geotiff_of(rgb))
    row = file_image_store.read_manifest(tmp_path / "manifest.csv")[0]
    assert row["leer_anteil"] == "0.75"
    assert row["note"] == "mostly empty - check"
