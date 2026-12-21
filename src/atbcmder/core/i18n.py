"""
Internationalization (i18n) module.

Uses Python's ``gettext`` (stdlib) for string translation lookup.
Provides a ``tr()`` function as a shorthand for ``gettext.gettext()``.

Language files are stored in ``atbcmder/locale/<lang>/LC_MESSAGES/atbcmder.po``
compiled to ``.mo`` files. If the locale is not found, strings fall back
to the original (English).
"""

from __future__ import annotations

import gettext as _gettext
import inspect
import locale as _locale
import logging
import sys
import types
import weakref
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Callable, Optional
from PySide6.QtCore import QCoreApplication, QTranslator, QLibraryInfo

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level translation state
# ---------------------------------------------------------------------------

_translation = _gettext.NullTranslations()  # default: no-op translation
_current_language: str = "en"
_locale_dir: str = str(Path(__file__).parent.parent / "locale")
_qt_translator: Optional[QTranslator] = None
_qt_translator_app_id: Optional[int] = None

# Canonical English source strings for Qt standard buttons (QDialogButtonBox / QMessageBox)
_STANDARD_BUTTON_MAP: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Ok", "OK", ("OK", "&OK")),
    ("Cancel", "Cancel", ("Cancel", "&Cancel")),
    ("Yes", "Yes", ("Yes", "&Yes")),
    ("No", "No", ("No", "&No")),
    ("Apply", "Apply", ("Apply", "&Apply")),
    ("Save", "Save", ("Save", "&Save")),
    ("SaveAll", "Save All", ("Save All", "Save &All")),
    ("Open", "Open", ("Open", "&Open")),
    ("Close", "Close", ("Close", "&Close")),
    ("Discard", "Discard", ("Discard", "&Discard", "Don't Save", "&Don't Save")),
    ("Reset", "Reset", ("Reset", "&Reset")),
    ("RestoreDefaults", "Restore Defaults", ("Restore Defaults",)),
    ("Help", "Help", ("Help", "&Help")),
    ("YesToAll", "Yes to All", ("Yes to All", "Yes to &All")),
    ("NoToAll", "No to All", ("No to All", "N&o to All")),
    ("Abort", "Abort", ("Abort", "&Abort")),
    ("Retry", "Retry", ("Retry", "&Retry")),
    ("Ignore", "Ignore", ("Ignore", "&Ignore")),
)

# Subscribers notified on live language switches (see ``change_language``).
_subscribers: list[Callable[[str], None]] = []


class _GettextQtTranslator(QTranslator):
    """Qt translator backed directly by ATBCmder's gettext catalog with optional qtbase fallback.

    Ensures standard buttons in QMessageBox, QDialogButtonBox, QInputDialog, and QFileDialog
    are always translated even in packaged Nuitka builds where Qt .qm files are excluded or
    for locales lacking a dedicated qtbase_<lang>.qm file.
    """

    def __init__(self, parent: Optional[QCoreApplication] = None) -> None:
        super().__init__(parent)
        self._qm_translator = QTranslator(self)
        self._qm_lang: str = ""

    def load_qm(self, lang: str) -> None:
        if lang == self._qm_lang:
            return
        self._qm_lang = lang
        self._qm_translator = QTranslator(self)
        if lang and not (lang == "en" or lang.startswith("en_")):
            qm_dir = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
            self._qm_translator.load(f"qtbase_{lang}", qm_dir)

    def isEmpty(self) -> bool:
        return False

    def translate(
        self,
        context: str,
        sourceText: str,
        disambiguation: Optional[str] = None,
        n: int = -1,
    ) -> Optional[str]:
        if not sourceText:
            return None
        if sourceText == "QT_LAYOUT_DIRECTION":
            return "RTL" if _current_language.startswith("ar") else "LTR"
        if _current_language in ("", "en") or _current_language.startswith("en_"):
            return None

        res = _translation.gettext(sourceText)
        if res != sourceText:
            return res
        if "&" in sourceText:
            cleaned = sourceText.replace("&", "")
            res_clean = _translation.gettext(cleaned)
            if res_clean != cleaned:
                return res_clean

        if not self._qm_translator.isEmpty():
            qm_res = self._qm_translator.translate(context, sourceText, disambiguation, n)
            if qm_res:
                return qm_res
        return None


