# Unit tests for src/woodsites/acquisition/georeference.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# The pictures are invented arrays; no file is read or written.

import numpy as np

from woodsites.acquisition.shared_types import RawImage, Tile
from woodsites.acquisition.georeference import empty_share, to_geotiff


def grey(size=10, value=120):
    """An invented picture of one grey colour: nothing in it is empty."""
    return np.full((3, size, size), value, dtype=np.uint8)


def raw_image(rgb):
    return RawImage(tile=Tile(a=1000, b=14000, land="Hessen", site_ids=("S9001",)), rgb=rgb,
                    source_kind="WMS", address="https://wms.example.org/a", layer="a_rgb",
                    version="1.3.0", image_format="image/jpeg", requests=1,
                    fetched_utc="2026-11-30T10:15:00Z", seconds=1.5)


def test_nothing_empty():
    assert empty_share(grey()) == 0.0


def test_black_corner():
    """A black area of 3 x 3 pixels in a 10 x 10 picture: 9 % empty."""
    rgb = grey()
    rgb[:, :3, :3] = 0
    assert empty_share(rgb) == 0.09


def test_white_stripe():
    """One white row of a 10 x 10 picture: 10 % empty."""
    rgb = grey()
    rgb[:, 0, :] = 255
    assert empty_share(rgb) == 0.1


def test_only_pure_black_and_pure_white_count():
    """Yellow (255, 255, 0) or a very dark grey is a colour, not an empty pixel."""
    rgb = grey()
    rgb[:, 0, 0] = (255, 255, 0)
    rgb[:, 0, 1] = (0, 0, 1)
    assert empty_share(rgb) == 0.0


def test_share_is_rounded_to_four_places():
    """1 empty pixel of 3 x 3 = 0.1111..."""
    rgb = grey(size=3)
    rgb[:, 0, 0] = 0
    assert empty_share(rgb) == 0.1111


def test_georeference_is_the_top_left_corner():
    """Tile 1000/14000 covers 400000-400400 m east, 5600000-5600400 m north."""
    geotiff = to_geotiff(raw_image(grey()))
    assert geotiff.geotransform == (400000.0, 0.2, 0.0, 5600400.0, 0.0, -0.2)
    assert geotiff.epsg == 25832
    assert geotiff.empty_share == 0.0


def test_the_picture_is_kept():
    raw = raw_image(grey())
    assert to_geotiff(raw).raw is raw
