"""Toast notification button click handler.

Registered as the `dlmgr://` URL protocol handler.
Called by Windows when user clicks a toast button.
"""

import sys
import os
import subprocess
import urllib.parse
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("toast_handler")


def _open_explorer_select(path):
    norm = os.path.normpath(path)
    subprocess.Popen(
        ["explorer", "/select,", norm],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def main():
    if len(sys.argv) < 2:
        return

    url = sys.argv[1]
    logger.info("Handling: %s", url)
    parsed = urllib.parse.urlparse(url)
    action = parsed.hostname or parsed.netloc
    params = urllib.parse.parse_qs(parsed.query)
    path = params.get("path", [""])[0]

    if not path or not os.path.exists(path):
        logger.warning("Path not found: %s", path)
        return

    try:
        if action == "openfile":
            os.startfile(path)
        elif action == "openfolder":
            _open_explorer_select(path)
        else:
            os.startfile(path)
    except Exception as e:
        logger.error("Failed: %s", e)


if __name__ == "__main__":
    main()
