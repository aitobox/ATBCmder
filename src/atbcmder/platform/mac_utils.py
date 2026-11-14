"""macOS specific utilities for ATBCmder Python Port."""
import logging
import os
import sys

def get_apps_for_file(filepath: str) -> list[tuple[str, str]]:
    if sys.platform != "darwin":
        return []

    try:
        import objc  # noqa: F401 - availability probe
        from Foundation import NSURL
        from CoreServices import LSCopyApplicationURLsForURL, kLSRolesAll
    except ImportError:
        logging.warning("PyObjC not installed, cannot get apps for file.")
        return []

    file_url = NSURL.fileURLWithPath_(filepath)
    app_urls = LSCopyApplicationURLsForURL(file_url, kLSRolesAll)

    if not app_urls:
        return []

    apps = []
    for url in app_urls:
        app_path = url.path()
        app_name = os.path.basename(app_path)
        if app_name.endswith('.app'):
            app_name = app_name[:-4]
        apps.append((app_name, app_path))

    # Remove duplicates preserving order
    seen = set()
    unique_apps = []
    for app in apps:
        if app[1] not in seen:
            unique_apps.append(app)
            seen.add(app[1])

    return unique_apps
