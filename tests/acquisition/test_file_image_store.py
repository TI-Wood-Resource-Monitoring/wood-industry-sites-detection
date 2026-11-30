# Unit tests for src/woodsites/acquisition/file_image_store.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# The archives here are invented: a temporary folder (pytest's tmp_path) with a
# small manifest.csv. No image file is needed, because only the manifest is read.

import csv
from pathlib import Path

import pytest

from woodsites.acquisition import file_image_store
from woodsites.acquisition.coordinator import ImageStore
from woodsites.acquisition.file_image_store import (MANIFEST_COLUMNS, ArchiveError,
                                                    FileImageStore)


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
