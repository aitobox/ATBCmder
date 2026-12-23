"""
Application Entrypoint.
Initializes PySide6 application, sets up styling/themes, and launches MainWindow.
"""
from __future__ import annotations

import atexit
import logging
import multiprocessing
import os
from pathlib import Path
import sys

logger = logging.getLogger(__name__)

# Patch six._SixMetaPathImporter for Python 3.12 + PySide6 shibokensupport compatibility
try:
    import six
    if hasattr(six, "_SixMetaPathImporter") and not hasattr(six._SixMetaPathImporter, "_path"):
        six._SixMetaPathImporter._path = ""
except Exception as exc:
    logger.debug("six compatibility patch skipped: %s", exc)

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog

from .core import i18n
from .core.config import Config, config_file_path, ensure_config_directory
from .core.cli import parse_args
from .core.io_worker_pool import get_io_pool
from .ui.main_window import MainWindow


def _resolve_language(cfg: Config) -> str | None:
    """Return configured UI language code, or ``None`` for auto-detection.

    The value lives under ``<language><po_file/></language>`` in
    ``atbcmder.xml``. Empty/``en`` values mean "use system locale".
    """
    raw = cfg.get("language", "po_file", default=None)
    if raw in (None, "", "auto"):
        return None
    return raw


def _initialize_configuration() -> Config:
    ensure_config_directory()
    cfg_file = config_file_path()
    fresh_install = not cfg_file.exists()

    if fresh_install:
        try:
            import importlib.resources
            import shutil

            ref = importlib.resources.files("atbcmder.resources").joinpath("default_config.xml")
            with importlib.resources.as_file(ref) as path:
                if path.exists():
                    shutil.copy2(path, cfg_file)
        except Exception as e:
            print(f"Failed to copy default config: {e}")

    cfg = Config()
    from .platform.linux_defaults import apply_linux_config_defaults, is_linux_platform
    if fresh_install and is_linux_platform():
        apply_linux_config_defaults(cfg)
        cfg.save()
    elif not cfg_file.exists():
        cfg.save()
    return cfg


def _initialize_favtab_config() -> None:
    from .core.config import config_directory, Config
    from .core.fav_tab_config import FavTabConfig
    import importlib.resources
    import shutil

    favtab_file = config_directory() / "atbfavtab.xml"
    if not favtab_file.exists():
        cfg = Config()
        old_sets = cfg.get("favorite_tabs", "sets", default=[])
        old_last = cfg.get("favorite_tabs", "last_loaded", default="")

        if old_sets:
            # Migration
            fav_cfg = FavTabConfig()
            fav_cfg.set_sets(old_sets)
            fav_cfg.set_last_loaded(old_last)
            fav_cfg.save()
            # Clear old data
            cfg.set("favorite_tabs", "sets", [])
            cfg.set("favorite_tabs", "last_loaded", "")
            cfg.save()
        else:
            # New install
            from .platform.linux_defaults import is_linux_platform, write_linux_favtab
            if is_linux_platform():
                write_linux_favtab(favtab_file)
                return
            try:
                ref = importlib.resources.files("atbcmder.resources").joinpath("default_favtab.xml")
                with importlib.resources.as_file(ref) as path:
                    if path.exists():
                        shutil.copy2(path, favtab_file)
            except Exception as e:
                print(f"Failed to copy default favtab config: {e}")


def _initialize_hotlist_config() -> None:
    from .core.config import config_directory, Config
    from .core.hotlist_config import HotlistConfig
    import importlib.resources
    import shutil

    hotlist_file = config_directory() / "atbhotlist.xml"
    if not hotlist_file.exists():
        cfg = Config()
        old_hotlist = cfg.get("hotlist")
        old_bookmarks = cfg.get("bookmarks")

        if old_hotlist or old_bookmarks:
            # Migration
            HotlistConfig()
            if "hotlist" in cfg._data:
                del cfg._data["hotlist"]
            if "bookmarks" in cfg._data:
                del cfg._data["bookmarks"]
            cfg.save()
        else:
            # New install
            from .platform.linux_defaults import is_linux_platform, write_linux_hotlist
            if is_linux_platform():
                write_linux_hotlist(hotlist_file)
                HotlistConfig()
                return
            try:
                ref = importlib.resources.files("atbcmder.resources").joinpath("default_hotlist.xml")
                with importlib.resources.as_file(ref) as path:
                    if path.exists():
                        shutil.copy2(path, hotlist_file)
            except Exception as e:
                print(f"Failed to copy default hotlist config: {e}")
            HotlistConfig()