def _ensure_qt_translator() -> None:
    """Ensure ``_GettextQtTranslator`` is installed on the active ``QCoreApplication``."""
    global _qt_translator, _qt_translator_app_id
    app = QCoreApplication.instance()
    if app is None:
        return

    translator_valid = False
    if _qt_translator is not None and _qt_translator_app_id == id(app):
        try:
            from shiboken6 import isValid  # type: ignore[import]
            translator_valid = bool(isValid(_qt_translator))
        except Exception:
            translator_valid = True

    if not translator_valid or _qt_translator is None:
        _qt_translator = _GettextQtTranslator(app)
        _qt_translator_app_id = id(app)
        app.installTranslator(_qt_translator)

    if isinstance(_qt_translator, _GettextQtTranslator):
        _qt_translator.load_qm(_current_language)


def _strip_accel_text(text: str) -> str:
    import re
    s = re.sub(r"\s*\(&[A-Za-z]\)", "", text)
    return s.replace("&", "").strip()


def retranslate_standard_buttons_in_widget(
    widget: object,
    prev_translations: Optional[dict[str, set[str]]] = None,
) -> None:
    """Update standard buttons on any QDialogButtonBox or QMessageBox inside *widget*.

    Custom button labels set by application code (e.g. 'Start Synchronization' on
    StandardButton.Ok) are preserved untouched.
    """
    try:
        from PySide6.QtWidgets import QDialogButtonBox, QMessageBox, QWidget
    except Exception:
        return

    if not isinstance(widget, QWidget):
        return

    try:
        from shiboken6 import isValid  # type: ignore[import]
        if not isValid(widget):
            return
    except Exception as exc:
        logger.debug("shiboken6 validity check skipped: %s", exc)  # widget validity check is best-effort

    boxes: list[QWidget] = []
    if isinstance(widget, (QDialogButtonBox, QMessageBox)):
        boxes.append(widget)
    boxes.extend(widget.findChildren(QDialogButtonBox))
    boxes.extend(widget.findChildren(QMessageBox))

    seen_ids: set[int] = set()
    for box in boxes:
        box_id = id(box)
        if box_id in seen_ids:
            continue
        seen_ids.add(box_id)

        std_enum = (
            QMessageBox.StandardButton
            if isinstance(box, QMessageBox)
            else QDialogButtonBox.StandardButton
        )
        for enum_name, canonical_src, variants in _STANDARD_BUTTON_MAP:
            btn_flag = getattr(std_enum, enum_name, None)
            if btn_flag is None:
                continue
            btn = box.button(btn_flag)  # type: ignore[attr-defined]
            if btn is None:
                continue

            cur_text = btn.text()
            cur_stripped = _strip_accel_text(cur_text)
            last_auto = btn.property("_atb_std_btn_last_text")

            known_texts: set[str] = {v for v in variants} | {v.replace("&", "") for v in variants}
            if prev_translations and enum_name in prev_translations:
                known_texts |= prev_translations[enum_name]

            if last_auto is not None:
                is_std = cur_text == last_auto or cur_stripped == _strip_accel_text(str(last_auto))
            else:
                is_std = cur_text in known_texts or cur_stripped in known_texts

            if is_std:
                new_text = (
                    canonical_src
                    if (_current_language in ("", "en") or _current_language.startswith("en_"))
                    else tr(canonical_src)  # i18n: dynamic
                )
                btn.setProperty("_atb_std_btn_last_text", new_text)
                if cur_text != new_text:
                    btn.setText(new_text)


def retranslate_all_standard_buttons(
    prev_translations: Optional[dict[str, set[str]]] = None,
) -> None:
    """Retranslate standard buttons across all active top-level widgets."""
    try:
        from PySide6.QtWidgets import QApplication
    except Exception:
        return
    app = QApplication.instance()
    if app is None:
        return
    for top in app.topLevelWidgets():
        retranslate_standard_buttons_in_widget(top, prev_translations=prev_translations)


