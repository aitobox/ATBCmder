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
import locale as _locale
import os
import sys
from pathlib import Path
from typing import Callable, Optional
from PySide6.QtCore import QCoreApplication, QTranslator, QLibraryInfo

# ---------------------------------------------------------------------------
# Module-level translation state
# ---------------------------------------------------------------------------

_translation = _gettext.NullTranslations()  # default: no-op translation
_current_language: str = "en"
_locale_dir: str = str(Path(__file__).parent.parent / "locale")
_qt_translator: Optional[QTranslator] = None

# Subscribers notified on live language switches (see ``change_language``).
_subscribers: list[Callable[[str], None]] = []


def _apply_language(lang: str) -> str:
    """Load the gettext translation for *lang* and update module state.

    Returns the resolved language code (falls back to ``"en"`` when *lang*
    is empty). Does **not** notify subscribers.
    """
    global _translation, _current_language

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

    # Update Qt standard translations
    global _qt_translator
    app = QCoreApplication.instance()
    if app is not None:
        if _qt_translator is not None:
            app.removeTranslator(_qt_translator)
            _qt_translator = None
        
        if lang:
            translator = QTranslator()
            qm_name = f"qtbase_{lang}"
            qm_dir = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
            if translator.load(qm_name, qm_dir):
                app.installTranslator(translator)
                _qt_translator = translator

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

    If *callback* is already registered, the second registration is a no-op
    (no duplicate entries). Returns an unsubscribe closure. Calling it
    removes one occurrence of *callback* from the subscriber list. The
    closure is idempotent: a second (or later) call is a no-op.
    """
    if callback not in _subscribers:
        _subscribers.append(callback)

    def _unsubscribe() -> None:
        try:
            _subscribers.remove(callback)
        except ValueError:
            pass

    return _unsubscribe


def change_language(language: Optional[str]) -> str:
    """Switch to *language* at runtime and notify subscribers.

    If *language* equals the currently cached language (``_current_language``),
    this is a no-op and subscribers are **not** fired.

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
        return _current_language

    resolved = _apply_language(language)

    for cb in list(_subscribers):
        try:
            try:
                cb(resolved)
            except TypeError:
                cb()
        except Exception as exc:
            try:
                name = getattr(cb, "__name__", repr(cb))
            except Exception:
                name = "<deleted>"
            if "already deleted" in str(exc):
                try:
                    _subscribers.remove(cb)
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


def safe_tr(message: str, *args: object) -> str:
    """Translate *message* and safely interpolate *args* via ``%`` formatting.

    Unlike a bare ``tr(msg) % args``, this wrapper catches ``TypeError`` that
    occurs when a translator accidentally drops a ``%s`` / ``%d`` placeholder
    from the ``.po`` file.  In that case it falls back to the untranslated
    English string so the application never crashes due to a bad translation.

    Usage::

        safe_tr("Copied %s files", count)       # single arg
        safe_tr("Failed to copy '%s': %s", name, exc)  # multiple args
    """
    translated = _translation.gettext(message)
    if not args:
        return translated
    try:
        return translated % args
    except (TypeError, ValueError):
        # Bad translation — fall back to the original English string + raw args
        try:
            return message % args
        except (TypeError, ValueError):
            return f"{message} {args}"


def ntr(singular: str, plural: str, n: int) -> str:
    """Translate plural forms."""
    return _translation.ngettext(singular, plural, n)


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
        except Exception:
            pass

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
    except Exception:
        pass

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