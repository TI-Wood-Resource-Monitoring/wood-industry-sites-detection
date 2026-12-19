# Unit tests for src/woodsites/acquisition/wms_client.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# No server is asked. The network access (send) and the waiting between tries
# (wait) are replaced by stand-ins; the pictures and error texts are invented
# here. The pictures are written with GDAL into a temporary folder (tmp_path).

import http.client
import logging
import urllib.error

import numpy as np
import pytest
from osgeo import gdal

from woodsites.acquisition import wms_client
from woodsites.acquisition.shared_types import Tile
from woodsites.acquisition.settings import WmsService
from woodsites.acquisition.wms_client import (ImageSourcePicker, TemporaryWmsError, WmsClient,
                                              WmsError)

gdal.UseExceptions()

SERVICE = WmsService(land="Hessen", url="https://wms.example.org/dop", layer="he_rgb",
                     wms_version="1.3.0", info_layer="")
OLD_SERVICE = WmsService(land="Saarland", url="https://wms.example.org/old", layer="sl_rgb",
                         wms_version="1.1.1", info_layer="")
TILE = Tile(a=1000, b=14000, land="Hessen", site_ids=("S9001",))   # 400000/5600000 m
BBOX = "400000.000,5600000.000,400400.000,5600400.000"


# --- invented pictures --------------------------------------------------------------

def picture(tmp_path, driver="JPEG", size=2000, bands=3, value=120, palette=False,
            data_type=gdal.GDT_Byte) -> bytes:
    """An invented picture of one colour, as the bytes a server would send."""
    memory = gdal.GetDriverByName("MEM").Create("", size, size, bands, data_type)
    for number in range(1, bands + 1):
        memory.GetRasterBand(number).Fill(value)
    if palette:
        colours = gdal.ColorTable()
        colours.SetColorEntry(value, (10, 200, 30, 255))
        memory.GetRasterBand(1).SetRasterColorTable(colours)
    path = tmp_path / f"answer_{driver}_{bands}_{size}"
    gdal.GetDriverByName(driver).CreateCopy(str(path), memory)
    memory = None
    return path.read_bytes()


# --- stand-ins for the network and the waiting ---------------------------------------

class StandInServer:
    """Answers with the given answers in turn; an exception in the list is raised."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.urls = []

    def send(self, url, user_agent, timeout_s):
        self.urls.append(url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class StandInWait:
    """Records the waits instead of waiting."""

    def __init__(self):
        self.seconds = []

    def __call__(self, seconds):
        self.seconds.append(seconds)


def client(server, service=SERVICE, retries=4, wait=None):
    return WmsClient(service, "Example project", timeout_s=10, retries=retries,
                     send=server.send, wait=wait or StandInWait())


# --- the request ---------------------------------------------------------------------

def test_parameters_for_version_1_3_0():
    parameters = wms_client.getmap_parameters(SERVICE, TILE.bounds, 2000)
    assert parameters == {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap",
                          "LAYERS": "he_rgb", "STYLES": "", "FORMAT": "image/jpeg",
                          "WIDTH": "2000", "HEIGHT": "2000", "BBOX": BBOX,
                          "CRS": "EPSG:25832"}


def test_version_1_1_1_names_the_system_srs():
    parameters = wms_client.getmap_parameters(OLD_SERVICE, TILE.bounds, 2000)
    assert parameters["SRS"] == "EPSG:25832"
    assert "CRS" not in parameters
    assert parameters["BBOX"] == BBOX            # same order (east, north) in both versions


def test_request_url_keeps_commas_and_colons():
    url = wms_client.request_url("https://wms.example.org/dop", {"BBOX": "1,2,3,4", "CRS": "EPSG:25832",
                                                                  "STYLES": ""})
    assert url == "https://wms.example.org/dop?BBOX=1,2,3,4&CRS=EPSG:25832&STYLES="


# --- error texts ---------------------------------------------------------------------

WMS_130_ERROR = b"""<?xml version="1.0" encoding="UTF-8"?>
<ServiceExceptionReport version="1.3.0" xmlns="http://www.opengis.net/ogc">
  <ServiceException code="LayerNotDefined">
    Layer &quot;he_rgbx&quot; is not
    defined
  </ServiceException>