def _snapshot_standard_button_translations() -> dict[str, set[str]]:
    """Capture the current language's standard button texts before switching languages."""
    snap: dict[str, set[str]] = {}
    for enum_name, canonical_src, variants in _STANDARD_BUTTON_MAP:
        s: set[str] = set()
        for v in (canonical_src, *variants):
            t_val = tr(v)  # i18n: dynamic
            s.add(t_val)
            s.add(_strip_accel_text(t_val))
        snap[enum_name] = s
    return snap


def _apply_language(lang: str) -> str:
    """Load the gettext translation for *lang* and update module state.

    Returns the resolved language code (falls back to ``"en"`` when *lang*
    is empty). Does **not** notify subscribers.
    """
    global _translation, _current_language

    prev_std = _snapshot_standard_button_translations()

    try:
        translation = _gettext.translation(
            "atbcmder",
            localedir=_locale_dir,
            languages=[lang] if lang else None,
            fallback=True,
        )
    except Exception:
        translation = _gettext.NullTranslations()

    _translation = translation
    _current_language = lang or "en"

    # Install in builtins for convenience
    _translation.install()

    # Ensure Qt standard button translator is installed and updated
    _ensure_qt_translator()
    retranslate_all_standard_buttons(prev_translations=prev_std)

    return _current_language


def setup(locale_dir: Optional[str] = None, language: Optional[str] = None) -> str:
    """Set up gettext translation.

    *locale_dir*: directory containing language subdirectories.
                  Defaults to ``atbcmder/locale``.

    *language*: target language code (e.g. ``"zh_CN"``, ``"de"``).
                If ``None`` or ``"auto"``, auto-detect from system locale.

    Returns the actually-set language code. Does not fire subscribers
    (use :func:`change_language` for live retranslation).
    """
    global _locale_dir

    if locale_dir is not None:
        _locale_dir = locale_dir

    # Determine language
    if language in (None, "", "auto"):
        lang_code = detect_system_language()
    else:
        lang_code = language

    return _apply_language(lang_code)


def on_language_changed(callback: Callable[[str], None]) -> Callable[[], None]:
    """Register *callback* to be invoked on live language changes.

    Bound instance methods are stored via ``weakref.WeakMethod`` so that
    destroying a widget automatically removes its listener without leaking
    the widget instance. Plain functions/lambdas are stored directly.

    If *callback* is already registered, the second registration is a no-op
    (no duplicate entries). Returns an unsubscribe closure. Calling it
    removes one occurrence of *callback* from the subscriber list. The
    closure is idempotent: a second (or later) call is a no-op.
    """
    entry: Any = callback
    if isinstance(callback, types.MethodType):
        try:
            probe = weakref.WeakMethod(callback)
            if probe not in _subscribers:
                def _on_dead(ref: weakref.ReferenceType[Any]) -> None:
                    try:
                        _subscribers.remove(ref)
                    except ValueError:
                        pass

                entry = weakref.WeakMethod(callback, _on_dead)
                _subscribers.append(entry)
            else:
                entry = probe
        except TypeError:
            entry = callback
            if entry not in _subscribers:
                _subscribers.append(entry)
    elif entry not in _subscribers:
        _subscribers.append(entry)

    def _unsubscribe() -> None:
        try:
            _subscribers.remove(entry)
        except ValueError:
            try:
                _subscribers.remove(callback)
            except ValueError:
                pass

    return _unsubscribe


def _accepts_language_arg(cb: Callable[..., Any]) -> bool:
    """Return True if *cb* can be called with one positional argument.

    Deciding from the signature (instead of calling and catching
    ``TypeError``) ensures a ``TypeError`` raised *inside* a callback is
    reported, not mistaken for an arity mismatch and retried.  Callables
    whose signature cannot be inspected (some builtins / C slots) are
    assumed to take the language code.
    """
    try:
        sig = inspect.signature(cb)
    except (TypeError, ValueError):
        return True
    try:
        sig.bind("en")
    except TypeError:
        return False
    return True


