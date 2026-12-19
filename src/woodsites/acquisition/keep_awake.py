"""Keeping Windows awake while tiles are fetched.

When the laptop goes into standby, the VPN drops and with it the network drive
of the archive; a fetch run of an hour would then stop halfway. Windows can be
asked not to go into idle standby while a program works. This does not stop
sleep when the lid is closed: keep it open and the charger connected.

On other systems this does nothing.

Role (docs/oop-roles.md): a helper, used by main only.
"""

import ctypes
import logging
import sys

logger = logging.getLogger(__name__)

# Flags of the Windows function SetThreadExecutionState.
ES_CONTINUOUS = 0x80000000        # the request holds until it is changed again
ES_SYSTEM_REQUIRED = 0x00000001   # the system must stay awake


def keep_awake(on: bool) -> None:
    """Ask Windows to stay awake (on=True) or allow standby again (on=False).

    If Windows refuses, the fetch still runs; only a warning is logged.
    """
    if sys.platform != "win32":
        return
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
    try:
        # getattr: ctypes.windll exists only on Windows.
        kernel32 = getattr(ctypes, "windll").kernel32
        if kernel32.SetThreadExecutionState(flags) == 0:
            logger.warning("Windows did not accept the request to stay awake")
    except (AttributeError, OSError) as error:
        logger.warning("could not ask Windows to stay awake: %s", error)