def _initialize_llm_config() -> None:
    from .core.config import config_directory, Config
    from .core.llm_config import LlmConfig
    import importlib.resources
    import shutil

    llm_file = config_directory() / "atbllm.xml"
    if not llm_file.exists():
        cfg = Config()
        sf_data = cfg.get("semantic_filter") or {}

        # Check if legacy config contains LLM fields to migrate
        llm_keys = [
            "ai_enabled", "provider", "ai_timeout_seconds",
            "gemini_model", "gemini_api_key", "gemini_base_url",
            "openai_model", "openai_api_key", "openai_base_url",
            "deepseek_model", "deepseek_api_key", "deepseek_base_url",
            "github_model", "github_api_key", "github_base_url",
            "groq_model", "groq_api_key", "groq_base_url",
            "openrouter_model", "openrouter_api_key", "openrouter_base_url",
            "custom_model", "custom_api_key", "custom_base_url",
        ]
        has_legacy = any(k in sf_data for k in llm_keys)

        if has_legacy:
            llm_cfg = LlmConfig()
            for k in llm_keys:
                if k in sf_data:
                    llm_cfg.set(k, sf_data[k])
                    del cfg._data["semantic_filter"][k]
            llm_cfg.save()
            cfg.save()
        else:
            try:
                ref = importlib.resources.files("atbcmder.resources").joinpath("default_llm.xml")
                with importlib.resources.as_file(ref) as path:
                    if path.exists():
                        shutil.copy2(path, llm_file)
            except Exception as e:
                print(f"Failed to copy default llm config: {e}")
            LlmConfig()


def _configure_application_icon(app: QApplication) -> None:
    """Configure the application Dock/window icon across platforms.

    On macOS:
    - Loads ``AppIcon.icns`` directly into ``NSImage`` and passes it to
      ``NSApplication.setApplicationIconImage_`` so a high-resolution
      representation is active in both standalone CLI launches and packaged
      ``.app`` bundles (avoiding Qt 6.8/6.9's ``QCocoaIntegration::setApplicationIcon``
      behavior that selects ``availableSizes()[0]`` = 16x16 from ``.icns`` files).
    - Representations above ``APP_ICON_MAX_PIXELS`` are left out: the Dock never
      draws them, but AppKit would keep the decoded 1024x1024 bitmap in memory.
    - If ``AppIcon.icns`` cannot be loaded by path inside a ``.app`` bundle,
      resets ``setApplicationIconImage_(None)`` so macOS falls back to the
      native ``CFBundleIconFile`` declared in ``Info.plist``.
    """
    from .ui.utils import APP_ICON_MAX_PIXELS, get_app_icon, get_app_icon_path

    app_icon = get_app_icon()
    if sys.platform == "darwin":
        bundle_contents = Path(sys.executable).parent.parent
        in_app_bundle = (bundle_contents / "Info.plist").exists()
        try:
            from AppKit import NSApplication, NSImage

            nsapp = NSApplication.sharedApplication()
            icon_path = get_app_icon_path()
            ns_img = (
                NSImage.alloc().initWithContentsOfFile_(str(icon_path))
                if icon_path is not None
                else None
            )
            if ns_img is not None:
                reps = list(ns_img.representations())
                oversized = [rep for rep in reps if rep.pixelsWide() > APP_ICON_MAX_PIXELS]
                if len(oversized) < len(reps):  # never strip an image of its only artwork
                    for rep in oversized:
                        ns_img.removeRepresentation_(rep)
                nsapp.setApplicationIconImage_(ns_img)
            elif in_app_bundle:
                nsapp.setApplicationIconImage_(None)
            elif not app_icon.isNull():
                app.setWindowIcon(app_icon)
        except Exception:
            if not in_app_bundle and not app_icon.isNull():
                app.setWindowIcon(app_icon)
    else:
        if not app_icon.isNull():
            app.setWindowIcon(app_icon)


