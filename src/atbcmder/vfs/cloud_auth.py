"""
Unified OAuth 2.0 authentication manager and local loopback callback server for cloud storage VFS.
"""

from __future__ import annotations

import base64
import hashlib
import html
import http.server
import json
import logging
import os
import secrets
import socket
import threading
import urllib.parse
from typing import Any, Optional

try:
    import keyring
    HAS_KEYRING = True
except ImportError:
    HAS_KEYRING = False

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.vfs.keyring_support import is_no_backend_error

logger = logging.getLogger(__name__)

KEYRING_SERVICE = "ATBCmder_VFS"
CLOUD_TOKENS_KEY = "VFS_Cloud_Tokens_JSON"
_cloud_tokens_lock = threading.RLock()
_cloud_tokens_cache: Optional[dict[str, str]] = None
# No keyring backend on this system: sign-ins live in memory for this session.
_session_only_tokens = False


def _use_session_tokens(exc: BaseException) -> None:
    global _session_only_tokens, _cloud_tokens_cache
    if not _session_only_tokens:
        logger.warning(
            "No system keyring is available (%s); cloud sign-ins are kept in memory "
            "for this session only.", exc,
        )
    _session_only_tokens = True
    if _cloud_tokens_cache is None:
        _cloud_tokens_cache = {}


def _is_password_missing(exc: BaseException) -> bool:
    """True if *exc* is keyring's 'nothing to delete' error."""
    try:
        from keyring.errors import PasswordDeleteError
    except ImportError:
        return False
    return isinstance(exc, PasswordDeleteError)

# ---------------------------------------------------------------------------
# IMPORTANT: Replace these with your real OAuth app credentials before shipping.
# The values below are placeholders that will NOT work with Google or Dropbox.
#
# Google Drive:  https://console.cloud.google.com/apis/credentials
#   - Create an "OAuth 2.0 Client ID" of type "Desktop app"
#   - Enable the "Google Drive API" in the Google Cloud Console
#
# Dropbox:       https://www.dropbox.com/developers/apps
#   - Create an app, set "Access type" to "Full Dropbox" or "App folder"
#   - Add redirect URI: http://127.0.0.1  (Dropbox allows any loopback port)
#
# Users can also override credentials in the "Advanced Settings" section of
# the Network Connection Dialog (custom_client_id / custom_client_secret),
# or via environment variables (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET).
# ---------------------------------------------------------------------------
DEFAULT_GDRIVE_CLIENT_ID = "YOUR_GOOGLE_CLIENT_ID.apps.googleusercontent.com"
DEFAULT_GDRIVE_CLIENT_SECRET = "YOUR_GOOGLE_CLIENT_SECRET"
DEFAULT_DROPBOX_APP_KEY = "YOUR_DROPBOX_APP_KEY"
DEFAULT_DROPBOX_APP_SECRET = "YOUR_DROPBOX_APP_SECRET"

GDRIVE_SCOPES = [
    "https://www.googleapis.com/auth/drive",
]


def is_placeholder_credential(val: Optional[str]) -> bool:
    """Return True if the credential is empty or an unconfigured placeholder."""
    if not val:
        return True
    v = val.strip()
    if not v:
        return True
    return (
        v.startswith("YOUR_")
        or "YOUR_GOOGLE" in v
        or "YOUR_DROPBOX" in v
        or v == "YOUR_GOOGLE_CLIENT_ID.apps.googleusercontent.com"
        or v == "YOUR_GOOGLE_CLIENT_SECRET"
        or v == "YOUR_DROPBOX_APP_KEY"
        or v == "YOUR_DROPBOX_APP_SECRET"
    )


