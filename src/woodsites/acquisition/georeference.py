"""Giving a fetched picture its place on the ground.

A picture from an image source is only pixels. To be stored as a GeoTIFF it
needs its georeference (where its top-left corner is and how large a pixel
is), and the archive records how much of it is empty.

Pure functions: nothing is read or written here. Writing the file is the image
store's job (file_image_store.py).
"""

import numpy as np

from woodsites.acquisition import grid
from woodsites.acquisition.shared_types import GeoTIFF, RawImage


def empty_share(rgb: np.ndarray) -> float:
    """Share of empty pixels in a picture.

    Input:  rgb - 3 x height x width whole numbers 0-255.
    Output: share of empty pixels, 0 to 1, rounded to four places.

    A pixel is empty if all three colours are 0 (pure black) or all three are
    255 (pure white): that is what servers deliver outside their area. This is
    the one definition in the program. (The old script also counted
    transparent pixels; transparency is dropped when a picture is decoded.)
    """
    black = (rgb == 0).all(axis=0)
    white = (rgb == 255).all(axis=0)
    return round(float((black | white).mean()), 4)


def to_geotiff(raw: RawImage) -> GeoTIFF:
    """The picture with its georeference and empty share, ready to be stored.

    Input:  raw - a picture of one tile, as an image source delivers it.
    Output: the GeoTIFF (still no file).

    The georeference is that of the archive: the top-left corner of the tile,
    0.2 m per pixel, y counting downwards (row 0 of the picture is the north
    edge), EPSG:25832.
    """
    minx, _, _, maxy = raw.tile.bounds
    geotransform = (float(minx), grid.PIXEL_SIZE_M, 0.0, float(maxy), 0.0, -grid.PIXEL_SIZE_M)
    return GeoTIFF(raw=raw, geotransform=geotransform, epsg=grid.EPSG,
                   empty_share=empty_share(raw.rgb))
