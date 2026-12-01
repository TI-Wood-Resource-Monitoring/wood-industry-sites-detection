"""The things Module 1 passes between its parts: polygons and tiles.

These are plain data containers (dataclasses). They hold data and the few rules
that belong to that data, and nothing else: no reading of files, no servers.
Every part of the module (polygon source, tile plan, coordinator, image source,
image store) speaks in these types, so that each part can be exchanged without
the others noticing.

`frozen=True` means an object cannot be changed after it is made. A tile that
was planned stays exactly as planned; a mistake cannot creep in later.

RawImage is a picture as an image source delivers it, before it is
georeferenced. StateMismatch, TileFailure and RunReport describe the result of
a run.

The three error families belong to the three agreements (protocols) in
coordinator.py, like their methods: a source or store raises an error of its
family, and the coordinator can handle it without knowing the concrete class.

GeoTIFF is a picture with its place on the ground, ready to be stored.
"""

from dataclasses import dataclass

import numpy as np
from osgeo import ogr

from woodsites.acquisition import grid


class PolygonSourceError(Exception):
    """The polygons cannot be delivered (e.g. the polygon file is faulty)."""


class ImageSourceError(Exception):
    """The picture of ONE tile cannot be delivered (e.g. the server failed)."""


class ImageStoreError(Exception):
    """The store cannot be used (e.g. the archive folder is gone)."""


@dataclass(frozen=True)
class Polygon:
    """One polygon as a polygon source delivers it.

    new_id  - name of the polygon (text, not empty)
    land    - federal state, spelled as in states.py; it decides which server
              the tiles of the polygon come from
    shape   - the outline as a GDAL geometry in EPSG:25832
    site_id - the site the polygon belongs to. Optional: the project's own
              polygon file always has one, other sources (e.g. land-use
              layers) may not. "" means "no site".
    """

    new_id: str
    land: str
    shape: ogr.Geometry
    site_id: str = ""


@dataclass(frozen=True)
class Tile:
    """One planned tile of the grid f01 (400 m x 400 m, 2000 x 2000 pixels).

    a, b     - column and row of the tile, counted in 400 m steps from 0/0
    land     - the federal state the tile is fetched from
    site_ids - the sites the tile is needed for, sorted (a tuple, so that it
               cannot be changed either)
    """

    a: int
    b: int
    land: str
    site_ids: tuple[str, ...]

    @property
    def tile_id(self) -> str:
        """The tile's name, e.g. f01_E0400000_N5600000 (worked out, never stored twice)."""
        return grid.tile_id(self.a, self.b)

    @property
    def bounds(self) -> tuple[int, int, int, int]:
        """(minx, miny, maxx, maxy) of the tile in metres, EPSG:25832."""
        return grid.tile_bounds(self.a, self.b)


# eq=False: two RawImages are never compared. With the default (eq=True)
# Python would compare the pixel arrays, which numpy refuses to answer with
# one True or False.
@dataclass(frozen=True, eq=False)
class RawImage:
    """One fetched picture of one tile, decoded, not yet georeferenced.

    The fields say where the picture came from in words that fit any kind of
    source, not only a WMS. The image store turns them into its own columns
    (for manifest.csv: address -> wms_url, version -> wms_version, ...).

    tile         - the tile the picture is for
    rgb          - the pixels: 3 x 2000 x 2000 whole numbers 0-255 (red, green,
                   blue; row 0 is the north edge). The source makes it read-only.
    source_kind  - kind of source, e.g. "WMS"
    address      - where it came from, e.g. the GetMap address without "?..."
    layer        - layer name; "" if the source has none
    version      - protocol version, e.g. "1.3.0"; "" if none
    image_format - the format asked for, e.g. "image/jpeg"
    requests     - requests needed for this picture
    fetched_utc  - when the answer came, e.g. "2026-11-30T10:15:00Z"
    seconds      - how long the requests took

    The flight date (date, field it was read from, raw answer) is added in R8.
    """

    tile: Tile
    rgb: np.ndarray
    source_kind: str
    address: str
    layer: str
    version: str
    image_format: str
    requests: int
    fetched_utc: str
    seconds: float


# eq=False for the same reason as RawImage.
@dataclass(frozen=True, eq=False)
class GeoTIFF:
    """A fetched picture with its place on the ground, ready to be stored.

    Plain data, no file yet: writing the file is the image store's job.

    raw          - the picture and where it came from
    geotransform - (minx, pixel width, 0, maxy, 0, -pixel height): the top-left
                   corner and the pixel size in metres; y counts downwards
    epsg         - the coordinate system, 25832
    empty_share  - share of empty (pure black or pure white) pixels, 0 to 1,
                   rounded to four places
    """

    raw: RawImage
    geotransform: tuple[float, float, float, float, float, float]
    epsg: int
    empty_share: float


@dataclass(frozen=True)
class StateMismatch:
    """A tile that is stored, but would now be planned for another state.

    This happens when polygons of two states lie near the same tile and the
    majority changes. The stored tile is kept (never fetched twice); a person
    decides whether that is right.
    """

    tile_id: str
    planned: str   # state of the tile in the current plan
    stored: str    # state of the tile in the archive


@dataclass(frozen=True)
class TileFailure:
    """A tile that could not be fetched in this run, and why."""

    tile_id: str
    land: str
    reason: str


@dataclass(frozen=True)
class RunReport:
    """The result of one run, for the program (the log is for people).

    polygons           - polygons that count
    sites              - different sites among them
    planned            - tiles in the plan
    planned_per_state  - state -> number of planned tiles
    stored_total       - tiles in the store, planned or not
    already_stored     - planned tiles that are in the store
    to_fetch           - planned tiles not in the store, in plan order
    to_fetch_per_state - state -> number of tiles to fetch (states with 0 included)
    state_mismatches   - stored tiles whose planned state differs
    stored_not_planned - stored tiles no polygon needs any more (kept, only reported)

    fetched            - tiles fetched and stored in this run
    failed             - tiles that could not be fetched, with the reason
    skipped            - tiles not tried because their state was given up for
                         this run (too many failures in a row)
    stopped            - why the run stopped early; "" if it did not

    The last four stay empty in a dry run.
    """

    polygons: int
    sites: int
    planned: int
    planned_per_state: dict[str, int]
    stored_total: int
    already_stored: int
    to_fetch: tuple[str, ...]
    to_fetch_per_state: dict[str, int]
    state_mismatches: tuple[StateMismatch, ...]
    stored_not_planned: tuple[str, ...]
    fetched: tuple[str, ...] = ()
    failed: tuple[TileFailure, ...] = ()
    skipped: tuple[str, ...] = ()
    stopped: str = ""

    @classmethod
    def stopped_early(cls, reason: str) -> "RunReport":
        """The report of a run that stopped before the plan could be compared."""
        return cls(polygons=0, sites=0, planned=0, planned_per_state={}, stored_total=0,
                   already_stored=0, to_fetch=(), to_fetch_per_state={},
                   state_mismatches=(), stored_not_planned=(), stopped=reason)