def get_client_credentials(
    provider: str,
    custom_client_id: str = "",
    custom_client_secret: str = "",
) -> tuple[str, str]:
    """
    Resolve client credentials for a given cloud provider in prioritized order:
    1. custom_client_id / custom_client_secret passed directly (if not placeholder)
    2. Environment variables (ATBCMDER_*, GOOGLE_*, DROPBOX_*)
    3. Application Config (atbcmder.xml)
    4. Default constants (which may be placeholders)
    """
    provider = provider.lower()
    cid = (custom_client_id or "").strip()
    sec = (custom_client_secret or "").strip()

    if cid and not is_placeholder_credential(cid):
        return cid, ("" if is_placeholder_credential(sec) else sec)

    def _env(keys: list[str]) -> str:
        for k in keys:
            val = os.environ.get(k, "").strip()
            if val and not is_placeholder_credential(val):
                return val
        return ""

    if provider == "gdrive":
        env_cid = _env(["ATBCMDER_GDRIVE_CLIENT_ID", "GOOGLE_CLIENT_ID", "GDRIVE_CLIENT_ID"])
        env_sec = _env(["ATBCMDER_GDRIVE_CLIENT_SECRET", "GOOGLE_CLIENT_SECRET", "GDRIVE_CLIENT_SECRET"])
        if env_cid:
            return env_cid, env_sec

        try:
            from atbcmder.core.config import Config
            cfg = Config()
            cfg_cid = (cfg.get("network", "gdrive_client_id", default="") or "").strip()
            cfg_sec = (cfg.get("network", "gdrive_client_secret", default="") or "").strip()
            if cfg_cid and not is_placeholder_credential(cfg_cid):
                return cfg_cid, ("" if is_placeholder_credential(cfg_sec) else cfg_sec)
        except Exception:  # fall back to the bundled client credentials
            logger.debug("Could not read Google Drive client ID from config", exc_info=True)

        return DEFAULT_GDRIVE_CLIENT_ID, DEFAULT_GDRIVE_CLIENT_SECRET

    elif provider == "dropbox":
        env_cid = _env(["ATBCMDER_DROPBOX_APP_KEY", "DROPBOX_APP_KEY"])
        env_sec = _env(["ATBCMDER_DROPBOX_APP_SECRET", "DROPBOX_APP_SECRET"])
        if env_cid:
            return env_cid, env_sec

        try:
            from atbcmder.core.config import Config
            cfg = Config()
            cfg_cid = (cfg.get("network", "dropbox_app_key", default="") or "").strip()
            cfg_sec = (cfg.get("network", "dropbox_app_secret", default="") or "").strip()
            if cfg_cid and not is_placeholder_credential(cfg_cid):
                return cfg_cid, ("" if is_placeholder_credential(cfg_sec) else cfg_sec)
        except Exception:  # fall back to the bundled app credentials
            logger.debug("Could not read Dropbox app key from config", exc_info=True)

        return DEFAULT_DROPBOX_APP_KEY, DEFAULT_DROPBOX_APP_SECRET

    return "", ""


def generate_pkce_pair() -> tuple[str, str]:
    """Return a fresh PKCE ``(code_verifier, code_challenge)`` pair (RFC 7636, S256)."""
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _callback_page(heading: str, detail: str, color: str) -> str:
    """Build the HTML shown in the browser; every dynamic value is escaped."""
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<title>ATBCmder Authorization</title></head>"
        "<body style='font-family: sans-serif; text-align: center; padding-top: 50px;'>"
        f"<h2 style='color: {color};'>{html.escape(heading)}</h2>"
        f"<p>{html.escape(detail)}</p>"
        "</body></html>"
    )


class VFSAuthExpiredError(Exception):
    """Raised when cloud storage authentication token has expired or been revoked."""
    pass


