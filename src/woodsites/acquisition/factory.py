"""The factory of Module 1: builds every part once and wires them together.

This is the only place that knows the concrete classes (PolygonFile, WmsClient,
ImageSourcePicker, FileImageStore). The coordinator only knows the agreements
(protocols). To exchange a part, for example the manifest for a database, one
function here changes and nothing else.

Building opens nothing: the classes only remember their settings. Files are
read and servers asked when the coordinator runs.
"""

from pathlib import Path

from woodsites.acquisition.coordinator import ImageAcquisitionCoordinator
from woodsites.acquisition.file_image_store import FileImageStore
from woodsites.acquisition.polygon_file import PolygonFile
from woodsites.acquisition.settings import Settings
from woodsites.acquisition.wms_client import ImageSourcePicker, WmsClient


def chosen_archive(settings: Settings, real: bool) -> Path:
    """The archive a run works with: the real one only when asked for.

    Input:  settings - from read_settings().
            real     - True: the real archive; False: the scratch archive.
    Output: the archive folder.

    The real archive is never the default, so a trial can never touch it by
    mistake. This decision exists once, here; main uses it to log the choice.
    """
    return settings.archive if real else settings.archive_scratch


def create_polygon_source(settings: Settings) -> PolygonFile:
    """Build the polygon source: the hand-drawn polygons in the GeoPackage.

    Input:  settings - from read_settings().
    Output: the polygon source. The file is not opened yet.

    To take the polygons from somewhere else, this function changes.
    """
    return PolygonFile(settings.polygons_gpkg)


def create_image_source(settings: Settings) -> ImageSourcePicker:
    """Build the image source: one WmsClient per server of the server table.

    Input:  settings - from read_settings().
    Output: the image source. No server is asked yet.

    The ImageSourcePicker hands each tile to the client of its state, so the
    coordinator sees one source.
    """
    # One client per state: state name -> client.
    clients: dict[str, WmsClient] = {}
    for land, service in settings.services.items():
        clients[land] = WmsClient(service, settings.user_agent, settings.wms_timeout_s,
                                  settings.wms_retries, pause_s=settings.wms_pause_s)
    return ImageSourcePicker(clients)


def create_image_store(settings: Settings, real: bool) -> FileImageStore:
    """Build the image store: the archive folder with its manifest.

    Input:  settings - from read_settings().
            real     - True: the real archive; False: the scratch archive
                       (see chosen_archive).
    Output: the image store. The archive is not opened yet.

    To exchange the manifest for a database, this function changes.
    """
    return FileImageStore(chosen_archive(settings, real),
                          wait_for_drive_s=settings.archive_wait_for_drive_min * 60)


def create_coordinator(settings: Settings, real: bool) -> ImageAcquisitionCoordinator:
    """Build the coordinator with all its parts.

    Input:  settings - from read_settings().
            real     - True: work with the real archive; False: with the
                       scratch archive (see chosen_archive).
    Output: the coordinator, ready to run.

    Each part is built by its own function above; this one wires them together.
    """
    return ImageAcquisitionCoordinator(
        polygon_source=create_polygon_source(settings),
        image_source=create_image_source(settings),
        image_store=create_image_store(settings, real),
        max_failed_in_a_row=settings.wms_max_failed_in_a_row,
    )