</ServiceExceptionReport>"""

WMS_111_ERROR = b"""<?xml version='1.0'?><ServiceExceptionReport version="1.1.1">
<ServiceException><![CDATA[Image size out of range, WIDTH and HEIGHT must be <= 1000]]></ServiceException>
</ServiceExceptionReport>"""

OWS_ERROR = b"""<?xml version="1.0"?><ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1">
<ows:Exception exceptionCode="NoApplicableCode"><ows:ExceptionText>Could not process client request</ows:ExceptionText>
</ows:Exception></ows:ExceptionReport>"""

HTML_ERROR = b"""<!DOCTYPE html><html><head><title>Maintenance</title></head>
<body><h1>Service under maintenance</h1><p>Back soon.</p></body></html>"""


@pytest.mark.parametrize("answer, content_type, expected", [
    (WMS_130_ERROR, "application/vnd.ogc.se_xml", 'Layer "he_rgbx" is not defined'),
    (WMS_111_ERROR, "text/xml", "Image size out of range, WIDTH and HEIGHT must be <= 1000"),
    (OWS_ERROR, "application/xml", "Could not process client request"),
    (HTML_ERROR, "text/html; charset=utf-8", "Maintenance Service under maintenance Back soon."),
    (WMS_130_ERROR, "image/jpeg", 'Layer "he_rgbx" is not defined'),   # mislabelled as a picture
])
def test_error_texts_are_recognised_and_cleaned(answer, content_type, expected):
    assert wms_client.error_text(answer, content_type) == expected


def test_a_picture_is_not_an_error(tmp_path):
    assert wms_client.error_text(picture(tmp_path, size=16), "image/jpeg") is None


def test_long_error_text_is_shortened():
    long_text = b"<html><body>" + b"x" * 1000 + b"</body></html>"
    assert len(wms_client.error_text(long_text, "text/html")) == 400


# --- sending (urlopen is replaced, no server is asked) -----------------------------------

class CutAnswer:
    """An answer whose connection is cut while it is read."""

    headers = {"Content-Type": "image/jpeg"}

    def __enter__(self):
        return self

    def __exit__(self, *details):
        return None

    def read(self):
        raise http.client.IncompleteRead(b"only the beginning", 3_000_000)

    def close(self):
        """Nothing to close."""


def test_connection_cut_in_the_middle_is_temporary(monkeypatch):
    monkeypatch.setattr(wms_client.urllib.request, "urlopen", lambda request, timeout: CutAnswer())
    with pytest.raises(TemporaryWmsError, match="no complete answer"):
        wms_client.send_request("https://wms.example.org/dop?A=1", "Example project", 10)


def test_http_error_whose_text_is_cut_is_still_a_wms_error(monkeypatch):
    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, CutAnswer())
    monkeypatch.setattr(wms_client.urllib.request, "urlopen", refuse)
    with pytest.raises(WmsError, match="HTTP 404"):
        wms_client.send_request("https://wms.example.org/dop?A=1", "Example project", 10)


# --- decoding --------------------------------------------------------------------------

def noisy_jpeg(tmp_path) -> bytes:
    """An invented JPEG of random pixels, so that damage in its middle hits picture data."""
    pixels = np.random.default_rng(1).integers(0, 256, (3, 256, 256), dtype=np.uint8)
    memory = gdal.GetDriverByName("MEM").Create("", 256, 256, 3)
    memory.WriteArray(pixels)
    path = tmp_path / "noisy.jpg"
    gdal.GetDriverByName("JPEG").CreateCopy(str(path), memory)
    return path.read_bytes()


def test_cut_off_jpeg_is_an_error(tmp_path):
    whole = noisy_jpeg(tmp_path)
    with pytest.raises(WmsError, match="the picture is damaged"):
        wms_client.decode_image(whole[:len(whole) // 2], 256)


def test_jpeg_damaged_in_the_middle_is_an_error(tmp_path):
    """GDAL alone only warns here and hands over a partly wrong picture."""
    whole = bytearray(noisy_jpeg(tmp_path))
    assert wms_client.decode_image(bytes(whole), 256).shape == (3, 256, 256)
    middle = len(whole) // 2
    whole[middle:middle + 2000] = np.random.default_rng(2).bytes(2000)
    with pytest.raises(WmsError, match="the picture is damaged"):
        wms_client.decode_image(bytes(whole), 256)


def test_jpeg_becomes_three_colour_bands(tmp_path):
    pixels = wms_client.decode_image(picture(tmp_path), 2000)
    assert pixels.shape == (3, 2000, 2000)
    assert pixels.dtype == np.uint8
    assert abs(float(pixels.mean()) - 120) < 2         # JPEG may change a value slightly


def test_wrong_size_is_an_error(tmp_path):
    with pytest.raises(WmsError, match="the server sent 1000 x 1000 pixels, 2000 x 2000"):
        wms_client.decode_image(picture(tmp_path, size=1000), 2000)


def test_grey_picture_is_copied_into_three_bands(tmp_path):
    pixels = wms_client.decode_image(picture(tmp_path, bands=1, size=64), 64)
    assert pixels.shape == (3, 64, 64)
    assert (pixels[0] == pixels[2]).all()


def test_palette_picture_becomes_rgb(tmp_path):
    pixels = wms_client.decode_image(picture(tmp_path, driver="PNG", bands=1, size=64, palette=True), 64)
    assert pixels.shape == (3, 64, 64)
    assert tuple(pixels[:, 0, 0]) == (10, 200, 30)


def test_transparency_band_is_dropped(tmp_path):
    pixels = wms_client.decode_image(picture(tmp_path, driver="PNG", bands=4, size=64), 64)
    assert pixels.shape == (3, 64, 64)


def test_16_bit_picture_is_an_error(tmp_path):
    with pytest.raises(WmsError, match="8 bits per colour"):
        wms_client.decode_image(picture(tmp_path, driver="PNG", size=64, data_type=gdal.GDT_UInt16), 64)


def test_random_bytes_are_not_a_picture():
    with pytest.raises(WmsError, match="the answer is not a picture"):
        wms_client.decode_image(b"\x00\x01 certainly not a picture", 2000)


# --- asking again -----------------------------------------------------------------------

def test_two_temporary_failures_then_an_answer(caplog):
    server = StandInServer(TemporaryWmsError("HTTP 503"), TemporaryWmsError("no answer"), (b"ok", "x"))
    wait = StandInWait()
    answer = wms_client.with_retries(lambda url: server.send(url, "", 1), "u", retries=4, wait=wait)
    assert answer == (b"ok", "x")
    assert len(server.urls) == 3
    assert wait.seconds == [2, 4]
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == ["HTTP 503; trying again in 2 s (try 2 of 5)",
                        "no answer; trying again in 4 s (try 3 of 5)"]


def test_a_lasting_error_is_not_tried_again():
    server = StandInServer(WmsError("HTTP 404 (Not Found)"), (b"never", "x"))
    with pytest.raises(WmsError, match="HTTP 404"):
        wms_client.with_retries(lambda url: server.send(url, "", 1), "u", retries=4, wait=StandInWait())
    assert len(server.urls) == 1


def test_all_tries_fail():
    server = StandInServer(*[TemporaryWmsError(f"HTTP 50{n}") for n in range(3)])
    wait = StandInWait()
    with pytest.raises(WmsError, match="no answer after 3 tries; last: HTTP 502"):
        wms_client.with_retries(lambda url: server.send(url, "", 1), "u", retries=2, wait=wait)
    assert wait.seconds == [2, 4]


# --- WmsClient.fetch -----------------------------------------------------------------------

def test_fetch_gives_a_picture_with_its_origin(tmp_path):
    server = StandInServer((picture(tmp_path), "image/jpeg"))
    result = client(server).fetch(TILE)
    assert len(server.urls) == 1
    assert server.urls[0].startswith("https://wms.example.org/dop?SERVICE=WMS&VERSION=1.3.0")
    assert f"BBOX={BBOX}" in server.urls[0]
    assert "LAYERS=he_rgb" in server.urls[0]
    assert result.tile == TILE
    assert result.rgb.shape == (3, 2000, 2000)
    assert result.source_kind == "WMS"
    assert result.address == "https://wms.example.org/dop"      # without the request part
    assert (result.layer, result.version) == ("he_rgb", "1.3.0")
    assert (result.image_format, result.requests) == ("image/jpeg", 1)
    assert result.fetched_utc.endswith("Z")


def test_fetched_pixels_cannot_be_changed(tmp_path):
    result = client(StandInServer((picture(tmp_path), "image/jpeg"))).fetch(TILE)
    with pytest.raises(ValueError):
        result.rgb[0, 0, 0] = 1


def test_error_text_with_http_200_is_an_error():
    server = StandInServer((WMS_130_ERROR, "text/xml"))
    with pytest.raises(WmsError, match=r"Hessen, f01_E0400000_N5600000: the server answered with an "
                                        r"error: Layer \"he_rgbx\" is not defined"):
        client(server).fetch(TILE)


@pytest.mark.parametrize("value", [0, 255])
def test_completely_empty_picture_is_an_error(tmp_path, value):
    """Pure black or white: the server has no imagery there or is out of order."""
    server = StandInServer((picture(tmp_path, value=value), "image/jpeg"))
    with pytest.raises(WmsError, match="completely empty"):
        client(server).fetch(TILE)


def test_partly_empty_picture_is_accepted(tmp_path, monkeypatch):
    """A tile at a state border may be mostly empty; only a completely empty one is refused."""
    pixels = np.full((3, 2000, 2000), 255, dtype=np.uint8)
    pixels[:, :20, :] = 120                                # 1 % of the rows has imagery
    monkeypatch.setattr(wms_client, "decode_image", lambda data, size_px: pixels)
    server = StandInServer((picture(tmp_path, size=16), "image/jpeg"))
    assert client(server).fetch(TILE).rgb.shape == (3, 2000, 2000)


def test_failures_name_the_state_and_tile(tmp_path):
    server = StandInServer((picture(tmp_path, size=1000), "image/jpeg"))
    with pytest.raises(WmsError, match="Hessen, f01_E0400000_N5600000: the server sent 1000 x 1000"):
        client(server).fetch(TILE)


def test_retries_inside_fetch(tmp_path):
    server = StandInServer(TemporaryWmsError("HTTP 503"), (picture(tmp_path), "image/jpeg"))
    wait = StandInWait()
    client(server, wait=wait).fetch(TILE)
    assert len(server.urls) == 2
    assert wait.seconds == [2]


def test_tile_of_another_state_is_refused():
    server = StandInServer()
    with pytest.raises(WmsError, match="belongs to Bayern"):
        client(server).fetch(Tile(a=1, b=2, land="Bayern", site_ids=()))
    assert server.urls == []


# --- ImageSourcePicker -----------------------------------------------------------------------

class StandInSource:
    def __init__(self, name):
        self.name = name

    def fetch(self, tile):
        return f"{self.name}: {tile.tile_id}"


def test_picker_asks_the_source_of_the_tiles_state():
    picker = ImageSourcePicker({"Hessen": StandInSource("he"), "Bayern": StandInSource("by")})
    assert picker.fetch(TILE) == "he: f01_E0400000_N5600000"
    assert picker.fetch(Tile(a=0, b=0, land="Bayern", site_ids=())) == "by: f01_E0000000_N0000000"


def test_picker_without_a_source_for_the_state():
    with pytest.raises(WmsError, match="no image source for Hessen"):
        ImageSourcePicker({}).fetch(TILE)


# --- pause and error family ------------------------------------------------------------------

def test_pause_after_each_answer(tmp_path):
    server = StandInServer((picture(tmp_path), "image/jpeg"))
    wait = StandInWait()
    WmsClient(SERVICE, "Example project", timeout_s=10, retries=4, pause_s=0.3,
              send=server.send, wait=wait).fetch(TILE)
    assert wait.seconds == [0.3]


def test_no_pause_when_set_to_0(tmp_path):
    server = StandInServer((picture(tmp_path), "image/jpeg"))
    wait = StandInWait()
    client(server, wait=wait).fetch(TILE)
    assert wait.seconds == []


def test_wms_errors_belong_to_the_image_source_family():
    from woodsites.acquisition.shared_types import ImageSourceError
    assert issubclass(WmsError, ImageSourceError)
    assert issubclass(TemporaryWmsError, ImageSourceError)
