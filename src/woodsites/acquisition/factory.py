"""The factory of Module 1: builds every part once and wires them together.

This is the only place that knows the concrete classes (PolygonFile,
FileImageStore, later WmsClient). The coordinator only knows the agreements
(protocols). To exchange a part, for example the manifest for a database, one
line here changes and nothing else.

Building opens nothing: the classes only remember their settings. Files are
read when the coordinator runs.
"""

from woodsites.acquisition.coordinator import ImageAcquisitionCoordinator
from woodsites.acquisition.file_image_store import FileImageStore
from woodsites.acquisition.polygon_file import PolygonFile
from woodsites.acquisition.settings import Settings


def create_coordinator(settings: Settings, real: bool) -> ImageAcquisitionCoordinator:
    """Build the coordinator with all its parts.

    Input:  settings - from read_settings().
            real     - True: work with the real archive; False: with the
                       scratch archive. The real archive is never the default,
                       so a trial can never touch it by mistake.
    Output: the coordinator, ready to run.
    """
    archive = settings.archive if real else settings.archive_scratch
    return ImageAcquisitionCoordinator(
        polygon_source=PolygonFile(settings.polygons_gpkg),
        image_store=FileImageStore(archive),
    )
