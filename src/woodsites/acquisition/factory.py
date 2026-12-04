"""The factory of Module 1: builds every part once and wires them together.

This is the only place that knows the concrete classes (PolygonFile, WmsClient,
ImageSourcePicker, FileImageStore). The coordinator only knows the agreements
(protocols). To exchange a part, for example the manifest for a database, one
line here changes and nothing else.

Building opens nothing: the classes only remember their settings. Files are
read and servers asked when the coordinator runs.
"""

import logging

from woodsites.acquisition.coordinator import ImageAcquisitionCoordinator
from woodsites.acquisition.file_image_store import FileImageStore
from woodsites.acquisition.polygon_file import PolygonFile
from woodsites.acquisition.settings import Settings
from woodsites.acquisition.wms_client import ImageSourcePicker, WmsClient

logger = logging.getLogger(__name__)


def create_coordinator(settings: Settings, real: bool) -> ImageAcquisitionCoordinator:
    """Build the coordinator with all its parts.

    Input:  settings - from read_settings().
            real     - True: work with the real archive; False: with the
                       scratch archive.
    Output: the coordinator, ready to run.

    One WmsClient per server of the server table; the ImageSourcePicker hands
    each tile to the client of its state, so the coordinator sees one source.

    The real archive is never the default, so a trial can never touch it by
    mistake. This decision exists once, here, and the chosen folder is logged.
    """
    # One client per state: state name -> client.
    clients: dict[str, WmsClient] = {}
    for land, service in settings.services.items():
        clients[land] = WmsClient(service, settings.user_agent, settings.wms_timeout_s,
                                  settings.wms_retries, pause_s=settings.wms_pause_s)

    if real:
        archive = settings.archive
    else:
        archive = settings.archive_scratch
    logger.info("archive:      %s", archive)

    return ImageAcquisitionCoordinator(
        polygon_source=PolygonFile(settings.polygons_gpkg),
        image_source=ImageSourcePicker(clients),
        image_store=FileImageStore(archive,
                                   wait_for_drive_s=settings.archive_wait_for_drive_min * 60),
        max_failed_in_a_row=settings.wms_max_failed_in_a_row,
    )