def _check_first_run_tutorial(cfg: Config, window: MainWindow) -> None:
    """Prompt first-time users to take the interactive tutorial tour."""
    if not cfg.get("tutorial", "welcome_shown", default=False):
        cfg.set("tutorial", "welcome_shown", True)
        cfg.save()
        from .ui.tutorial.tutorial_welcome_dialog import TutorialWelcomeDialog
        dlg = TutorialWelcomeDialog(window)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            QTimer.singleShot(200, window.cmd_Tutorial)


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--atb-elevated-helper":
        # Frozen builds re-launch themselves elevated to run one file operation
        # (see core/elevation.py); handle it before any Qt/config start-up.
        from .core.elevated_helper import main as elevated_main
        sys.exit(elevated_main(sys.argv[2:]))
    if len(sys.argv) > 1 and ("--worker" in sys.argv or "process_main" in sys.argv[1]):
        from .worker.process_main import main as worker_main
        worker_main()
        sys.exit(0)

    # Register custom URL schemes before QApplication is created (Qt6 requirement).
    # epub:// is used by EpubUrlSchemeHandler to serve in-EPUB resources when WebEngine is enabled.
    # To save ~100MB RAM, only register if WebEngine is explicitly enabled.
    enable_webengine = (
        os.environ.get("ATBCMDER_ENABLE_WEBENGINE", "").lower() in ("1", "true", "yes")
        or any(arg.startswith("--epub-reader=webengine") for arg in sys.argv)
    )
    if not enable_webengine:
        try:
            from .core.config import config_file_path
            cfg_file = config_file_path()
            if cfg_file.exists():
                import defusedxml.ElementTree as defused_ET
                tree = defused_ET.parse(cfg_file)
                root = tree.getroot()
                viewer = root.find("viewer")
                if viewer is not None:
                    fer = viewer.find("force_epub_reader")
                    if fer is not None and fer.attrib.get("Value") == "webengine":
                        enable_webengine = True
        except Exception as exc:
            logger.debug("Failed to inspect config for webengine setting: %s", exc)

    if enable_webengine:
        # Must happen before QApplication exists; no-op without PySide6-WebEngine.
        from .ui.universal_viewer.epub_scheme import register_epub_url_scheme
        register_epub_url_scheme(force=True)

    if sys.platform.startswith("linux") and "QT_QPA_PLATFORM" not in os.environ:
        # Prefer native Wayland and fall back to X11 (XWayland or a plain X session).
        os.environ["QT_QPA_PLATFORM"] = "wayland;xcb"
    app = QApplication(sys.argv)
    from .utils.qmessagebox_patch import apply_native_dialog_style
    apply_native_dialog_style(app)

    # macOS-specific application metadata and behaviour
    app.setApplicationName("ATBCmder")
    app.setApplicationDisplayName("ATBCmder")
    app.setOrganizationName("AItoBox")
    app.setOrganizationDomain("aitobox.com")

    if sys.platform == "darwin":
        from PySide6.QtCore import Qt
        app.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeMenuBar, False)

    cfg = _initialize_configuration()
    
    # Parse CLI arguments and set overrides
    try:
        cli_opts = parse_args()
        if cli_opts.version:
            from . import __app_name__, __version__
            print(f"{__app_name__} {__version__}")
            sys.exit(0)
        if cli_opts.epub_reader:
            cfg.set("viewer", "force_epub_reader", cli_opts.epub_reader)
    except SystemExit as e:
        sys.exit(e.code)
    except Exception as e:
        print(f"Failed to parse CLI args: {e}")
    from .core.operation_log import setup_app_logging
    setup_app_logging()

    _initialize_favtab_config()
    _initialize_hotlist_config()
    _initialize_llm_config()

    from .ui.drag_helper import DragPayloadHelper
    # On startup: clean stale temp drag caches from previous runs
    DragPayloadHelper.cleanup_stale_caches()
    # VFS files handed to external apps are kept until this process exits;
    # purge copies left behind by previous (no longer running) instances.
    from .core.vfs_temp import purge_stale_vfs_temp_dirs
    purge_stale_vfs_temp_dirs()
    # On shutdown: register cleanup for this process
    atexit.register(DragPayloadHelper.cleanup_cache)
    app.aboutToQuit.connect(DragPayloadHelper.cleanup_cache)



    from .core.theme_manager import ThemeManager
    theme = cfg.get("ui", "theme", default="stylish")
    ThemeManager.instance().apply(theme)

    # Initialise gettext before any widget is built so tr() resolves correctly.
    i18n.setup(language=_resolve_language(cfg))

    font_size = cfg.get("ui", "font_size", default=14)

    from .ui.typography import font_for
    app.setFont(font_for("body", font_size))

    show_sandbox_onboarding = False
    from .platform.macos_sandbox import get_bookmark_manager, is_sandboxed
    if is_sandboxed():
        bm = get_bookmark_manager()
        bm.restore_all()
        app.aboutToQuit.connect(bm.stop_all)
        show_sandbox_onboarding = not cfg.get(
            "sandbox_first_run_done",
            default=False,
        )

    # IoWorkerPool uses lazy initialisation: the executor is created on first
    # submit() call, so we only need to register the shutdown hook here.
    # NOTE: Do NOT call io_pool.start() at startup – spawning worker threads
    # (or, historically, processes) before the main window exists can cause
    # silent crashes in the macOS App Sandbox.
    io_pool = get_io_pool()
    app.aboutToQuit.connect(io_pool.stop)

    from atbcmder.core.fs_icons import shutdown_thumb_mgr
    app.aboutToQuit.connect(shutdown_thumb_mgr)

    # Set application icon (macOS uses native 1024x1024 NSImage; non-macOS uses Qt QIcon)
    _configure_application_icon(app)

    # Launch main window
    window = MainWindow()

    # Register macOS Finder services provider if available
    def _on_services_open_files(paths: list) -> None:
        """Navigate the active panel to the directory containing the first path."""
        if not paths:
            return
        import os as _os
        first = paths[0]
        target = first if _os.path.isdir(first) else _os.path.dirname(first)
        try:
            window.active_panel.current_model().navigate_to(target)
        except Exception as _e:
            print(f"Services open-files navigation failed: {_e}")

    try:
        cfg.clipboard_service.finder.register_services(app, on_open_files=_on_services_open_files)
    except Exception as e:
        print(f"Failed to register Finder services: {e}")

    # Check if window should be maximized
    if cfg.get("window", "maximized", default=False):
        window.showMaximized()
    else:
        window.show()

    # Check license state and trigger launch reminder if expired
    from .core.license_service import get_license_service, LicenseState
    lic_svc = get_license_service()
    current_state = lic_svc.check()

    if current_state == LicenseState.TRIAL_EXPIRED:
        def _show_paywall() -> None:
            from shiboken6 import isValid
            if not isValid(window):
                return
            from .ui.paywall_dialog import PaywallDialog
            dlg = PaywallDialog(window)
            dlg.show()

        QTimer.singleShot(600, _show_paywall)

    # Always refresh to catch refunds/revocations
    lic_svc.refresh()

    if show_sandbox_onboarding:
        from .ui.permission_onboarding import PermissionOnboardingDialog
        from .platform.macos_sandbox import is_dir_readable
        from .utils.path_utils import real_home

        dlg = PermissionOnboardingDialog(window)
        dlg.exec()
        cfg.set("sandbox_first_run_done", True)
        cfg.save()

        # If the user granted Home access during first-run onboarding,
        # upgrade panels that started on the sandbox container Data fallback.
        _real_home = real_home()
        if _real_home and is_dir_readable(_real_home):
            for _panel in (getattr(window, "left_panel", None), getattr(window, "right_panel", None)):
                if _panel is not None:
                    _model = _panel.current_model()
                    if (
                        _model
                        and "/Library/Containers/" in _model.current_path
                        and _model.current_path.rstrip("/").endswith("/Data")
                    ):
                        _model.navigate_to(_real_home, push_history=False)
    elif is_sandboxed():
        # Not first run, but check FDA on every launch.
        # If FDA is still not granted, show a non-blocking status bar reminder
        # 800 ms after the window opens (enough time for the window to paint).
        def _check_fda_on_startup() -> None:
            from shiboken6 import isValid
            if not isValid(window):
                return
            from .platform.macos_sandbox import has_full_disk_access
            if not has_full_disk_access():
                # Non-blocking: show a status-bar notice with a clickable action.
                if hasattr(window, "show_sandbox_fda_notice"):
                    window.show_sandbox_fda_notice()

        QTimer.singleShot(800, _check_fda_on_startup)

    # Schedule tutorial first-run check to run 400ms after app.exec() starts,
    # ensuring the main window has fully painted and laid out before the dialog.
    QTimer.singleShot(400, window.check_first_run_tutorial)

    if sys.platform == "darwin":
        # Start-up frees many short-lived allocations; hand those pages back to macOS once
        # the deferred start-up work (tutorial check, semantic templates) is done.
        from .platform.macos_memory import release_allocator_memory
        QTimer.singleShot(4000, release_allocator_memory)

    ret = app.exec()
    io_pool.stop()
    sys.exit(ret)


if __name__ == "__main__":
    # freeze_support() MUST be called before any other code when the application
    # is packaged with Nuitka / PyInstaller on macOS.  Without it, the `spawn`
    # start-method used by multiprocessing causes every worker process to
    # re-execute this entry point, leading to an infinite fork-bomb that the
    # macOS sandbox kills instantly with no log output.
    multiprocessing.freeze_support()
    main()
