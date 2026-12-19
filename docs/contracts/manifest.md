# Contract: the image archive (`manifest.csv` and the GeoTIFF tiles)

The image archive is what Module 1 (acquisition) hands over to Module 2 (preparation).
This document describes it as a reader may rely on it. It is written from the code in
`src/woodsites/acquisition/` (`file_image_store.py`, `georeference.py`, `grid.py`,
`states.py`); if the two ever disagree, the code is wrong or this document must change in
the same commit.

| | |
|---|---|
| Written by | Module 1, `FileImageStore.save()` |
| Read by | Module 1 (`FileImageStore.stored_tiles()`, to skip stored tiles); Module 2 (later) |
| Where | the folder named `archive` in `configs/config.toml` (trial runs: `archive_scratch`) |

In the folder layout of [`../concept.md`](../concept.md) §2 the archive is `data/raw/images/`
(the value in `configs/config.example.toml`). Two differences to the picture there: the
tiles lie in one subfolder per federal state, and `manifest.csv` lies inside the folder and
takes the place of `metadata.db` ([decision 0002](../decisions/0002-manifest-csv-instead-of-database.md)).
Because the path is a setting, the archive can also lie outside the repository folder, for
example on another drive.

## 1. Folder layout

```text
<archive>/
├── manifest.csv                     one row per stored tile
├── BB/  BW/  BY/  HE/  MV/  NI/     one folder per federal state (two-letter code,
├── NW/  RP/  SL/  SN/  ST/  TH/       see states.py)
│   └── f01_E0520000_N5600000.tif    one GeoTIFF per tile
```

Files ending in `.tif.part` or `.tif.orphan` are **not tiles** (see §4). A reader ignores
them.

## 2. The tile grid `f01`

- Coordinate system EPSG:25832 (ETRS89 / UTM zone 32N) for every state, including those
  whose own imagery is in EPSG:25833.
- A tile is a square of **400 m × 400 m = 2000 × 2000 pixels at 0.2 m**. Tiles do not
  overlap. Column `a` and row `b` count 400 m steps from the origin 0/0.
- **Tile id:** `f01_E<easting>_N<northing>`, the lower-left corner in whole metres, each
  number with 7 digits, e.g. `f01_E0520000_N5600000` (column 1300, row 14000).
- The chips the model sees (grid `g01`, 2048 px at 0.4 m, 25 % overlap) are **not** in the
  archive; Module 2 cuts them from the tiles.

## 3. A tile file (GeoTIFF)

| Property | Value |
|---|---|
| Size | 2000 × 2000 pixels, 3 bands (red, green, blue), 8 bit (`Byte`) |
| Pixels | exactly as decoded from the server's JPEG answer: no resampling, no colour change |
| Georeference | top-left corner (`minx`, `maxy`), 0.2 m per pixel, row 0 = north edge |
| Coordinate system | EPSG:25832 |
| Storage | tiled 512 × 512, `DEFLATE` with `PREDICTOR=2` (lossless), `PHOTOMETRIC=RGB`, pixel-interleaved |
| Overviews | internal, 1/2, 1/4, 1/8 (`AVERAGE`) |
| Metadata tags | `SOURCE` (`<address> layer=<layer>`), `FETCHED_UTC`, `FORMAT`, `TILE_ID`, `LICENCE_NOTE`; tiles of the first archive build may also carry `BILDFLUG` |

**Empty pixels:** where a server has no imagery it delivers pure white or pure black. A pixel
counts as empty if all three bands are 0 or all three are 255. The share is recorded in the
manifest (`leer_anteil`). A completely empty picture (share 1) counts as a failed fetch and is
not stored; only tiles of the first archive build may have `leer_anteil` 1.

**Licence:** the imagery is official DOP20 of the federal states under their open-data
licences; attribution is required. `LICENCE_NOTE` repeats this per tile.

## 4. `manifest.csv`