def change_language(language: Optional[str]) -> str:
    """Switch to *language* at runtime and notify subscribers.

    If *language* equals the currently cached language (``_current_language``),
    this is a no-op and subscribers are **not** fired (though the Qt translator
    is still ensured if ``QApplication`` was created after ``setup()``).

    Otherwise the translation is reloaded via :func:`_apply_language` and
    every registered subscriber is called with the resolved language code.
    A subscriber that raises is isolated: the exception is reported to
    ``stderr`` and remaining subscribers still fire, so one faulty listener
    cannot break the broadcast.

    Returns the resolved language code.
    """
    if language in (None, "", "auto"):
        language = detect_system_language()

    if language == _current_language:
        _ensure_qt_translator()
        retranslate_all_standard_buttons()
        return _current_language

    resolved = _apply_language(language)

    for sub in list(_subscribers):
        if isinstance(sub, weakref.ReferenceType):
            cb = sub()
            if cb is None:
                try:
                    _subscribers.remove(sub)
                except ValueError:
                    pass
                continue
        else:
            cb = sub

        try:
            if _accepts_language_arg(cb):
                cb(resolved)
            else:
                cb()
        except Exception as exc:
            try:
                name = getattr(cb, "__name__", repr(cb))
            except Exception:
                name = "<deleted>"
            if "already deleted" in str(exc):
                try:
                    _subscribers.remove(sub)
                except ValueError:
                    pass
            print(f"i18n: subscriber {name} raised: {exc!r}", file=sys.stderr)

    return resolved


def set_language(language: Optional[str]) -> str:
    """Set the application language and reload translations."""
    global _current_language
    _current_language = ""
    return change_language(language)


def tr(message: str) -> str:
    """Translate *message* to the current language.

    Falls back to the original string if no translation is available.
    """
    translated = _translation.gettext(message)
    if translated == message and "&" in message:
        cleaned = message.replace("&", "")
        fallback = _translation.gettext(cleaned)
        if fallback != cleaned:
            return fallback
    return translated


def ptr(context: str, message: str) -> str:
    """Translate *message* within gettext *context*, falling back to :func:`tr`."""
    translated = _translation.pgettext(context, message)
    if translated != message:
        return translated
    if "&" in message:
        cleaned = message.replace("&", "")
        translated_clean = _translation.pgettext(context, cleaned)
        if translated_clean != cleaned:
            return translated_clean
    return tr(message)  # i18n: dynamic


def safe_tr(message: str, *args: object) -> str:
    """Translate *message* and safely interpolate *args* via ``%`` formatting.

    Unlike a bare ``tr(msg) % args``, this wrapper catches ``TypeError`` that
    occurs when a translator accidentally drops a ``%s`` / ``%d`` placeholder
    from the ``.po`` file.  In that case it falls back to the untranslated
    English string so the application never crashes due to a bad translation.

    A single mapping argument is used for ``%(name)s`` style placeholders.

    Usage::

        safe_tr("Copied %s files", count)       # single arg
        safe_tr("Failed to copy '%s': %s", name, exc)  # multiple args
        safe_tr("Could not save '%(path)s'", {"path": p})  # named placeholders
    """
    translated = _translation.gettext(message)
    if not args:
        return translated
    values: Any = args[0] if len(args) == 1 and isinstance(args[0], Mapping) else args
    try:
        return translated % values
    except (TypeError, ValueError, KeyError):
        # Bad translation — fall back to the original English string + raw args
        try:
            return message % values
        except (TypeError, ValueError, KeyError):
            return f"{message} {args}"


def ntr(singular: str, plural: str, n: int) -> str:
    """Translate plural forms."""
    return _translation.ngettext(singular, plural, n)


def safe_ntr(singular: str, plural: str, n: int, *args: object) -> str:
    """Translate plural forms and format them with *args* (default: *n*), never raising.

    A broken translation falls back to the English form, like :func:`safe_tr`.
    """
    translated = _translation.ngettext(singular, plural, n)
    values: Any = args if args else (n,)
    try:
        return translated % values
    except (TypeError, ValueError, KeyError):
        english = singular if n == 1 else plural
        try:
            return english % values
        except (TypeError, ValueError, KeyError):
            return f"{english} {values}"


def current_language() -> str:
    """Return the currently set language code (e.g. ``"en"``, ``"zh_CN"``)."""
    return _current_language