class _OAuthCallbackHandler(http.server.BaseHTTPRequestHandler):
    """HTTP request handler for OAuth2 browser callback."""

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress standard HTTP server logging to console."""
        pass

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)

        # Ignore browser side-requests (favicon.ico, robots.txt, etc.) —
        # only the /callback path or root path carrying OAuth query parameters is accepted.
        if not (parsed.path.startswith("/callback") or parsed.path == "/"):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        params = urllib.parse.parse_qs(parsed.query)

        code = params.get("code", [""])[0]
        state = params.get("state", [""])[0]
        error = params.get("error", [""])[0]

        # Ignore root requests without code/error (e.g. browser favicon or empty hits)
        if not code and not error:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        result_box = getattr(self.server, "result_box", {})
        expected_state = getattr(self.server, "expected_state", "")

        if expected_state and state != expected_state:
            # Not a response to *our* authorization request (stale tab, another
            # local page, or a forged hit): reject it without ending the flow,
            # so the genuine redirect can still arrive.
            status = 400
            msg = _callback_page(
                tr("Security Check Failed"), tr("State parameter did not match."), "#c62828"
            )
        elif error:
            # Providers echo our state on error redirects (RFC 6749 4.1.2.1).
            result_box["error"] = error
            status = 400
            msg = _callback_page(tr("Authentication Failed"), error, "#c62828")
        else:
            result_box["code"] = code
            result_box["state"] = state
            status = 200
            msg = _callback_page(
                "✓ " + tr("Authorization Successful"),
                tr("You may close this browser window and return to ATBCmder."),
                "#2e7d32",
            )

        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(msg.encode("utf-8"))



class CloudAuthManager:
    """Manages OAuth2 flows, local callback server, and keyring credential persistence."""

    def __init__(self) -> None:
        pass

    # --- Keyring Token Persistence -------------------------------------------

    @classmethod
    def reset_cache(cls) -> None:
        """Reset in-memory token cache (useful for testing)."""
        global _cloud_tokens_cache, _session_only_tokens
        with _cloud_tokens_lock:
            _cloud_tokens_cache = None
            _session_only_tokens = False

    @classmethod
    def _load_all_tokens(cls, force_reload: bool = False) -> dict[str, str]:
        global _cloud_tokens_cache
        if not HAS_KEYRING:
            return {}
        with _cloud_tokens_lock:
            if _session_only_tokens or (not force_reload and _cloud_tokens_cache is not None):
                return dict(_cloud_tokens_cache or {})
            try:
                raw_json = keyring.get_password(KEYRING_SERVICE, CLOUD_TOKENS_KEY)
                loaded = json.loads(raw_json) if raw_json else {}
                if not isinstance(loaded, dict):
                    raise ValueError("token blob is not a JSON object")
            except Exception as ex:
                if is_no_backend_error(ex):
                    _use_session_tokens(ex)
                    return {}
                # Leave the cache unloaded so _save_all_tokens refuses to
                # overwrite the real blob with this empty placeholder.
                logger.error("Failed to load VFS cloud tokens from keyring: %s", ex)
                _cloud_tokens_cache = None
                return {}
            _cloud_tokens_cache = dict(loaded)
            return dict(_cloud_tokens_cache)

    @classmethod
    def _save_all_tokens(cls, tokens: dict[str, str]) -> None:
        """Persist the aggregate token blob.

        Raises :class:`RuntimeError` if the blob was never read successfully,
        because writing *tokens* would erase every other saved account.
        """
        global _cloud_tokens_cache
        snapshot = dict(tokens)
        to_persist = {k: v for k, v in snapshot.items() if v}
        if not HAS_KEYRING or _session_only_tokens:
            with _cloud_tokens_lock:
                _cloud_tokens_cache = snapshot
            return
        with _cloud_tokens_lock:
            if _cloud_tokens_cache is None:
                raise RuntimeError(tr(
                    "Saved cloud sign-ins could not be read from the system keychain, "
                    "so they were not changed to avoid erasing them. "
                    "Unlock the keychain or allow access, then try again."
                ))
            try:
                if not to_persist:
                    try:
                        keyring.delete_password(KEYRING_SERVICE, CLOUD_TOKENS_KEY)
                    except Exception as ex:
                        if not _is_password_missing(ex):
                            raise
                else:
                    keyring.set_password(KEYRING_SERVICE, CLOUD_TOKENS_KEY, json.dumps(to_persist))
            except Exception as ex:
                if not is_no_backend_error(ex):
                    raise
                _use_session_tokens(ex)
            _cloud_tokens_cache = snapshot

    def save_tokens(self, provider: str, account_id: str, refresh_token: str) -> None:
        """Store the refresh token securely in the OS keychain.

        Raises :class:`RuntimeError` if the keyring backend is unavailable so
        callers can surface the failure to the user rather than silently losing
        the token.
        """
        if not HAS_KEYRING:
            raise RuntimeError(
                tr(
                    "The 'keyring' module is not available. "
                    "OAuth tokens cannot be saved securely. "
                    "Install it with: pip install keyring"
                )
            )
        token_id = f"{provider.lower()}:{account_id.strip().lower()}"
        with _cloud_tokens_lock:
            tokens = dict(self._load_all_tokens())
            tokens[token_id] = refresh_token
            try:
                self._save_all_tokens(tokens)
            except Exception as ex:
                raise RuntimeError(
                    safe_tr("Failed to save cloud token to keyring: %s", ex)
                ) from ex

    def load_tokens(self, provider: str, account_id: str) -> Optional[str]:
        """Retrieve the refresh token from the OS keychain."""
        if not HAS_KEYRING:
            return None
        token_id = f"{provider.lower()}:{account_id.strip().lower()}"
        legacy_key = f"{provider.lower()}:{account_id.strip().lower()}:refresh_token"
        with _cloud_tokens_lock:
            tokens = self._load_all_tokens()
            val = tokens.get(token_id)
            if val:
                return val
            if val == "":
                return None

            if legacy_key in tokens:
                return tokens[legacy_key]
            if _session_only_tokens:
                return None

            # Probe legacy individual keyring item
            try:
                old_token = keyring.get_password(KEYRING_SERVICE, legacy_key)
                if old_token:
                    tokens = dict(self._load_all_tokens())
                    tokens[token_id] = old_token
                    try:
                        self._save_all_tokens(tokens)
                    except Exception as ex:
                        # Keep the legacy item; migration is retried next time.
                        logger.error("Deferred legacy cloud token migration: %s", ex)
                        return old_token
                    try:
                        keyring.delete_password(KEYRING_SERVICE, legacy_key)
                    except Exception as ex:
                        if not _is_password_missing(ex):
                            logger.debug("Could not remove legacy cloud token %s: %s", legacy_key, ex)
                    return old_token
                else:
                    # Cache empty string in memory so we do not repeatedly probe the keychain
                    global _cloud_tokens_cache
                    if _cloud_tokens_cache is not None:
                        _cloud_tokens_cache[token_id] = ""
            except Exception as ex:
                logger.error("Failed to load cloud token from keyring: %s", ex)
                return None
        return None

    def clear_tokens(self, provider: str, account_id: str) -> None:
        """Delete the refresh token from the OS keychain."""
        if not HAS_KEYRING:
            return
        token_id = f"{provider.lower()}:{account_id.strip().lower()}"
        legacy_key = f"{provider.lower()}:{account_id.strip().lower()}:refresh_token"
        with _cloud_tokens_lock:
            tokens = dict(self._load_all_tokens())
            changed = False
            if token_id in tokens:
                del tokens[token_id]
                changed = True
            if legacy_key in tokens:
                del tokens[legacy_key]
                changed = True
            if changed:
                try:
                    self._save_all_tokens(tokens)
                except Exception as ex:
                    logger.error("Failed to update cloud tokens in keyring: %s", ex)
                    return
            if _session_only_tokens:
                return
            # Also clear legacy individual key if it was present
            try:
                keyring.delete_password(KEYRING_SERVICE, legacy_key)
            except Exception as ex:
                if not _is_password_missing(ex):
                    logger.error("Failed to delete legacy cloud token from keyring: %s", ex)
                    return
            global _cloud_tokens_cache
            if _cloud_tokens_cache is not None:
                _cloud_tokens_cache[token_id] = ""

    # --- Ephemeral Loopback Server -------------------------------------------

    def create_loopback_server(self, state: str, timeout: int = 300, port: int = 0) -> dict[str, Any]:
        """Create and bind an HTTP server on 127.0.0.1.

        If *port* > 0, attempts to bind to that fixed port first (e.g. 53682 for Dropbox).
        If the fixed port is unavailable, falls back to an ephemeral system-assigned port.
        """
        server: Optional[http.server.HTTPServer] = None
        if port > 0:
            for p in (port, port + 1, port + 2):
                try:
                    server = http.server.HTTPServer(("127.0.0.1", p), _OAuthCallbackHandler)
                    break
                except OSError:  # port busy: try the next one
                    continue
        if server is None:
            server = http.server.HTTPServer(("127.0.0.1", 0), _OAuthCallbackHandler)

        server.timeout = float(timeout)
        result_box: dict[str, Any] = {}
        server.result_box = result_box  # type: ignore[attr-defined]
        server.expected_state = state  # type: ignore[attr-defined]

        actual_port = server.server_address[1]
        return {
            "server": server,
            "port": actual_port,
            "state": state,
            "timeout": timeout,
            "result_box": result_box,
        }

    def wait_for_callback(self, server_info: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Wait for the OAuth callback request on the loopback server.

        Loops ``handle_request()`` until either a ``code`` or ``error`` is
        received in *result_box*, or the overall timeout expires.  This is
        necessary because browsers routinely fire extra requests
        (``/favicon.ico``, ``/robots.txt``, preflight OPTIONS) before or after
        the actual ``/callback?code=...`` request, which would cause a single
        ``handle_request()`` call to be consumed by the wrong request.
        """
        import time as _time

        server: http.server.HTTPServer = server_info["server"]
        result_box: dict[str, Any] = server_info["result_box"]
        timeout: float = float(server_info.get("timeout", 300))

        deadline = _time.monotonic() + timeout
        # Short per-request socket timeout so we can re-check the deadline.
        server.socket.settimeout(min(timeout, 2.0))

        try:
            while _time.monotonic() < deadline:
                if "code" in result_box or "error" in result_box:
                    break
                remaining = deadline - _time.monotonic()
                if remaining <= 0:
                    break
                server.socket.settimeout(min(remaining, 2.0))
                try:
                    server.handle_request()
                except socket.timeout:
                    pass  # no request yet — check deadline and loop
                except Exception as ex:
                    logger.warning("Error during OAuth callback handling: %s", ex)
                    break
        finally:
            try:
                server.server_close()
            except Exception as exc:
                logger.debug("OAuth callback server close failed: %s", exc)  # server socket may already be closed

        if "code" in result_box or "error" in result_box:
            return result_box
        return None

    # --- High-level OAuth Flow Helpers ---------------------------------------

    def get_auth_url(
        self,
        provider: str,
        redirect_uri: str,
        state: str,
        custom_client_id: str = "",
        custom_client_secret: str = "",
        code_challenge: str = "",
    ) -> str:
        """Generate the authorization URL to open in the user's browser.

        Pass *code_challenge* (see :func:`generate_pkce_pair`) to enable PKCE.
        """
        provider = provider.lower()
        client_id, client_secret = get_client_credentials(
            provider, custom_client_id=custom_client_id, custom_client_secret=custom_client_secret
        )

        if is_placeholder_credential(client_id):
            raise ValueError(
                safe_tr("OAuth Client ID is not configured for %s. Please provide a valid Client ID in settings or environment.", provider)
            )

        if provider == "gdrive":
            params = {
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": " ".join(GDRIVE_SCOPES),
                "state": state,
                "access_type": "offline",
                "prompt": "consent",
            }
            if code_challenge:
                params.update(code_challenge=code_challenge, code_challenge_method="S256")
            return f"https://accounts.google.com/o/oauth2/v2/auth?{urllib.parse.urlencode(params)}"

        elif provider == "dropbox":
            params = {
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "token_access_type": "offline",
                "state": state,
            }
            if code_challenge:
                params.update(code_challenge=code_challenge, code_challenge_method="S256")
            return f"https://www.dropbox.com/oauth2/authorize?{urllib.parse.urlencode(params)}"

        raise ValueError(f"Unsupported cloud provider: {provider}")

    def exchange_code(
        self,
        provider: str,
        code: str,
        redirect_uri: str,
        custom_client_id: str = "",
        custom_client_secret: str = "",
        code_verifier: str = "",
    ) -> dict[str, Any]:
        """Exchange the authorization code for access and refresh tokens.

        *code_verifier* must be the PKCE verifier whose challenge was sent in
        :meth:`get_auth_url` (empty when PKCE was not used).
        """
        provider = provider.lower()
        client_id, client_secret = get_client_credentials(
            provider, custom_client_id=custom_client_id, custom_client_secret=custom_client_secret
        )

        if is_placeholder_credential(client_id):
            raise ValueError(
                safe_tr("OAuth Client ID is not configured for %s. Please provide a valid Client ID.", provider)
            )

        if provider == "gdrive":
            try:
                from google_auth_oauthlib.flow import Flow
            except ImportError as ex:
                raise ImportError("google_auth_oauthlib is required for Google Drive authentication") from ex

            clean_secret = None if is_placeholder_credential(client_secret) else client_secret
            client_config = {
                "installed": {
                    "client_id": client_id,
                    "client_secret": clean_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
            flow = Flow.from_client_config(
                client_config,
                scopes=GDRIVE_SCOPES,
                redirect_uri=redirect_uri,
                code_verifier=code_verifier or None,
                autogenerate_code_verifier=False,
            )
            if clean_secret is None:
                flow.fetch_token(code=code, include_client_id=True)
            else:
                flow.fetch_token(code=code)
            credentials = flow.credentials

            # Fetch user email using discovery
            email = "gdrive_user"
            try:
                from googleapiclient.discovery import build
                service = build("drive", "v3", credentials=credentials, cache_discovery=False)
                about = service.about().get(fields="user").execute()
                email = about.get("user", {}).get("emailAddress", email)
            except Exception as e:
                logger.warning("Could not fetch Google Drive user email: %s", e)

            return {
                "refresh_token": credentials.refresh_token or "",
                "access_token": credentials.token or "",
                "account_id": email,
                "email": email,
            }

        elif provider == "dropbox":
            try:
                import dropbox
            except ImportError as ex:
                raise ImportError("dropbox is required for Dropbox authentication") from ex

            app_key = client_id
            app_secret = "" if is_placeholder_credential(client_secret) else client_secret

            # Exchange code for tokens directly — DropboxOAuth2Flow requires
            # a real session store for CSRF; our loopback server validates state
            # itself, so we call the token endpoint directly instead.
            import urllib.request
            import json as _json
            import base64 as _b64

            token_fields: dict[str, str] = {
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            }
            if code_verifier:
                token_fields["code_verifier"] = code_verifier
            headers = {
                "Content-Type": "application/x-www-form-urlencoded",
            }
            if app_secret:
                credentials = _b64.b64encode(f"{app_key}:{app_secret}".encode()).decode()
                headers["Authorization"] = f"Basic {credentials}"
            else:
                token_fields["client_id"] = app_key

            token_data = urllib.parse.urlencode(token_fields).encode()
            req = urllib.request.Request(
                "https://api.dropboxapi.com/oauth2/token",
                data=token_data,
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                token_resp: dict = _json.loads(resp.read().decode())

            access_token = token_resp.get("access_token", "")
            refresh_token = token_resp.get("refresh_token", "")

            email = token_resp.get("account_id", "") or "dropbox_user"
            try:
                dbx = dropbox.Dropbox(access_token)
                account_info = dbx.users_get_current_account()
                email = account_info.email or account_info.account_id or email
            except Exception as e:
                logger.warning("Could not fetch Dropbox user email: %s", e)

            return {
                "refresh_token": refresh_token,
                "access_token": access_token,
                "account_id": email,
                "email": email,
            }

        raise ValueError(f"Unsupported cloud provider: {provider}")