- UTF-8, comma-separated, one header row, then one row per tile. A reader should accept
  both `\r\n` and `\n` line ends and a leading byte-order mark.
- **The header is exactly the 27 columns below, in this order.** A file with other columns
  is refused (it must not be appended to).
- **A tile counts as stored if and only if it has a row.** The row is added only after the
  file is complete and renamed to its final name, so every row points to a whole file.
- **Append only.** Rows are never changed or removed; a stored tile is never overwritten.
  Rows are in the order the tiles were fetched.
- Every `tile_id` occurs once.
- Every row is complete and ends with a line end. Half a row at the end is the trace of an
  interrupted write; Module 1 refuses such a file until a person has removed the row.

| # | Column | Content | Format / example |
|---|---|---|---|
| 1 | `tile_id` | tile id (§2) | `f01_E0520000_N5600000` |
| 2 | `land` | federal state the tile was fetched from | one of the 12 names in `states.py`, e.g. `Hessen` |
| 3 | `site_ids` | the sites the tile was planned for | sorted, `;`-separated, e.g. `S9001;S9002` |
| 4–7 | `minx`, `miny`, `maxx`, `maxy` | tile bounds | whole metres, EPSG:25832, e.g. `520000` |
| 8 | `epsg` | coordinate system of the file | `25832` |
| 9 | `native_epsg` | coordinate system the state keeps its imagery in | `25832`, or `25833` (BB, MV, SN: the server reprojected the picture) |
| 10 | `px` | pixels per side | `2000` |
| 11 | `gsd_m` | metres per pixel | `0.2` |
| 12 | `wms_url` | address the picture was requested from, without the request part | `https://…` |
| 13 | `layer` | layer name on that server | text |
| 14 | `wms_version` | WMS version of the request | `1.3.0` or `1.1.1` |
| 15 | `format` | format the picture was requested in | `image/jpeg` |
| 16 | `n_requests` | requests needed for the picture | `1` |
| 17 | `fetched_utc` | when the answer came | `2026-11-30T10:15:00Z` |
| 18 | `seconds` | how long the request took | one decimal, e.g. `12.5` |
| 19 | `file` | the file, relative to the archive folder | `HE/f01_E0520000_N5600000.tif` (forward slash) |
| 20 | `bytes` | file size | whole number |
| 21 | `sha256` | checksum of the file | 64 hex characters |
| 22 | `leer_anteil` | share of empty pixels (§3) | 0 to 1, up to 4 decimals, e.g. `0.0005` |
| 23 | `info_layer` | flight-date layer that was asked | text or empty |
| 24 | `bildflug` | flight date | `YYYY-MM-DD` or empty |
| 25 | `bildflug_feld` | field of the server's answer the date was read from | text or empty |
| 26 | `bildflug_raw` | the server's raw answer about the date | text or empty |
| 27 | `note` | remark | empty, or `mostly empty - check` if `leer_anteil` > 0.5 |

**Flight-date columns (23–26):** filled for part of the tiles of the first archive build,
for states whose servers offer a flight date. **Empty for every tile fetched by the current
program**: the flight date is not recorded at present (see `docs/decisions/`). A reader
must not assume them filled.

**`sha256`** is the checksum of the file, which contains the fetch time (`FETCHED_UTC`).
Fetching the same picture again therefore gives a different checksum; to compare two
fetches, compare pixels, not checksums. The checksum serves to prove that a copy of the
archive is complete and unchanged.

**`note`:** readers must not rely on values other than the one above; tiles of the first
archive build may carry other free-text remarks.

## 5. What a reader must not do

- Write into the archive: only Module 1 does, and only through `FileImageStore`.
- Treat a file without a manifest row as a tile (`.part`: an interrupted write; `.orphan`:
  a complete file whose row was never written, kept for a person to check).
- Rebuild a lost tile by fetching it again and expect the same picture: state servers change
  their imagery (new flights), so the archive is the only lasting copy of what was labelled.