def detect_system_language() -> str:
    """Return the raw system locale language code, e.g. 'zh_CN' or 'en'."""
    if sys.platform == "darwin":
        import subprocess
        try:
            result = subprocess.run(
                ["defaults", "read", "-g", "AppleLanguages"],
                capture_output=True,
                text=True,
                timeout=1
            )
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    line = line.strip().strip('",')
                    if line and line not in ('(', ')'):
                        lang = line.replace("-", "_")
                        if "zh_Hans" in lang:
                            return "zh_CN"
                        if "zh_Hant" in lang:
                            return "zh_TW"
                        return lang
        except Exception as exc:
            logger.debug("AppleLanguages defaults lookup skipped: %s", exc)  # 'defaults' unavailable (non-macOS); fall back to env locale

    try:
        lang_code, _ = _locale.getlocale()
        if not lang_code or lang_code == "C":
            return "en"
        return lang_code
    except Exception:
        return "en"


def list_available_languages(locale_dir: Optional[str] = None) -> list[str]:
    """Return a list of available language codes from *locale_dir*."""
    if locale_dir is None:
        locale_dir = Path(__file__).parent.parent / "locale"
    else:
        locale_dir = Path(locale_dir)

    languages: list[str] = ["en"]  # English is always available (source)

    if not locale_dir.is_dir():
        return languages

    for entry in locale_dir.iterdir():
        if entry.is_dir():
            mo = entry / "LC_MESSAGES" / "atbcmder.mo"
            po = entry / "LC_MESSAGES" / "atbcmder.po"
            if mo.is_file() or po.is_file():
                languages.append(entry.name)

    return sorted(languages)


# Mapping of locale codes to native (endonym) names.
# Curated from Double Commander's X-Native-Language headers and standard locale names.
_NATIVE_LANGUAGE_NAMES: dict[str, str] = {
    "ar": "العربية",
    "be": "Беларуская",
    "bg": "български",
    "ca": "Català",
    "cs": "čeština",
    "da": "Dansk",
    "de": "Deutsch",
    "el": "Ελληνικά",
    "en": "English",
    "en_US": "English (US)",
    "en_GB": "English (UK)",
    "es": "Español",
    "fr": "Français",
    "hr": "hrvatski",
    "hu": "Magyar",
    "it": "Italiano",
    "ja": "日本語",
    "ko": "한국어",
    "nb": "Norsk bokmål",
    "nl": "Nederlands",
    "nn": "Norsk nynorsk",
    "pl": "Polski",
    "pt": "Português",
    "pt_BR": "Português do Brasil",
    "ro": "Română",
    "ru": "Русский",
    "sk": "Slovenčina",
    "sl": "Slovenščina",
    "sr": "српски",
    "sr@latin": "srpski",
    "tr": "Türkçe",
    "uk": "Українська",
    "zh_CN": "简体中文",
    "zh_TW": "繁體中文",
}


def get_language_native_name(lang_code: str) -> str:
    """Return the native (endonym) name of *lang_code*, or empty string if unknown."""
    if not lang_code:
        return ""

    if lang_code in _NATIVE_LANGUAGE_NAMES:
        return _NATIVE_LANGUAGE_NAMES[lang_code]

    # Clean up @modifiers for QLocale lookup
    clean = lang_code.split("@")[0]
    try:
        from PySide6.QtCore import QLocale
        loc = QLocale(clean)
        native = loc.nativeLanguageName()
        if native and native.lower() != clean.lower():
            return native.strip()
    except Exception as exc:
        logger.debug("QLocale native language lookup failed for %s: %s", clean, exc)  # native language name is optional; caller falls back

    # Try matching base language (e.g. en from en_AU)
    base = lang_code.split("_")[0].split("@")[0]
    if base in _NATIVE_LANGUAGE_NAMES:
        return _NATIVE_LANGUAGE_NAMES[base]

    return ""


def get_language_display_name(lang_code: str) -> str:
    """Format language code with its native name, e.g. 'zh_CN (简体中文)'.

    Falls back to *lang_code* directly if no native name is found or *lang_code* is empty.
    """
    if not lang_code:
        return ""

    native = get_language_native_name(lang_code)
    if native:
        return f"{lang_code} ({native})"
    return lang_code


# ---------------------------------------------------------------------------
# Initialize on import with system defaults
# ---------------------------------------------------------------------------

setup()