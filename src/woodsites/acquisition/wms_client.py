"""Asking a map server (WMS) for the picture of a tile.

A WMS (web map service) returns a picture for any rectangle it is asked for.
This file builds that question (a GetMap request), sends it, checks the answer
and turns it into pixels. It is the first version of the agreement ImageSource
in acquisition/coordinator.py.

This is a brittle edge of the program: the servers belong to the federal
states and can change, fail or answer nonsense at any time. So everything that
comes back is checked here, at the door, before the rest of the program sees it:

  - a busy server or a lost connection is asked again, with growing waits;
  - an error text is an error even if the server says "OK" (HTTP 200);
  - the answer must be an undamaged picture of exactly 2000 x 2000 pixels;
  - a completely empty (white or black) picture counts as a failure.

What differs between the servers (address, layer, WMS version) is not code but
a row of the server table (configs/wms_services.toml, read by settings.py).

Only send_request opens a network connection. WmsClient takes it as an input,
so the tests hand in a stand-in and never need a server.
"""

import html
import http.client
import logging
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime, timezone

import numpy as np
from osgeo import gdal

from woodsites.acquisition import grid
from woodsites.acquisition.coordinator import ImageSource
from woodsites.acquisition.shared_types import ImageSourceError, RawImage, Tile
from woodsites.acquisition.georeference import empty_share
from woodsites.acquisition.settings import WmsService

# Make GDAL stop with an error where a problem happens (see polygon_file.py).
gdal.UseExceptions()

logger = logging.getLogger(__name__)

# The picture format and size are fixed, not settings: all 630 tiles of the
# archive are JPEG pictures of 2000 x 2000 pixels. Another format would make
# new tiles unlike the stored ones.
TILE_FORMAT = "image/jpeg"

# Answers that mean "busy or broken for a moment": asking again can help.
# Any other HTTP error (404 not found, 400 bad request) will not go away.
RETRY_HTTP_CODES = (429, 500, 502, 503, 504)

# Longest piece of a server's error text that is passed on.
MAX_ERROR_CHARS = 400


class WmsError(ImageSourceError):
    """A server or its answer cannot be used. The message says which and why."""


class TemporaryWmsError(WmsError):
    """A failure that may go away when the server is asked again."""


