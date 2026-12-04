"""In-app update check — scaffolding (2026-11-13).

Checks a remote JSON manifest for a newer TradeBot0 release and reports
the result. This module is scaffolding only: it performs the check and
nothing else. There is no download, no install, and no automatic update.

Manifest format (plain HTTPS GET, no login required)::

    {
      "version": "V2.7.0",
      "download_url": "https://example.invalid/TradeBot0Setup.exe",
      "notes": "What changed in this release."
    }

A date-stamped version (``YYYY.MM.DD``) is the superseded scheme from
before the V2.5.3 switch; it always compares older than a ``VX.Y.Z``
version (see :func:`compare_versions`), so a stale date manifest
never offers a bogus update to a V-release app.

The manifest URL comes from the environment variable
``TRADEBOT0_UPDATE_URL`` (or an explicit argument). With no URL
configured — the case today, as there is no domain and no release
hosted anywhere — :func:`check_for_updates` returns
``{"status": "not_configured", ...}`` and issues no network request.

Statuses returned by :func:`check_for_updates`:

- ``not_configured`` — no manifest URL is set; nothing was fetched.
- ``up_to_date`` — the manifest version is equal to or older than the
  running version.
- ``update_available`` — the manifest version is newer; ``download_url``
  and ``notes`` (when present) are included.
- ``check_failed`` — the request or the manifest could not be read
  (network error, non-2xx, bad JSON, missing ``version``). The failure
  is logged at debug level and never raised.

Still to wire up (future work, not in this change):

- Hosting: a place to serve the manifest JSON and the installer
  (the user's GitHub account is currently suspended, so GitHub
  Releases is unavailable; a static file host or the user's own
  server is needed first).
- Frontend: a prompt/banner in the UI when ``update_available`` is
  returned, plus a settings field to enter the manifest URL.
- Download flow: downloading the installer to a temp file, verifying
  it, and launching it — a running exe cannot replace itself on
  Windows, so the installer (or a small updater) must do the replace.
- Release process: bump ``APP_VERSION`` in ``src/version.py`` and
  ``MyAppVersion`` in ``TradeBot0.iss`` together, then publish the
  manifest with the new version and download URL.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
from pathlib import Path
import re
from typing import Any, Dict, Optional, Union
from urllib.parse import urlparse

import requests

from src.version import APP_VERSION

logger = logging.getLogger(__name__)

UPDATE_MANIFEST_URL_ENV = "TRADEBOT0_UPDATE_URL"
DEFAULT_ANDROID_MANIFEST_URL = (
    "https://github.com/will095614/TradeBot0/releases/latest/download/android-manifest.json"
)
DEFAULT_TIMEOUT_SEC = 5.0
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def get_manifest_url(
    explicit_url: Optional[str] = None,
    default_url: Optional[str] = None,
) -> str:
    """Returns the configured update-manifest URL, or "" when none is set.

    Priority: explicit argument -> TRADEBOT0_UPDATE_URL env -> default_url -> "".
    """
    if explicit_url and explicit_url.strip():
        return explicit_url.strip()
    env_url = os.environ.get(UPDATE_MANIFEST_URL_ENV, "").strip()
    if env_url:
        return env_url
    if default_url and default_url.strip():
        return default_url.strip()
    return ""


def _is_date_version(parts: tuple) -> bool:
    """True when a parsed version is a date version (``YYYY.MM.DD``).

    A date version is recognised by a 4-digit year as its first
    segment (1900-2099). The ``v``/``V`` prefix is stripped before
    this check, so ``"v2026.11.13"`` is a date version too.
    """
    return bool(parts) and 1900 <= parts[0] <= 2099


_VALID_VERSION_RE = re.compile(
    r"^[vV]?\s*\d+(?:\.\d+)*(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$"
)


def _compare_prerelease(left_pre: Optional[str], right_pre: Optional[str]) -> int:
    """SemVer 2.0.0 §11.4 pre-release comparator."""
    if left_pre is None and right_pre is None:
        return 0
    if left_pre is None:
        return 1
    if right_pre is None:
        return -1
    l_ids = [s.strip() for s in left_pre.split(".") if s.strip() != ""]
    r_ids = [s.strip() for s in right_pre.split(".") if s.strip() != ""]
    for li, ri in zip(l_ids, r_ids):
        l_num = li.isdigit()
        r_num = ri.isdigit()
        if l_num and r_num:
            lv, rv = int(li), int(ri)
            if lv != rv:
                return -1 if lv < rv else 1
        elif l_num != r_num:
            return -1 if l_num else 1
        elif li != ri:
            return -1 if li < ri else 1
    if len(l_ids) == len(r_ids):
        return 0
    return -1 if len(l_ids) < len(r_ids) else 1


def compare_versions(a: str, b: str) -> int:
    """Compares two version strings, returning -1, 0, or 1.

    Accepts date versions (``YYYY.MM.DD``), semver (``X.Y.Z``), and an
    optional ``v`` prefix. Within one scheme, segments are compared
    numerically; missing segments count as 0, so ``"1.2" == "1.2.0"``
    and ``"2026.11.13" < "2026.11.20"``. Non-numeric segments count
    as 0.

    Across schemes, a date version always compares OLDER than a
    semver: the project switched from date versions to the ``VX.Y.Z``
    scheme at V2.5.3, so ``"2026.11.20"`` belongs to the superseded
    scheme. (Audit 3.14: the old purely-numeric comparison ordered
    them the other way -- 2026 > 2 in the first segment -- so a stale
    date-stamped manifest looked newer than any V release.)
    """
    def _parse(version: str) -> tuple[tuple[int, ...], Optional[str]]:
        text = (version or "").strip()
        if text.startswith(("v", "V")):
            text = text[1:].strip()
        # Strip optional build metadata (+...) and split optional -prerelease suffix.
        text = text.split("+", 1)[0]
        core, _, prerelease = text.partition("-")
        parts = []
        for segment in core.split("."):
            match = re.match(r"(\d+)", segment.strip())
            parts.append(int(match.group(1)) if match else 0)
        return tuple(parts), (prerelease.strip().lower() or None)

    left, left_pre = _parse(a)
    right, right_pre = _parse(b)
    if _is_date_version(left) != _is_date_version(right):
        return -1 if _is_date_version(left) else 1
    width = max(len(left), len(right))
    left = left + (0,) * (width - len(left))
    right = right + (0,) * (width - len(right))
    if left < right:
        return -1
    if left > right:
        return 1
    return _compare_prerelease(left_pre, right_pre)


def check_for_updates(
    manifest_url: Optional[str] = None,
    current_version: str = APP_VERSION,
    timeout: float = DEFAULT_TIMEOUT_SEC,
    default_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Checks the update manifest for a newer release. Never raises.

    Returns a dict with ``status`` (``not_configured`` / ``up_to_date`` /
    ``update_available`` / ``check_failed``), ``current_version``,
    ``latest_version``, ``download_url``, and ``sha256`` (None unless
    present and valid on ``update_available``), plus ``notes`` when the
    manifest provides them.
    """
    result: Dict[str, Any] = {
        "status": "not_configured",
        "current_version": current_version,
        "latest_version": None,
        "download_url": None,
        "sha256": None,
    }
    url = get_manifest_url(manifest_url, default_url=default_url)
    if not url:
        return result
    parsed_url = urlparse(url)
    if parsed_url.scheme.lower() != "https" or not parsed_url.netloc:
        logger.debug("Update check rejected non-HTTPS manifest URL: %r", url)
        result["status"] = "check_failed"
        return result
    response = None
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        # Reject HTTPS -> HTTP downgrade redirects (final URL and any redirect hops).
        hops = list(getattr(response, "history", None) or ()) + [response]
        for hop in hops:
            hop_url = getattr(hop, "url", None)
            if isinstance(hop_url, str) and hop_url.strip():
                hop_parsed = urlparse(hop_url.strip())
                if hop_parsed.scheme.lower() != "https" or not hop_parsed.netloc:
                    raise ValueError(f"update check redirected to non-HTTPS URL: {hop_url!r}")
        manifest = response.json()
        if not isinstance(manifest, dict):
            raise ValueError("update manifest is not a JSON object")
        raw_version = manifest.get("version")
        if not isinstance(raw_version, str):
            raise ValueError("update manifest version must be a string")
        latest = raw_version.strip()
        if not latest or not _VALID_VERSION_RE.match(latest):
            raise ValueError(f"update manifest has invalid version: {latest!r}")
    except Exception as exc:  # network, HTTP, JSON, or shape errors
        logger.debug("Update check failed: %s", exc)
        result["status"] = "check_failed"
        return result
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass
    result["latest_version"] = latest
    status = (
        "update_available"
        if compare_versions(latest, current_version) > 0
        else "up_to_date"
    )
    result["status"] = status
    raw_dl = manifest.get("download_url")
    dl_str = str(raw_dl).strip() if raw_dl else ""
    if status == "update_available" and dl_str:
        dl_parsed = urlparse(dl_str)
        result["download_url"] = dl_str if (dl_parsed.scheme.lower() == "https" and dl_parsed.netloc) else None
    else:
        result["download_url"] = None

    raw_sha = manifest.get("sha256")
    sha_str = raw_sha.strip().lower() if isinstance(raw_sha, str) else ""
    result["sha256"] = (
        sha_str if (status == "update_available" and _SHA256_RE.match(sha_str)) else None
    )

    notes = manifest.get("notes")
    if notes:
        result["notes"] = str(notes)
    return result


def verify_file_sha256(file_path: Union[str, Path], expected_sha256: str) -> bool:
    """Streams a file in 64 KiB chunks and validates its SHA-256 hex digest."""
    expected = (expected_sha256 or "").strip().lower()
    if not _SHA256_RE.match(expected):
        return False
    p = Path(file_path)
    if not p.is_file():
        return False
    digest = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return hmac.compare_digest(digest.hexdigest().lower(), expected)