def now_utc() -> str:
    """The present time in UTC, as written into the manifest: 2026-11-30T10:15:00Z."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def getmap_parameters(service: WmsService, bounds: tuple[float, float, float, float],
                      size_px: int) -> dict[str, str]:
    """The parameters of one GetMap request.

    Input:  service - the server (layer, WMS version).
            bounds  - (minx, miny, maxx, maxy) in metres, EPSG:25832.
            size_px - width = height of the picture in pixels.
    Output: parameter name -> value, in the order the old fetch script sent
            them (the archive was fetched with exactly these).
    """
    parameters = {
        "SERVICE": "WMS",
        "VERSION": service.wms_version,
        "REQUEST": "GetMap",
        "LAYERS": service.layer,
        "STYLES": "",
        "FORMAT": TILE_FORMAT,
        "WIDTH": str(size_px),
        "HEIGHT": str(size_px),
        "BBOX": ",".join(f"{value:.3f}" for value in bounds),
    }
    # The two WMS versions name the coordinate system differently. For
    # EPSG:25832 the order in BBOX is east, north in both versions (version
    # 1.3.0 only swaps the order for latitude/longitude systems).
    name = "CRS" if service.wms_version == "1.3.0" else "SRS"
    parameters[name] = f"EPSG:{grid.EPSG}"
    return parameters


def request_url(address: str, parameters: dict[str, str]) -> str:
    """The full request address: the server address, "?", the parameters.

    The server address itself contains no "?" (checked in settings.py).
    Commas, colons and slashes are left as they are (BBOX=1,2,3,4 and
    CRS=EPSG:25832), as the old script sent them; some servers need that.
    """
    return address + "?" + urllib.parse.urlencode(parameters, safe=",:/")


def send_request(url: str, user_agent: str, timeout_s: float) -> tuple[bytes, str]:
    """Send one request and return the answer. THE only network access.

    Input:  url        - the full request address.
            user_agent - the name the program gives itself towards the server.
            timeout_s  - seconds to wait for the answer.
    Output: (the answer as bytes, its content type in small letters).

    Raises TemporaryWmsError for failures that may go away (busy server, lost
    connection, timeout) and WmsError for all others.
    """
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as answer:
            return answer.read(), (answer.headers.get("Content-Type") or "").lower()
    # HTTPError comes first: it is a special kind of URLError.
    except urllib.error.HTTPError as error:
        if error.code in RETRY_HTTP_CODES:
            raise TemporaryWmsError(f"HTTP {error.code} ({error.reason})") from None
        try:
            text = error.read()[:MAX_ERROR_CHARS].decode("utf-8", "replace")
        except (OSError, http.client.HTTPException):
            text = "(the error text could not be read)"
        raise WmsError(f"HTTP {error.code} ({error.reason}): {text}") from None
    except urllib.error.URLError as error:
        if isinstance(error.reason, ssl.SSLCertVerificationError):
            raise WmsError(f"the server's certificate is not trusted: {error.reason}") from None
        raise TemporaryWmsError(f"no connection: {error.reason}") from None
    except (TimeoutError, ConnectionError, OSError) as error:
        raise TemporaryWmsError(f"no answer: {error}") from None
    # The connection was cut in the middle of the answer, or the answer is garbled.
    except http.client.HTTPException as error:
        raise TemporaryWmsError(f"no complete answer: {error!r}") from None


def with_retries(send: Callable[[str], tuple[bytes, str]], url: str, retries: int,
                 wait: Callable[[float], None]) -> tuple[bytes, str]:
    """Send a request; after a temporary failure wait and send it again.

    Input:  send    - sends one request (url -> answer, content type).
            url     - the request address.
            retries - further tries after a failed one.
            wait    - waits a number of seconds (time.sleep; a stand-in in tests).
    Output: the first answer that came back.

    Waits 2, 4, 8, 16, ... seconds between the tries. A WmsError that is not
    temporary is passed on at once. Raises WmsError when all tries failed.
    """
    last: TemporaryWmsError | None = None
    for attempt in range(retries + 1):
        try:
            return send(url)
        except TemporaryWmsError as error:
            last = error
            if attempt < retries:
                pause = 2 * 2 ** attempt
                logger.warning("%s; trying again in %d s (try %d of %d)",
                               error, pause, attempt + 2, retries + 1)
                wait(pause)
    raise WmsError(f"no answer after {retries + 1} tries; last: {last}")


def error_text(data: bytes, content_type: str) -> str | None:
    """Find out whether an answer is an error text instead of a picture.

    Input:  data         - the answer.
            content_type - its content type, as the server named it.
    Output: None if the answer is not a text; otherwise the server's message,
            cleaned and shortened.

    Servers often send an error with HTTP 200 ("OK"), as XML or as an HTML
    page, sometimes even labelled as a picture. So the first bytes are looked
    at too, not only the content type.
    """
    start = data[:200].lstrip().lower()
    looks_like_text = start.startswith((b"<?xml", b"<serviceexception", b"<ows:",
                                        b"<html", b"<!doctype"))
    if "xml" not in content_type and "html" not in content_type and not looks_like_text:
        return None
    text = data.decode("utf-8", "replace")
    # WMS: <ServiceException ...>message</ServiceException>;
    # OGC web services: <ows:ExceptionText>message</ows:ExceptionText>.
    found = re.search(r"<(?:\w+:)?(ServiceException|ExceptionText)\b[^>]*>(.*?)</(?:\w+:)?\1>",
                      text, re.S)
    message = found.group(2) if found else text
    message = message.replace("<![CDATA[", "").replace("]]>", "")
    message = re.sub(r"<[^>]*>", " ", message)          # leftover tags (HTML pages)
    message = re.sub(r"\s+", " ", html.unescape(message)).strip()
    return message[:MAX_ERROR_CHARS] or "(the error answer has no text)"


def decode_image(data: bytes, size_px: int) -> np.ndarray:
    """Turn the picture the server sent into pixels.

    Input:  data    - the answer (a JPEG, or any format GDAL reads).
            size_px - the width = height that was asked for.
    Output: array of 3 x size_px x size_px whole numbers 0-255 (red, green, blue).

    Raises WmsError if the answer is not a picture, is damaged, has another size
    or is not 8 bits per colour. A palette picture is turned into RGB, a grey picture is
    copied into three colours, a transparency band is dropped.
    """
    # GDAL reads files. /vsimem/ is a file system in memory, so nothing is
    # written to disk; the unique name keeps two answers apart.
    name = f"/vsimem/wms_answer_{uuid.uuid4().hex}"
    expanded = name + "_rgb"
    gdal.FileFromMemBuffer(name, data)
    dataset = None
    try:
        try:
            dataset = gdal.Open(name)
        except RuntimeError as error:
            raise WmsError(f"the answer is not a picture ({len(data)} bytes): {error}") from None
        width, height = dataset.RasterXSize, dataset.RasterYSize
        if (width, height) != (size_px, size_px):
            raise WmsError(f"the server sent {width} x {height} pixels, "
                           f"{size_px} x {size_px} were asked for")
        try:
            # Without this option GDAL only warns about a damaged JPEG and hands over
            # a partly wrong picture, which would be stored and never fetched again.
            with gdal.config_option("GDAL_ERROR_ON_LIBJPEG_WARNING", "TRUE"):
                if dataset.RasterCount == 1 and dataset.GetRasterBand(1).GetColorTable() is not None:
                    dataset = gdal.Translate(expanded, dataset, rgbExpand="rgb")
                pixels = dataset.ReadAsArray()
        except RuntimeError as error:
            raise WmsError(f"the picture is damaged ({len(data)} bytes): {error}") from None
        if pixels.dtype != np.uint8:
            raise WmsError(f"the picture has {pixels.dtype} values, 8 bits per colour expected")
        if pixels.ndim == 2:                       # one grey band
            pixels = np.stack([pixels] * 3)
        elif pixels.shape[0] < 3:                  # grey + transparency
            pixels = np.stack([pixels[0]] * 3)
        return np.ascontiguousarray(pixels[:3])    # [:3] drops a transparency band
    finally:
        dataset = None                             # close before removing the memory files
        for memory_file in (name, expanded):
            if gdal.VSIStatL(memory_file) is not None:
                gdal.Unlink(memory_file)


class WmsClient:
    """One map server as an image source.

    Use:  client = WmsClient(service, user_agent, timeout_s=120, retries=4, pause_s=0.3)
          picture = client.fetch(tile)

    pause_s is waited after every answer, so that a server is not asked
    without a break (politeness). send and wait are the network access and the
    waiting; the factory leaves them at send_request and time.sleep, tests hand
    in stand-ins.
    """

    def __init__(self, service: WmsService, user_agent: str, timeout_s: float, retries: int,
                 pause_s: float = 0.0,
                 send: Callable[[str, str, float], tuple[bytes, str]] = send_request,
                 wait: Callable[[float], None] = time.sleep) -> None:
        """Remember the server and how to ask it. Nothing is sent yet."""
        self.service = service
        self.user_agent = user_agent
        self.timeout_s = timeout_s
        self.retries = retries
        self.pause_s = pause_s
        self.send = send
        self.wait = wait

    def fetch(self, tile: Tile) -> RawImage:
        """Ask the server for the picture of one tile (see ImageSource).

        Raises WmsError, naming the state and the tile, if no usable picture
        came back.
        """
        where = f"{self.service.land}, {tile.tile_id}"
        # A tile of another state here would be a wiring mistake in the program.
        if tile.land != self.service.land:
            raise WmsError(f"{where}: the tile belongs to {tile.land}, not to this server")
        url = request_url(self.service.url,
                          getmap_parameters(self.service, tile.bounds, grid.TILE_SIDE_PX))
        logger.debug("GetMap %s: %s", where, url)

        def send_once(address: str) -> tuple[bytes, str]:
            """One try; with_retries calls it again after a temporary failure."""
            return self.send(address, self.user_agent, self.timeout_s)

        started = time.monotonic()
        try:
            data, content_type = with_retries(send_once, url, self.retries, self.wait)
            seconds = time.monotonic() - started
            if self.pause_s > 0:
                self.wait(self.pause_s)
            message = error_text(data, content_type)
            if message is not None:
                raise WmsError(f"the server answered with an error: {message}")
            rgb = decode_image(data, grid.TILE_SIDE_PX)
            # A server that is out of order may send blank pictures without any error.
            # Stored, such a tile would never be fetched again.
            if empty_share(rgb) == 1.0:
                raise WmsError("the picture is completely empty (white or black): the server "
                               "has no imagery here or is out of order")
        except WmsError as error:
            raise WmsError(f"{where}: {error}") from None
        # Nobody after this point may change the pixels.
        rgb.flags.writeable = False
        logger.debug("answer %s: %d bytes in %.1f s", where, len(data), seconds)
        return RawImage(tile=tile, rgb=rgb, source_kind="WMS", address=self.service.url,
                        layer=self.service.layer, version=self.service.wms_version,
                        image_format=TILE_FORMAT, requests=1, fetched_utc=now_utc(),
                        seconds=round(seconds, 1))


class ImageSourcePicker:
    """Several image sources as one: picks the source of the tile's state.

    The coordinator sees one image source and never learns that there are
    twelve servers behind it. Any ImageSource can serve a state, so a later
    source (COG files, another service) only changes what the factory puts in.

    Use:  picker = ImageSourcePicker({"Hessen": hessen_client, ...})
          picture = picker.fetch(tile)
    """

    def __init__(self, sources: Mapping[str, ImageSource]) -> None:
        """Remember which source serves which state."""
        self.sources = sources

    def fetch(self, tile: Tile) -> RawImage:
        """Deliver the picture of one tile from the source of its state."""
        source = self.sources.get(tile.land)
        if source is None:
            raise WmsError(f"{tile.tile_id}: no image source for {tile.land}; "
                           f"add a [services.\"{tile.land}\"] entry to the server table")
        return source.fetch(tile)
